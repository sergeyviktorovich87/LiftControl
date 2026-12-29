"""Ticket state transitions and permissions; never trust client role or status."""
from datetime import date
import re

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from django.utils.dateparse import parse_datetime
from .push_actions import check_push_context
from .access import org, role, technician_id, audit
from .models import AuditEvent, DutyShift, Membership, Ticket, TicketComment, TicketEvent, PushSubscription, PushDelivery


PRIVILEGED = frozenset(('ADMIN', 'DIRECTOR', 'DISPATCHER'))

class StaleTicketConfirmation(APIException):
    status_code = 409
    default_detail = 'Заявка изменилась или приложение устарело. Обновите приложение, откройте актуальную карточку и подтвердите действие заново.'


def check_confirmation_version(ticket, expected_updated_at):
    # Compare under the row lock. Old clients cannot silently resolve a live
    # entrapment (including when they omit the field); ordinary tickets remain
    # compatible with old clients.
    if expected_updated_at is None and ticket.priority != Ticket.Priority.ENTRAPMENT:
        return
    try:
        expected = parse_datetime(expected_updated_at) if isinstance(expected_updated_at, str) else None
    except (ValueError, TypeError):
        expected = None
    if expected is None or expected != ticket.updated_at:
        raise StaleTicketConfirmation()




def check_result_evidence_version(ticket, expected_updated_at):
    if expected_updated_at is None and ticket.priority == Ticket.Priority.ENTRAPMENT:
        raise StaleTicketConfirmation('Результат застревания прикрепляйте из актуальной карточки заявки после обновления приложения.')
    check_confirmation_version(ticket, expected_updated_at)


def is_on_duty(user, at=None):
    """Evaluate the current shift on every request (no cross-request cached permissions)."""
    if role(user) != 'MECHANIC':
        return False
    tid = technician_id(user)
    now = at or timezone.now()
    return bool(tid and DutyShift.objects.filter(
        organization=org(user), technician_id=tid, start__lte=now, end__gt=now
    ).exists())

def can_create_ticket(user):
    return role(user) in PRIVILEGED or is_on_duty(user)


def can_correct_ticket(user, ticket):
    if role(user) in PRIVILEGED:
        return True
    if ticket.status not in (Ticket.Status.NEW, Ticket.Status.IN_PROGRESS, Ticket.Status.STOPPED, Ticket.Status.LONG_REPAIR):
        return False
    return is_on_duty(user) or can_finish_ticket(user, ticket) or (
        ticket.status == Ticket.Status.NEW and ticket.created_by_id == user.pk and role(user) == 'MECHANIC')


def can_cancel_ticket(user, ticket):
    if ticket.status == Ticket.Status.CANCELED:
        return False
    r = role(user)
    if ticket.status == Ticket.Status.DONE:
        return r in ('ADMIN', 'DIRECTOR')
    return r in PRIVILEGED or is_on_duty(user)


def can_accept_ticket(user, ticket):
    if role(user) != 'MECHANIC' or ticket.status != Ticket.Status.NEW:
        return False
    tid = technician_id(user)
    responsible = ticket.responsible_id
    return bool(tid and (tid == responsible if responsible else is_on_duty(user)))


def can_finish_ticket(user, ticket):
    return bool(role(user) == 'MECHANIC' and ticket.status in (
                Ticket.Status.IN_PROGRESS, Ticket.Status.STOPPED, Ticket.Status.LONG_REPAIR)
                and technician_id(user)
                and technician_id(user) == ticket.assigned_to_id)


def can_complete_ticket(user, ticket):
    # Completion on the current shift does not grant reassignment or stop/resume rights.
    return can_finish_ticket(user, ticket) or (ticket.status in (
        Ticket.Status.NEW, Ticket.Status.IN_PROGRESS, Ticket.Status.STOPPED, Ticket.Status.LONG_REPAIR)
        and (role(user) == 'ADMIN' or is_on_duty(user)))


def can_stop_ticket(user, ticket):
    return bool(ticket.elevator_id) and not ticket.second_elevator_id and can_finish_ticket(user, ticket) and ticket.status == Ticket.Status.IN_PROGRESS


def add_event(ticket, user, action, before='', after='', reason=''):
    row = TicketEvent.objects.create(
        organization=ticket.organization, ticket=ticket, actor=user,
        action=action, before=before, after=after, reason=reason,
    )
    if user is None:
        AuditEvent.objects.create(organization=ticket.organization, action='ticket.' + action, object_id=str(ticket.pk))
    else:
        audit(user, 'ticket.' + action, ticket.pk)
    from .ticket_tray import ACTIONS as TRAY_ACTIONS, enqueue as enqueue_tray
    if action in TRAY_ACTIONS:
        enqueue_tray(row)
    # Only new tickets and state changes warrant delivery to their recipients.
    # Comments, corrections and photo uploads stay in the timeline without push spam.
    if action not in ('created', 'accepted', 'completed', 'reassigned', 'escalated', 'stopped', 'resumed', 'long_repair'):
        return row
    from .notification_inbox import enqueue_ticket
    enqueue_ticket(row)
    # Durable per-device queue. Nothing is posted to an external endpoint from an HTTP request.
    from .notification_preferences import ticket_recipients
    from .ticket_delivery import track_dispatch
    recipients = ticket_recipients(ticket, action)
    track_dispatch(row, recipients.filter(role='MECHANIC'))
    recipients = recipients.exclude(user_id=row.actor_id)
    subscriptions = PushSubscription.objects.filter(user_id__in=recipients.values('user_id'))
    if action in TRAY_ACTIONS:
        # Old devices retain their existing audible lifecycle notifications.
        # Capable PWA devices get only best-effort maintenance of prior tray items.
        subscriptions = subscriptions.filter(ticket_lifecycle=False)
    PushDelivery.objects.bulk_create([
        PushDelivery(organization=ticket.organization, ticket=ticket,
                     subscription=sub, kind=action)
        for sub in subscriptions
    ])
    from .native_push import enqueue_native
    enqueue_native(ticket, action)
    return row


def eligible_assignee(user, value):
    from .models import Technician
    try:
        value = int(value)
    except (TypeError, ValueError, OverflowError):
        raise ValidationError({'assigned_to': 'Выберите механика.'})
    person = Technician.objects.filter(pk=value, organization=org(user), active=True).first()
    if not person or not Membership.objects.filter(organization=org(user), technician=person,
            active=True, role='MECHANIC', user__is_active=True).exists():
        raise ValidationError({'assigned_to': 'Выберите механика с действующим аккаунтом организации.'})
    return person


def can_assign_ticket(user):
    return role(user) in PRIVILEGED or is_on_duty(user)


@transaction.atomic
def create_ticket(user, validated, *, offline_at=None):
    from .models import Building, Elevator
    from .duty_flow import lock_duty_boundary
    company = org(user)
    lock_duty_boundary(company.pk)
    if not (can_create_ticket(user) or (offline_at is not None and is_on_duty(user, offline_at))):
        raise PermissionDenied('Создавать заявки может диспетчер или механик на действующем дежурстве.')
    selected_lift = validated.get('elevator')
    selected_other = validated.get('second_elevator')
    validated = dict(validated)
    extras = validated.pop('extra_elevators', [])
    priority = validated.get('priority')
    if priority == Ticket.Priority.ENTRAPMENT and not validated.get('title', '').strip():
        validated['title'] = 'Застревание'
    if selected_other and (not selected_lift or selected_lift.pk == selected_other.pk):
        raise ValidationError({'second_elevator': 'Выберите два разных лифта в одном доме.'})
    if extras and (not selected_lift or not selected_other):
        raise ValidationError({'extra_elevators': 'Укажите основной и второй лифт.'})
    if (selected_other or extras) and priority == Ticket.Priority.ENTRAPMENT:
        raise ValidationError({'priority': 'Для застревания укажите один лифт или оформите отдельную заявку.'})
    selected = validated.pop('assigned_to', None)
    building = validated.get('building') or (selected_lift.building if selected_lift else None)
    if building and not Building.objects.select_for_update().filter(pk=building.pk, organization=company, deleted_at__isnull=True).exists():
        raise ValidationError({'building': 'Выберите дом своей организации.'})
    selected_ids = [row.pk for row in (selected_lift, selected_other, *extras) if row]
    lifts = {row.pk: row for row in Elevator.objects.select_for_update().filter(
        pk__in=selected_ids, organization=company, building=building, active=True, deleted_at__isnull=True).order_by('pk')}
    if len(lifts) != len(selected_ids):
        raise ValidationError({'elevator': 'Выберите действующие лифты в указанном доме.'})
    lift = lifts.get(selected_lift.pk) if selected_lift else None
    other = lifts.get(selected_other.pk) if selected_other else None
    validated['building'] = building
    # Record the duty assignment independently of the mechanic's regular lift assignments.
    routing_at = offline_at or timezone.now()
    active_shifts = DutyShift.objects.filter(organization=company, start__lte=routing_at, end__gt=routing_at).order_by('-start','-pk')
    routing = active_shifts.select_for_update().first()
    from .duty_routing import decision
    route = decision(company, routing, routing_at)
    duty_shift = None
    if routing and route != 'lift':
        try:
            assignee = eligible_assignee(user, routing.technician_id)
            duty_shift = routing
        except ValidationError:
            if route == 'shift' and validated.get('priority') != Ticket.Priority.ENTRAPMENT:
                raise
            # A broken roster must not prevent registration of an emergency.
            assignee = eligible_assignee(user, selected.pk) if selected and route != 'shift' else None
    else:
        assignee = eligible_assignee(user, selected.pk if hasattr(selected, 'pk') else selected) if selected else None
    if route == 'lift' and len(lifts) > 1 and assignee is None and len({row.assigned_technician_id for row in lifts.values()}) > 1:
        raise ValidationError({'assigned_to': 'У лифтов разное закрепление. Выберите одного исполнителя для заявки.'})
    if assignee is None and validated.get('priority') == Ticket.Priority.ENTRAPMENT:
        for shift in active_shifts:
            try:
                assignee = eligible_assignee(user, shift.technician_id)
                duty_shift = shift
                break
            except ValidationError:
                continue
    if route == 'lift' and assignee is None and validated.get('priority') != Ticket.Priority.ENTRAPMENT and lift and lift.assigned_technician_id:
        try:
            assignee = eligible_assignee(user, lift.assigned_technician_id)
        except ValidationError:
            pass
    # A manual assignee during regular lift routing is not a duty assignment.
    if (duty_shift is None and selected and routing and assignee and assignee.pk == routing.technician_id
            and (route != 'lift' or priority == Ticket.Priority.ENTRAPMENT)):
        duty_shift = routing
    # The administrator's assignment and a mechanic's deliberate self-registration
    # can start ordinary work without another tap. Emergency entrapment retains
    # its existing explicit acceptance and acknowledgement workflow.
    from .notification_preferences import AUTO_DUTY_ACCEPT_REASON
    auto_accept = bool(
        priority != Ticket.Priority.ENTRAPMENT and assignee and (
            duty_shift is not None and route != 'lift'
            or role(user) == 'MECHANIC' and assignee.pk == technician_id(user)
            and is_on_duty(user, routing_at)
        )
    )
    ticket = Ticket.objects.create(
        organization=org(user), created_by=user,
        status=Ticket.Status.IN_PROGRESS if auto_accept else Ticket.Status.NEW,
        accepted_at=timezone.now() if auto_accept else None,
        assigned_to=assignee, duty_shift=duty_shift, repair='', **validated,
    )
    if extras:
        ticket.extra_elevators.set([lifts[row.pk] for row in extras])
    add_event(ticket, user, 'created', after=ticket.status,
              reason=AUTO_DUTY_ACCEPT_REASON if auto_accept else (
                  'Дежурный недоступен. Срочно назначьте исполнителя.'
                  if (ticket.priority == Ticket.Priority.ENTRAPMENT or route != 'lift') and assignee is None else ''))
    if auto_accept:
        AuditEvent.objects.create(organization=company, action='ticket.auto_accepted',
                                  object_id=str(ticket.pk), details={'technician': assignee.pk,
                                      'route': route, 'duty_shift': duty_shift.pk if duty_shift else None})
    return ticket


@transaction.atomic
def accept_ticket(user, ticket_id, *, push_context=None):
    ticket = Ticket.objects.select_for_update(of=('self',)).select_related('elevator').get(pk=ticket_id, organization=org(user))
    check_push_context(user, ticket, push_context, accept_ticket=True)
    if not can_accept_ticket(user, ticket):
        raise PermissionDenied('Новую заявку принимает назначенный механик. Заявку без исполнителя может принять дежурный.')
    now = timezone.now()
    technician = technician_id(user)
    if not ticket.responsible_id:
        ticket.duty_shift = DutyShift.objects.filter(
            organization=ticket.organization, technician_id=technician, start__lte=now, end__gt=now,
        ).order_by('-start', '-pk').first()
    ticket.assigned_to_id = technician
    ticket.accepted_at = now
    ticket.status = Ticket.Status.IN_PROGRESS
    ticket.save(update_fields=['assigned_to','duty_shift','accepted_at','status','updated_at'])
    add_event(ticket, user, 'accepted', before=Ticket.Status.NEW, after=Ticket.Status.IN_PROGRESS)
    return ticket


def entrapment_acknowledged(ticket):
    if ticket.priority != Ticket.Priority.ENTRAPMENT:
        return False
    from .ticket_delivery import DISPATCH
    latest = ticket.events.filter(action__in=(*DISPATCH, 'entrapment_acknowledged'))
    return latest.order_by('-pk').values_list('action', flat=True).first() == 'entrapment_acknowledged'


def can_acknowledge_entrapment(user, ticket):
    if (ticket.priority != Ticket.Priority.ENTRAPMENT
            or ticket.status in (Ticket.Status.DONE, Ticket.Status.CANCELED)
            or role(user) != 'MECHANIC'):
        return False
    if ticket.responsible_id:
        from .ticket_delivery import DISPATCH, active_confirmation_duty
        latest = ticket.events.filter(action__in=DISPATCH).order_by('-pk').values_list('action', flat=True).first()
        if latest == 'reassigned' and ticket.assigned_to_id:
            return technician_id(user) == ticket.assigned_to_id
        # An explicitly assigned new call also needs a confirmer during a duty gap.
        if latest in ('created', 'escalated'):
            if is_on_duty(user):
                return True
            if technician_id(user) != ticket.responsible_id:
                return False
            from .notification_preferences import ticket_recipients
            mechanics = ticket_recipients(ticket, latest).filter(role='MECHANIC')
            return not active_confirmation_duty(ticket, mechanics).exists()
    return is_on_duty(user)


@transaction.atomic
def acknowledge_entrapment(user, ticket_id, *, push_context=None, expected_updated_at=None):
    ticket = Ticket.objects.select_for_update().get(pk=ticket_id, organization=org(user))
    check_push_context(user, ticket, push_context)
    if not can_acknowledge_entrapment(user, ticket):
        raise PermissionDenied('Активное застревание подтверждает назначенный механик или дежурный, если вызов не переназначен.')
    if push_context is None or expected_updated_at is not None:
        check_confirmation_version(ticket, expected_updated_at)
    if not entrapment_acknowledged(ticket):
        add_event(ticket, user, 'entrapment_acknowledged', before=ticket.status, after=ticket.status)
    return ticket


@transaction.atomic
def complete_ticket(user, ticket_id, work_description, people_released=False, *, expected_updated_at=None):
    ticket = Ticket.objects.select_for_update().get(pk=ticket_id, organization=org(user))
    # Serialize physical lift state across concurrent tickets for the same lift.
    from .models import Elevator
    elevator = Elevator.objects.select_for_update().get(pk=ticket.elevator_id) if ticket.elevator_id else None
    if ticket.status == Ticket.Status.DONE and ticket.repair == str(work_description or '').strip():
        last = ticket.events.filter(action='completed').order_by('-pk').first()
        if last and last.actor_id == user.pk:
            return ticket
    if not can_complete_ticket(user, ticket):
        raise PermissionDenied('Завершить заявку может администратор, её исполнитель или действующий дежурный механик.')
    if ticket.priority == Ticket.Priority.ENTRAPMENT and people_released is not True:
        raise ValidationError({'people_released': 'Подтвердите, что люди освобождены из кабины.'})
    text = work_description.strip() if isinstance(work_description, str) else ''
    if not 3 <= len(text) <= 4000:
        raise ValidationError({'work_description': 'Укажите выполненные работы (3–4000 символов).'})
    check_confirmation_version(ticket, expected_updated_at)
    previous = ticket.status
    ticket.repair = text
    ticket.completed_at = timezone.now()
    ticket.status = Ticket.Status.DONE
    ticket.save(update_fields=['repair','completed_at','status','updated_at'])
    if elevator and ticket.stopped_at and not Ticket.objects.filter(elevator=elevator, stopped_at__isnull=False).exclude(status__in=[Ticket.Status.DONE, Ticket.Status.CANCELED]).exists():
        elevator.stopped_at, elevator.stop_reason = None, ''
        elevator.save(update_fields=['stopped_at', 'stop_reason'])
    comment = TicketComment.objects.create(
        organization=ticket.organization, ticket=ticket, author=user,
        kind='RESULT', body=text,
    )
    enqueue_comment_receipts(comment, push=False)
    add_event(ticket, user, 'completed', before=previous, after=Ticket.Status.DONE)
    return ticket


@transaction.atomic
def stop_ticket(user, ticket_id, reason):
    ticket = Ticket.objects.select_for_update().get(pk=ticket_id, organization=org(user))
    if not can_stop_ticket(user, ticket):
        raise PermissionDenied('Остановку отмечает исполнитель заявки в работе.')
    if not ticket.elevator_id:
        raise ValidationError('Сначала уточните лифт, чтобы зафиксировать его остановку.')
    text = str(reason or '').strip()
    if not 5 <= len(text) <= 1000:
        raise ValidationError({'reason': 'Укажите причину остановки (5–1000 символов).'})
    from .models import Elevator
    elevator = Elevator.objects.select_for_update().get(pk=ticket.elevator_id) if ticket.elevator_id else None
    now = timezone.now()
    ticket.status, ticket.stopped_at, ticket.stop_reason = Ticket.Status.STOPPED, now, text
    ticket.save(update_fields=['status', 'stopped_at', 'stop_reason', 'updated_at'])
    elevator.stopped_at, elevator.stop_reason = elevator.stopped_at or now, text
    elevator.save(update_fields=['stopped_at', 'stop_reason'])
    add_event(ticket, user, 'stopped', before=Ticket.Status.IN_PROGRESS,
              after=Ticket.Status.STOPPED, reason=text)
    return ticket


@transaction.atomic
def resume_ticket(user, ticket_id):
    ticket = Ticket.objects.select_for_update().get(pk=ticket_id, organization=org(user))
    if ticket.status not in (Ticket.Status.STOPPED, Ticket.Status.LONG_REPAIR) or not can_finish_ticket(user, ticket):
        raise PermissionDenied('Продолжить ремонт может исполнитель остановленной заявки.')
    previous = ticket.status
    ticket.status = Ticket.Status.IN_PROGRESS
    ticket.save(update_fields=['status', 'updated_at'])
    # Resuming repair does not certify that the physical lift works again.
    add_event(ticket, user, 'resumed', before=previous, after=Ticket.Status.IN_PROGRESS)
    return ticket


@transaction.atomic
def defer_repair(user, ticket_id, reason, expected_date=None):
    ticket = Ticket.objects.select_for_update().get(pk=ticket_id, organization=org(user))
    if not can_finish_ticket(user, ticket):
        raise PermissionDenied('Длительный ремонт отмечает исполнитель заявки.')
    text = reason.strip() if isinstance(reason, str) else ''
    if not 5 <= len(text) <= 1000:
        raise ValidationError({'reason': 'Укажите причину длительного ремонта (5–1000 символов).'})
    try:
        due = date.fromisoformat(expected_date) if expected_date not in (None, '') else None
    except (ValueError, TypeError):
        raise ValidationError({'expected_date': 'Укажите дату ГГГГ-ММ-ДД.'})
    previous = ticket.status
    ticket.status = Ticket.Status.LONG_REPAIR
    ticket.long_repair_reason = text
    ticket.expected_repair_date = due
    ticket.save(update_fields=['status', 'long_repair_reason', 'expected_repair_date', 'updated_at'])
    add_event(ticket, user, 'long_repair', before=previous, after=ticket.status,
              reason=(f'{text} · до {due.isoformat()}' if due else text)[:1000])
    return ticket


@transaction.atomic
def cancel_ticket(user, ticket_id, reason, outcome=None, *, expected_updated_at=None):
    ticket = Ticket.objects.select_for_update().get(pk=ticket_id, organization=org(user))
    if ticket.status == Ticket.Status.CANCELED:
        raise ValidationError('Заявка уже отменена.')
    if not can_cancel_ticket(user, ticket):
        raise PermissionDenied('Отменить заявку может только дежурный, диспетчер или руководитель.')
    text = str(reason or '').strip()
    if not 5 <= len(text) <= 1000:
        raise ValidationError({'reason': 'Укажите причину отмены (5–1000 символов).'})
    if ticket.elevator_id and ticket.stopped_at and ticket.status != Ticket.Status.DONE:
        from .models import Elevator
        lift = Elevator.objects.select_for_update().get(pk=ticket.elevator_id)
        if lift.stopped_at and not Ticket.objects.filter(elevator=lift, stopped_at__isnull=False
                ).exclude(pk=ticket.pk).exclude(status__in=[Ticket.Status.DONE, Ticket.Status.CANCELED]).exists():
            raise ValidationError('Это последняя заявка, фиксирующая остановку лифта. Передайте её ответственному или завершите после работ.')
    if ticket.priority == Ticket.Priority.ENTRAPMENT and ticket.status != Ticket.Status.DONE:
        if outcome != 'false_alarm':
            raise ValidationError({'outcome': 'Отменить застревание можно после подтверждения ложного вызова. Если люди освобождены, завершите заявку или переведите её в ремонт.'})
        text = ('Подтверждён ложный вызов: ' + text)[:1000]
    check_confirmation_version(ticket, expected_updated_at)
    previous = ticket.status
    ticket.status = Ticket.Status.CANCELED
    ticket.canceled_by = user
    ticket.canceled_at = timezone.now()
    ticket.cancellation_reason = text
    ticket.save(update_fields=['status','canceled_by','canceled_at','cancellation_reason','updated_at'])
    add_event(ticket, user, 'canceled', before=previous, after=Ticket.Status.CANCELED, reason=text)
    return ticket


@transaction.atomic
def add_comment(user, ticket_id, body):
    ticket = Ticket.objects.select_for_update().get(pk=ticket_id, organization=org(user))
    if ticket.status not in (Ticket.Status.NEW, Ticket.Status.IN_PROGRESS, Ticket.Status.STOPPED, Ticket.Status.LONG_REPAIR):
        raise PermissionDenied('Завершённая или отменённая заявка доступна только для чтения.')
    if not (can_finish_ticket(user, ticket) or role(user) in PRIVILEGED or is_on_duty(user)):
        raise PermissionDenied('Добавлять комментарии вправе исполнитель или дежурный.')
    text = str(body or '').strip()
    if not 1 <= len(text) <= 4000:
        raise ValidationError({'body': 'Комментарий обязателен (до 4000 символов).'})
    comment = TicketComment.objects.create(
        organization=ticket.organization, ticket=ticket, author=user, body=text,
    )
    add_event(ticket, user, 'commented', before=ticket.status, after=ticket.status)
    enqueue_comment_receipts(comment)
    return comment


@transaction.atomic
def reassign_ticket(user, ticket_id, assigned_to, reason):
    if not can_assign_ticket(user):
        raise PermissionDenied('Назначение исполнителя доступно диспетчеру, дежурному или руководителю.')
    ticket = Ticket.objects.select_for_update().get(pk=ticket_id, organization=org(user))
    if ticket.status not in (Ticket.Status.NEW, Ticket.Status.IN_PROGRESS, Ticket.Status.STOPPED, Ticket.Status.LONG_REPAIR):
        raise ValidationError('Переназначить можно только открытую заявку.')
    text = str(reason or '').strip()
    if not 5 <= len(text) <= 1000:
        raise ValidationError({'reason': 'Укажите причину переназначения (5–1000 символов).'})
    from .models import Technician
    try:
        assignee_id = int(assigned_to)
    except (TypeError, ValueError, OverflowError):
        raise ValidationError({'assigned_to': 'Выберите корректного механика.'})
    if assignee_id <= 0:
        raise ValidationError({'assigned_to': 'Выберите корректного механика.'})
    person = Technician.objects.filter(
        pk=assignee_id, organization=org(user), active=True,
    ).first()
    if not person or not Membership.objects.filter(
        organization=org(user), technician=person, active=True,
        role='MECHANIC', user__is_active=True,
    ).exists():
        raise ValidationError({'assigned_to': 'Выберите механика с действующим аккаунтом организации.'})
    if ticket.assigned_to_id == person.pk:
        return ticket
    return change_assignee(ticket, person, user, text)


def repair_assignee(user, ticket, assigned_to):
    if assigned_to is None:
        return None
    if not can_assign_ticket(user):
        raise PermissionDenied('Назначение исполнителя доступно диспетчеру, дежурному или руководителю.')
    if type(assigned_to) is not int or assigned_to <= 0:
        raise ValidationError({'assigned_to': 'Выберите корректного механика.'})
    person = eligible_assignee(user, assigned_to)
    return person if person.pk != ticket.assigned_to_id else None


def change_assignee(ticket, person, actor, reason, *, allow_acceptance=False):
    previous = ticket.assigned_to.full_name if ticket.assigned_to_id else 'Не назначен'
    before = ticket.status
    ticket.assigned_to = person
    ticket.duty_shift_id = None
    # Legacy ASSIGNED tickets need to reach NEW so the mechanic can accept them.
    if allow_acceptance and before == Ticket.Status.ASSIGNED:
        ticket.status = Ticket.Status.NEW
    ticket.save(update_fields=['assigned_to','duty_shift','status','updated_at'])
    current = person.full_name if person else ('По закреплению' if ticket.responsible_id else 'Не назначен')
    add_event(ticket, actor, 'reassigned', before=before, after=ticket.status,
              reason=(f'{previous} → {current}. {reason}')[:1000])
    return ticket



def enqueue_comment_receipts(comment, *, push=True):
    ticket, user = comment.ticket, comment.author
    from .notification_content import comment_location, comment_title
    from .notification_inbox import _enqueue
    from .notification_preferences import ticket_recipients
    users = ticket_recipients(ticket, 'commented').exclude(user=user).values_list('user_id', flat=True)
    _enqueue(ticket.organization, users, 'ticket_comment', comment.pk, 'comment',
             comment_title(comment_location(ticket)), 'ticket', ticket.pk, push=push, body=comment.body)


def can_identify_lift(user, ticket):
    return bool(ticket.building_id and not ticket.elevator_id and ticket.status in (Ticket.Status.NEW, Ticket.Status.IN_PROGRESS, Ticket.Status.STOPPED, Ticket.Status.LONG_REPAIR)
                and (can_assign_ticket(user) or can_finish_ticket(user, ticket)))


@transaction.atomic
def identify_lift(user, ticket_id, elevator_id):
    ticket = Ticket.objects.select_for_update().get(pk=ticket_id, organization=org(user))
    if not can_identify_lift(user, ticket):
        raise PermissionDenied('Уточнить лифт может диспетчер, дежурный или исполнитель открытой заявки без лифта.')
    from .models import Elevator
    if type(elevator_id) is not int or elevator_id <= 0:
        raise ValidationError({'elevator': 'Выберите лифт.'})
    lift = Elevator.objects.select_for_update().filter(pk=elevator_id, organization=org(user), building_id=ticket.building_id, active=True).first()
    if not lift:
        raise ValidationError({'elevator': 'Выберите действующий лифт в доме этой заявки.'})
    ticket.elevator = lift
    ticket.save(update_fields=['elevator','updated_at'])
    add_event(ticket, user, 'lift_identified', before=ticket.status, after=ticket.status,
              reason='Уточнён лифт: '+str(lift.display_number))
    return ticket


def current_ticket_title(ticket):
    """Retire the generated entrapment prefix while keeping the actual problem text."""
    if ticket.priority != Ticket.Priority.ENTRAPMENT:
        return re.sub(r'^Застревание(?=$|\s*[:—–-])', 'Ремонт', ticket.title, count=1, flags=re.IGNORECASE)
    return ticket.title


def can_change_ticket_type(user, ticket):
    return ticket.status in (Ticket.Status.NEW,Ticket.Status.IN_PROGRESS,Ticket.Status.STOPPED,Ticket.Status.LONG_REPAIR) and (role(user) in PRIVILEGED or is_on_duty(user) or can_finish_ticket(user,ticket))


def require_entrapment_release(previous_priority, people_released):
    if previous_priority == Ticket.Priority.ENTRAPMENT and people_released is not True:
        raise ValidationError({'people_released': 'Подтвердите, что люди освобождены из кабины.'})


def record_ticket_type_change(ticket, user, previous_priority, reason):
    add_event(ticket, user, 'type_changed', before=previous_priority, after=ticket.priority, reason=reason)
    if ticket.priority == Ticket.Priority.ENTRAPMENT:
        add_event(ticket, user, 'escalated', before=ticket.status, after=ticket.status, reason=reason)


@transaction.atomic
def change_ticket_type(user, ticket_id, priority, reason, people_released=False, *, expected_updated_at=None):
    company = org(user)
    if priority == Ticket.Priority.ENTRAPMENT:
        from .duty_flow import lock_duty_boundary
        lock_duty_boundary(company.pk)
    ticket=Ticket.objects.select_for_update().get(pk=ticket_id,organization=company)
    if not can_change_ticket_type(user,ticket):
        raise PermissionDenied('Изменить тип открытой заявки может исполнитель, дежурный или диспетчер.')
    if priority not in Ticket.Priority.values:
        raise ValidationError({'priority':'Выберите тип заявки.'})
    if priority == Ticket.Priority.ENTRAPMENT and ticket.second_elevator_id:
        raise ValidationError({'priority': 'Для застревания оформите отдельную заявку на нужный лифт.'})
    text=reason.strip() if isinstance(reason,str) else ''
    if not 5<=len(text)<=1000:
        raise ValidationError({'reason':'Укажите причину изменения (5–1000 символов).'})
    before=ticket.priority
    if before==priority:
        raise ValidationError({'priority':'Этот тип уже установлен.'})
    require_entrapment_release(before, people_released)
    check_confirmation_version(ticket, expected_updated_at)
    ticket.priority=priority
    ticket.title=current_ticket_title(ticket)
    ticket.save(update_fields=['priority','title','updated_at'])
    record_ticket_type_change(ticket, user, before, text)
    return ticket


@transaction.atomic
def transfer_to_repair(user, ticket_id, description='', people_released=False, assigned_to=None, *, expected_updated_at=None):
    ticket = Ticket.objects.select_for_update().get(pk=ticket_id, organization=org(user))
    if not isinstance(description, str) or len(description.strip()) > 900:
        raise ValidationError({'description': 'Описание должно быть текстом до 900 символов.'})
    text = description.strip()
    reason = 'Люди освобождены. ' + ('Осталось исправить: ' + text if text else 'Требуется дальнейший ремонт.')
    if ticket.priority != Ticket.Priority.ENTRAPMENT:
        last = ticket.events.filter(action='type_changed').order_by('-pk').first()
        if (ticket.priority == Ticket.Priority.NORMAL and can_change_ticket_type(user, ticket)
                and people_released is True and last and last.actor_id == user.pk
                and last.before == Ticket.Priority.ENTRAPMENT and last.reason == reason):
            if repair_assignee(user, ticket, assigned_to):
                raise ValidationError({'assigned_to': 'Заявка уже передана в ремонт. Обновите карточку.'})
            return ticket
        raise ValidationError('В ремонт переводится открытая заявка на застревание.')
    # Keep the existing type-change guard, tenant lock and immutable event history.
    ticket = change_ticket_type(user, ticket_id, Ticket.Priority.NORMAL, reason, people_released,
                                expected_updated_at=expected_updated_at)
    assignee = repair_assignee(user, ticket, assigned_to)
    add_event(ticket,user,'repair_requested',before=ticket.status,after=ticket.status,reason=text or 'Требуется дальнейший ремонт после освобождения людей.')
    if text:
        ticket.title = text.splitlines()[0][:200]
        ticket.save(update_fields=['title','updated_at'])
    if assignee:
        change_assignee(ticket, assignee, user, reason)
    return ticket

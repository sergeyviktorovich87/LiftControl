"""Audited acknowledgment and consensual handover; no permanent duty role."""
from datetime import timedelta
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from .access import org, manager, role, technician_id, audit
from .models import AuditEvent, DutyShift, DutySwap, Membership, Organization, Technician, Ticket
from .roster import get_config, on_leave


EARLY_ACCEPT_WINDOW = timedelta(hours=2)


def lock_duty_boundary(organization_id):
    """Serialize shift handover with new alarms and priority escalation."""
    Organization.objects.select_for_update(no_key=True).get(pk=organization_id)


def current_shift(user):
    now = timezone.now()
    return DutyShift.objects.filter(organization=org(user), start__lte=now, end__gt=now).select_related('technician').order_by('-start','-pk').first()


def shift_data(shift):
    if not shift:
        return None
    from .duty_auto_accept import auto_accepted_at
    return {'id':shift.pk,'technician':shift.technician_id,'technician_name':shift.technician.full_name,
            'start':shift.start,'end':shift.end,'acknowledged_at':shift.acknowledged_at,
            'auto_accepted_at':auto_accepted_at(shift),
            'assignment_mode':shift.assignment_mode,'updated_at':shift.updated_at}


def swap_data(row):
    return {'id':row.pk,'shift':row.shift_id,'start':row.shift.start,'end':row.shift.end,
            'source':row.source_technician_id,'source_name':row.source_technician.full_name,
            'target':row.target_technician_id,'target_name':row.target_technician.full_name,
            'reason':row.reason,'status':row.status,'created_at':row.created_at}


def early_shift(organization, now, current=None, *, lock=False):
    shifts = DutyShift.objects.filter(organization=organization)
    if lock:
        shifts = shifts.select_for_update()
    active = list(shifts.filter(start__lte=now, end__gt=now).order_by('-start', '-pk')[:2])
    if len(active) != 1 or (current and active[0].pk != current.pk):
        return None, None
    previous = active[0]
    if previous.start >= now:
        return None, None
    incoming = shifts.filter(start__gt=now).order_by('start', 'pk').first()
    if not incoming or incoming.start != previous.end or incoming.start - now > EARLY_ACCEPT_WINDOW:
        return None, None
    if shifts.filter(start__lt=incoming.end, end__gt=now).exclude(pk__in=[previous.pk, incoming.pk]).exists():
        return None, None
    return previous, incoming


@transaction.atomic
def acknowledge(user, shift_id, early=False, push_context=None):
    company = org(user)
    lock_duty_boundary(company.pk)
    shift = get_object_or_404(DutyShift.objects.select_for_update(), pk=shift_id, organization=company)
    now = timezone.now()
    if role(user) != 'MECHANIC' or technician_id(user) != shift.technician_id or shift.end <= now:
        raise PermissionDenied('Принять можно только своё незавершённое дежурство.')
    if push_context is not None:
        from .duty_shift_reminders import check_acknowledgement
        check_acknowledgement(user, shift, push_context, now)
        if early or now < shift.start:
            raise ValidationError("Принять смену из уведомления можно только после её начала.")
    if shift.acknowledged_at:
        return shift_data(shift)
    scheduled_start = shift.start
    if now < shift.start:
        previous, candidate = early_shift(shift.organization, now, lock=True)
        if not candidate or candidate.pk != shift.pk:
            raise PermissionDenied('Досрочно можно принять ближайшую смену не раньше чем за два часа до её начала, без разрыва в графике.')
        if early is not True:
            raise ValidationError('Подтвердите досрочную передачу дежурства.')
        if on_leave(get_config(shift.organization), shift.technician_id, now, shift.end, shift.organization):
            raise ValidationError('Сменщик в отпуске в этом интервале.')
        if Ticket.objects.filter(organization=shift.organization, priority=Ticket.Priority.ENTRAPMENT
                                 ).exclude(status__in=(Ticket.Status.DONE, Ticket.Status.CANCELED)).exists():
            raise ValidationError('Есть открытое застревание. Досрочная передача смены сейчас недоступна.')
        previous.end = now
        previous.save(update_fields=['end', 'updated_at'])
        shift.start = now
    if scheduled_start <= now:
        from .duty_auto_accept import accept_locked
        accept_locked(Organization.objects.get(pk=company.pk), now, expected_shift_id=shift.pk)
    shift.acknowledged_at, shift.acknowledged_by = now, user
    fields = ['acknowledged_at', 'acknowledged_by']
    if scheduled_start != shift.start:
        fields += ['start', 'updated_at']
    shift.save(update_fields=fields)
    event = audit(user, 'duty.shift_taken', shift.pk, {'scheduled_start': scheduled_start.isoformat(),
                                                    'effective_at': now.isoformat()})
    AuditEvent.objects.filter(pk=event.pk).update(created_at=now)
    audit(user, 'duty.acknowledged', shift.pk)
    return shift_data(shift)


@transaction.atomic
def request_swap(user, shift_id, target_id, reason):
    organization = org(user)
    Organization.objects.select_for_update().get(pk=organization.pk)
    shift = get_object_or_404(DutyShift.objects.select_for_update(), pk=shift_id, organization=organization)
    now = timezone.now()
    # Ordinary mechanics can request replacement of their active shift only.
    # Preserve the manager's administrative scheduling/exception workflow.
    if role(user) == 'MECHANIC':
        if technician_id(user) != shift.technician_id or not shift.start <= now < shift.end:
            raise PermissionDenied('Запросить подмену можно только для своего текущего дежурства.')
    elif not manager(user):
        raise PermissionDenied('Нет прав для запроса подмены.')
    text = str(reason or '').strip()
    if not 5 <= len(text) <= 1000:
        raise ValidationError('Укажите причину подмены (5–1000 символов).')
    from .organizations import technician_number
    target = get_object_or_404(Technician, pk=technician_number(target_id), organization=organization, active=True)
    if target.pk == shift.technician_id or shift.end <= timezone.now():
        raise ValidationError('Выберите другого механика для незавершённой смены.')
    if not Membership.objects.filter(organization=organization, technician=target, role='MECHANIC', active=True, user__is_active=True).exists():
        raise ValidationError('У сменщика должен быть действующий аккаунт в этой организации.')
    if on_leave(get_config(organization), target.pk, max(shift.start, timezone.now()), shift.end, organization):
        raise ValidationError('Сменщик в отпуске на эту смену.')
    if shift.swaps.filter(status='PENDING').exists():
        raise ValidationError('Запрос подмены уже отправлен. Отмените его перед новым запросом.')
    row = DutySwap.objects.create(organization=organization, shift=shift, source_technician=shift.technician,
            target_technician=target, shift_version=shift.updated_at, reason=text, requested_by=user)
    audit(user, 'duty.swap_requested', row.pk, {'shift':shift.pk,'from':shift.technician_id,'to':target.pk,'reason':text})
    return row


@transaction.atomic
def resolve_swap(user, swap_id, accept):
    organization = org(user)
    Organization.objects.select_for_update().get(pk=organization.pk)
    row = get_object_or_404(DutySwap.objects.select_for_update(), pk=swap_id, organization=organization)
    shift = DutyShift.objects.select_for_update().get(pk=row.shift_id)
    if row.status != 'PENDING':
        raise ValidationError('Запрос уже обработан.')
    tid = technician_id(user)
    if accept:
        if role(user) != 'MECHANIC' or tid != row.target_technician_id:
            raise PermissionDenied('Подмену подтверждает только выбранный сменщик.')
        now = timezone.now()
        if shift.end <= now or shift.technician_id != row.source_technician_id or shift.updated_at != row.shift_version:
            raise ValidationError('График изменился или смена завершена. Создайте новый запрос.')
        if on_leave(get_config(organization), tid, max(shift.start, now), shift.end, organization):
            raise ValidationError('Сменщик в отпуске на эту смену.')
        old_end = shift.end
        if shift.start < now:
            shift.end = now
            shift.save(update_fields=['end','updated_at'])
            replacement = DutyShift.objects.create(organization=organization, technician_id=tid, start=now,
                end=old_end, kind='custom', acknowledged_at=now, acknowledged_by=user, assignment_mode=shift.assignment_mode)
        else:
            shift.technician_id, shift.acknowledged_at, shift.acknowledged_by = tid, None, None
            shift.save(update_fields=['technician','acknowledged_at','acknowledged_by','updated_at'])
            replacement = shift
        row.status = 'ACCEPTED'
        audit(user, 'duty.swap_accepted', row.pk, {'shift':shift.pk,'replacement':replacement.pk,
              'from':row.source_technician_id,'to':tid,'reason':row.reason,'effective_at':replacement.start.isoformat()})
    else:
        if not manager(user) and user.pk != row.requested_by_id and tid != row.target_technician_id:
            raise PermissionDenied('Нет прав на отмену запроса.')
        row.status = 'CANCELED'
        audit(user, 'duty.swap_canceled', row.pk)
    row.resolved_at, row.resolved_by = timezone.now(), user
    row.save(update_fields=['status','resolved_at','resolved_by'])
    return row

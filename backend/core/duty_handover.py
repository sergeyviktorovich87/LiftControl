"""Return active tickets from a finished duty shift to the lift's mechanic."""
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import Elevator, Membership, Technician, Ticket
from .notification_inbox import _enqueue
from .ticket_flow import PRIVILEGED, add_event, change_assignee

OPEN_STATES = (
    Ticket.Status.NEW, Ticket.Status.ASSIGNED, Ticket.Status.IN_PROGRESS,
    Ticket.Status.STOPPED, Ticket.Status.LONG_REPAIR,
)


def due_tickets(now):
    return Ticket.objects.filter(
        duty_shift__end__lte=now, duty_shift__organization_id=F('organization_id'),
        status__in=OPEN_STATES,
    )


def lift_mechanic(ticket):
    lift_ids = {ticket.elevator_id, ticket.second_elevator_id} - {None}
    lift_ids.update(ticket.extra_elevators.values_list('pk', flat=True))
    if not lift_ids:
        return None
    assigned = list(Elevator.objects.filter(
        pk__in=lift_ids, organization_id=ticket.organization_id, active=True, deleted_at__isnull=True,
    ).values_list('assigned_technician_id', flat=True))
    if len(assigned) != len(lift_ids) or None in assigned or len(set(assigned)) != 1:
        return None
    return Technician.objects.filter(
        pk=assigned[0], organization_id=ticket.organization_id, active=True,
        membership__organization_id=ticket.organization_id, membership__active=True,
        membership__role='MECHANIC', membership__user__is_active=True,
    ).first()


@transaction.atomic
def handover(ticket_id, now):
    ticket = due_tickets(now).select_for_update(of=('self',), skip_locked=True).filter(pk=ticket_id).first()
    if ticket is None:
        return False

    mechanic = lift_mechanic(ticket)
    if mechanic is not None and (mechanic.pk != ticket.assigned_to_id or ticket.status == Ticket.Status.ASSIGNED):
        change_assignee(ticket, mechanic, None,
                        'Дежурство окончено. Заявка передана закреплённому механику.', allow_acceptance=True)
        return True

    ticket.duty_shift_id = None
    ticket.save(update_fields=['duty_shift'])
    if mechanic is None:
        reason = 'Дежурство окончено. У заявки нет одного действующего закреплённого механика. Назначьте исполнителя.'
        event = add_event(ticket, None, 'duty_handover_blocked',
                          before=ticket.status, after=ticket.status, reason=reason)
        managers = Membership.objects.filter(
            organization_id=ticket.organization_id, role__in=PRIVILEGED, active=True, user__is_active=True,
        ).values_list('user_id', flat=True)
        urgent = ticket.priority == Ticket.Priority.ENTRAPMENT
        title = f'Застревание №{ticket.pk}: требуется исполнитель' if urgent else f'Заявка №{ticket.pk}: требуется исполнитель'
        _enqueue(ticket.organization, managers, 'ticket', event.pk, event.action,
                 title, 'ticket', ticket.pk, push=urgent, is_entrapment=urgent, body=reason)
    return True


def handover_due_tickets(limit=100):
    now = timezone.now()
    candidates = list(due_tickets(now).order_by('duty_shift__end', 'pk').values_list('pk', flat=True)[:limit])
    return sum(handover(ticket_id, now) for ticket_id in candidates)

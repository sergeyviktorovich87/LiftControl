"""Read-only dispatch follow-up list, calculated from existing work records."""
from zoneinfo import ZoneInfo

from django.db.models import Q
from django.utils import timezone

from .models import Ticket
from .ticket_flow import current_ticket_title


def responsible(ticket):
    person = ticket.assigned_to
    if not person and ticket.elevator_id and not ticket.second_elevator_id and ticket.priority != Ticket.Priority.ENTRAPMENT:
        person = ticket.elevator.assigned_technician
    return person.full_name if person and person.active and person.organization_id == ticket.organization_id else ''


def ticket_row(ticket, reason, since, due=None, lift=None):
    return {
        'kind': reason, 'ticket_id': ticket.pk, 'lift_id': lift.pk if lift else ticket.elevator_id,
        'address': ticket.location_address, 'location': lift.display_number if lift else ticket.location_label,
        'title': current_ticket_title(ticket), 'responsible': responsible(ticket),
        'since': since, 'due': due,
    }


def intervention_rows(company, now, lifts, repair_tickets, chosen_repairs):
    today = timezone.localdate(now, ZoneInfo(company.timezone))
    waiting = Ticket.objects.filter(
        Q(elevator_id__in=lifts) | Q(second_elevator_id__in=lifts) | Q(extra_elevators__in=lifts) | Q(elevator__isnull=True, building__deleted_at__isnull=True),
        organization=company, accepted_at__isnull=True,
        status__in=[Ticket.Status.NEW, Ticket.Status.ASSIGNED],
    ).distinct().select_related('building', 'elevator__building', 'elevator__assigned_technician', 'assigned_to')
    attention = {'urgent': [], 'overdue': [], 'stopped': [], 'unassigned': [], 'unaccepted': []}
    for ticket in waiting.order_by('created_at', 'pk'):
        name = responsible(ticket)
        kind = 'unaccepted' if name else 'unassigned'
        bucket = 'urgent' if ticket.priority in (Ticket.Priority.ENTRAPMENT, Ticket.Priority.EMERGENCY) else kind
        attention[bucket].append(ticket_row(ticket, kind, ticket.created_at))

    overdue = [ticket for ticket in repair_tickets
               if ticket.status == Ticket.Status.LONG_REPAIR
               and ticket.expected_repair_date and ticket.expected_repair_date < today]
    overdue.sort(key=lambda ticket: (ticket.expected_repair_date, ticket.pk))
    for ticket in overdue:
        lift = next((lifts[key] for key in (ticket.elevator_id, ticket.second_elevator_id, *(row.pk for row in ticket.extra_elevators.all())) if key in lifts), None)
        if lift is None:
            continue
        since = lift.stopped_at or ticket.stopped_at or ticket.repair_started
        attention['overdue'].append(ticket_row(ticket, 'overdue', since, ticket.expected_repair_date, lift=lift))

    overdue_lifts = {ticket.elevator_id for ticket in overdue}
    stopped = sorted((lift for lift in lifts.values() if lift.stopped_at and lift.pk not in overdue_lifts),
                     key=lambda lift: (lift.stopped_at, lift.pk))
    for lift in stopped:
        ticket = chosen_repairs.get(lift.pk)
        if ticket:
            attention['stopped'].append(ticket_row(ticket, 'stopped', lift.stopped_at, lift=lift))
        else:
            person = lift.assigned_technician
            attention['stopped'].append({
                'kind': 'stopped', 'ticket_id': None, 'lift_id': lift.pk,
                'address': lift.building.address, 'location': lift.display_number,
                'title': lift.stop_reason, 'since': lift.stopped_at, 'due': None,
                'responsible': person.full_name if person and person.active and person.organization_id == company.pk else '',
            })
    return [row for group in attention.values() for row in group]

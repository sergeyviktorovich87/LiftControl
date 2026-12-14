"""Validate and apply corrections to a locked ticket as one operation."""
from rest_framework.exceptions import PermissionDenied, ValidationError

from .models import Building, Elevator, Ticket
from .ticket_flow import (
    add_event, can_assign_ticket, can_change_ticket_type, change_assignee,
    current_ticket_title, eligible_assignee, record_ticket_type_change,
    require_entrapment_release,
)


LOCATION_FIELDS = {'building', 'elevator', 'second_elevator', 'extra_elevators'}
LABELS = {
    'building': 'адрес', 'elevator': 'лифт', 'second_elevator': 'второй лифт',
    'extra_elevators': 'дополнительные лифты', 'title': 'название',
    'description': 'описание', 'entrance_hint': 'подъезд / номер лифта',
    'floor_hint': 'этаж', 'contact_name': 'имя заявителя', 'contact_phone': 'телефон',
    'priority': 'тип / приоритет', 'assigned_to': 'исполнитель',
}


def validate_location(ticket, values):
    building = values.get('building', ticket.building)
    lifts = [
        values.get('elevator', ticket.elevator),
        values.get('second_elevator', ticket.second_elevator),
        *values.get('extra_elevators', ticket.extra_elevators.all()),
    ]
    if ticket.stopped_at and ticket.status not in (Ticket.Status.DONE, Ticket.Status.CANCELED):
        lift_id = lifts[0].pk if lifts[0] else None
        if lift_id != ticket.elevator_id or any(lifts[1:]):
            raise ValidationError({'elevator': 'Зафиксирована остановка лифта. Завершите работы по остановке перед сменой лифта.'})
    if building and not Building.objects.select_for_update().filter(
        pk=building.pk, organization_id=ticket.organization_id, deleted_at__isnull=True,
    ).exists():
        raise ValidationError({'building': 'Выберите действующий дом своей организации.'})
    lift_ids = [lift.pk for lift in lifts if lift]
    available = list(Elevator.objects.select_for_update().filter(
        pk__in=lift_ids, building=building, organization_id=ticket.organization_id,
        active=True, deleted_at__isnull=True,
    ).order_by('pk').values_list('pk', flat=True))
    if len(available) != len(lift_ids):
        raise ValidationError({'elevator': 'Выберите разные действующие лифты в указанном доме.'})


def apply_correction(user, ticket, serializer, fields, reason, people_released):
    values = serializer.validated_data
    keys = fields | ({'building'} if fields & LOCATION_FIELDS else set())
    changed = {
        key for key in keys
        if (set(ticket.extra_elevators.values_list('pk', flat=True)) != {lift.pk for lift in values[key]}
            if key == 'extra_elevators' else getattr(ticket, key) != values.get(key, getattr(ticket, key)))
    }
    if not changed:
        return ticket

    previous_priority = ticket.priority
    if 'priority' in changed:
        if not can_change_ticket_type(user, ticket):
            raise PermissionDenied('Изменение типа доступно для открытой заявки исполнителю, дежурному или диспетчеру.')
        require_entrapment_release(previous_priority, people_released)

    if changed & LOCATION_FIELDS:
        validate_location(ticket, values)
    previous_address = ticket.location_address
    assignee = values.get('assigned_to')
    if 'assigned_to' in changed:
        if not can_assign_ticket(user) or ticket.status in (Ticket.Status.DONE, Ticket.Status.CANCELED):
            raise PermissionDenied('Назначение исполнителя открытой заявки доступно диспетчеру, дежурному или руководителю.')
        if assignee:
            assignee = eligible_assignee(user, assignee.pk)
        elif ticket.status != Ticket.Status.NEW or values.get('priority', ticket.priority) == Ticket.Priority.ENTRAPMENT:
            raise ValidationError({'assigned_to': 'Для заявки в работе или застревания выберите исполнителя.'})

    # Save the final location before recording assignment or type notifications.
    updates = {key: values[key] for key in changed - {'assigned_to'}}
    if updates:
        ticket = serializer.update(ticket, updates)
    if 'assigned_to' in changed:
        change_assignee(ticket, assignee, user, reason)
    if 'priority' in changed:
        title = current_ticket_title(ticket)
        if title != ticket.title:
            ticket.title = title
            ticket.save(update_fields=['title', 'updated_at'])
        record_ticket_type_change(ticket, user, previous_priority, reason)
    elif ticket.priority == Ticket.Priority.ENTRAPMENT and ticket.status not in (Ticket.Status.DONE, Ticket.Status.CANCELED):
        if changed & (LOCATION_FIELDS | {'entrance_hint', 'floor_hint'}):
            add_event(ticket, user, 'escalated', before=ticket.status, after=ticket.status,
                      reason='Уточнено место застревания.')

    details = reason + '. Изменено: ' + ', '.join(LABELS[key] for key in sorted(changed))
    if previous_address != ticket.location_address:
        details += f'. Адрес: {previous_address or "без адреса"} → {ticket.location_address or "без адреса"}'
    add_event(ticket, user, 'corrected', before=ticket.status, after=ticket.status, reason=details[:1000])
    return ticket

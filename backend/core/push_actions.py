import json
from datetime import datetime
from django.utils.crypto import constant_time_compare, salted_hmac
from rest_framework.exceptions import PermissionDenied, ValidationError


def ticket_accept_context(ticket):
    # A description/contact correction does not change the job displayed in the push.
    scope = [
        ticket.organization_id, ticket.pk, ticket.status, ticket.priority, ticket.responsible_id,
        ticket.building_id, ticket.location_address, ticket.elevator_id, ticket.second_elevator_id,
        sorted(lift.pk for lift in ticket.extra_elevators.all()), ticket.entrance_hint, ticket.floor_hint,
    ]
    return salted_hmac('liftcontrol.push.accept', json.dumps(scope), algorithm='sha256').hexdigest()


def check_push_context(user, item, context, *, accept_ticket=False):
    """Validate a notification button against the locked current work item."""
    if context is None:
        return
    if not isinstance(context, dict) or context.get('recipient') != user.pk:
        raise PermissionDenied('Уведомление другого сотрудника.')
    if accept_ticket and 'ticket_context' in context:
        expected = context['ticket_context']
        if not isinstance(expected, str) or not constant_time_compare(expected, ticket_accept_context(item)):
            raise ValidationError('Место, исполнитель или статус заявки изменились. Откройте актуальную карточку.')
        return
    try:
        expected = datetime.fromisoformat(context['updated_at'])
    except (TypeError, ValueError, KeyError):
        raise ValidationError('Откройте актуальную карточку.')
    if expected != item.updated_at:
        raise ValidationError('Карточка изменилась. Проверьте её текущий статус.')

"""Authenticated access to full push notification content."""
from zoneinfo import ZoneInfo

from django.core import signing
from django.http import Http404
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from rest_framework import serializers
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .access import MemberAccess, org
from .models import (MobileSession, Membership, TicketEvent, PersonalTaskEvent,
                     ChatMessage, CommissioningMessage, CommissioningProgress,
                     TicketComment)
from .ticket_delivery import DeliveryThrottle
from .dispatch_content import dispatch_content

SALT = 'liftcontrol.notification-content.v1'


def ticket_text(event):
    t = event.ticket
    location = comment_location(t)
    return '\n'.join(filter(None, [location['address'], location['lifts'], t.title, t.description, event.reason]))


def comment_location(ticket):
    labels = []
    if ticket.elevator_id:
        lifts = [ticket.elevator, ticket.second_elevator, *ticket.extra_elevators.all()]
        for lift in filter(None, lifts):
            designation = lift.entrance.strip()
            folded = designation.casefold()
            if folded in ('правый', 'левый'):
                label = f'{designation.capitalize()} лифт'
            elif lift.entrance_kind == 'LIFT' and designation:
                label = designation if folded.startswith('лифт') else f'Лифт №{designation}'
            else:
                number = f'Зав. №{lift.factory_number}' if lift.factory_number else lift.display_number
                entrance = (designation if designation.casefold().startswith('подъезд')
                            else f'Подъезд {designation}') if designation else ''
                label = ' · '.join(filter(None, (entrance, f'Лифт · {number}')))
            labels.append(label)
    elif ticket.building_id:
        hint = ticket.entrance_hint.strip()
        if hint:
            labels.append(hint if hint.casefold().startswith('подъезд') else f'Подъезд {hint}')
        labels.append('Лифт не уточнён')
    return {
        'address': ticket.location_address or 'Без адреса',
        'lifts': (' / ' if ticket.elevator_id else ' · ').join(labels),
    }


def comment_title(location):
    return ' · '.join(filter(None, ('Комментарий', location['address'], location['lifts'])))


def task_text(event):
    t = event.task
    return '\n'.join(filter(None, [t.title, t.description, event.reason]))


@api_view(['GET'])
@permission_classes([MemberAccess])
def action_session(request):
    return Response({
        'id': request.user.pk, 'organization_id': org(request.user).pk,
        'csrf': get_token(request),
    }, headers={'Cache-Control': 'private, no-store'})


@api_view(['GET'])
@permission_classes([MemberAccess])
def web_ticket(request, pk):
    from .notification_preferences import NEW_TICKET_EVENTS, quiet_entrapment_acceptance, ticket_recipients
    from .self_push import _current_ticket
    from .push_actions import can_call_ticket, ticket_accept_context
    from .ticket_flow import can_accept_ticket, can_acknowledge_entrapment, entrapment_acknowledged

    identifier = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    recipient_id = identifier.run_validation(request.query_params.get('recipient', ''))
    event_id = identifier.run_validation(request.query_params.get('event', ''))
    if recipient_id != request.user.pk:
        raise PermissionDenied('Уведомление адресовано другому пользователю.')
    organization = org(request.user)
    event = get_object_or_404(
        TicketEvent.objects.select_related(
            'ticket__building', 'ticket__elevator__building', 'ticket__elevator__assigned_technician',
            'ticket__second_elevator', 'ticket__organization',
        ).prefetch_related('ticket__extra_elevators'),
        pk=event_id, organization=organization, ticket_id=pk, ticket__organization=organization,
    )
    ticket = event.ticket
    if not ticket_recipients(ticket, event.action).filter(user_id=recipient_id).exists():
        raise PermissionDenied('Нет доступа.')
    lifecycle = None
    if request.query_params.get('lifecycle') == '1':
        from .ticket_tray import current_event
        event, lifecycle = current_event(event)
        if lifecycle is None:
            raise Http404
        ticket = event.ticket
        if lifecycle == 'close':
            return Response({'lifecycle': lifecycle, 'event_id': event.pk, 'status': ticket.status},
                            headers={'Cache-Control': 'private, no-store'})
    active_alarm = ticket.priority == 'ENTRAPMENT' and event.action in NEW_TICKET_EVENTS
    if quiet_entrapment_acceptance(event) or (active_alarm and not _current_ticket(event, timezone.now())):
        raise Http404
    can_accept = can_accept_ticket(request.user, ticket)
    notice = dispatch_content(event)
    tray = {}
    if lifecycle == 'update':
        assigned = ticket.assigned_to
        tray = {'lifecycle': lifecycle, 'event_id': event.pk,
                'entrapment_acknowledged': entrapment_acknowledged(ticket),
                'assigned_to_name': assigned.full_name if assigned and assigned.organization_id == ticket.organization_id else ''}
    return Response({
        **tray,
        'notification_title': notice['title'],
        'notification_body': notice['body'],
        'status': ticket.status,
        'active_entrapment_alarm': active_alarm,
        'priority': ticket.priority,
        'updated_at': ticket.updated_at.isoformat(),
        'title': ticket.title,
        'address': ticket.location_address,
        'registered_label': 'Зарегистрирована: ' + timezone.localtime(
            ticket.created_at, ZoneInfo(organization.timezone)).strftime('%d.%m.%Y в %H:%M'),
        'body': ticket_text(event),
        'organization_name': organization.name,
        'can_accept': can_accept,
        'can_call': can_call_ticket(ticket),
        'accept_context': ticket_accept_context(ticket) if can_accept else None,
        'can_acknowledge_entrapment': (
            can_acknowledge_entrapment(request.user, ticket) and not entrapment_acknowledged(ticket)
        ),
    }, headers={'Cache-Control': 'private, no-store'})


def inbox_text(row, *, hide_warehouse=None, chat_bodies=None):
    if row.event_type == 'team_chat':
        if hide_warehouse is None:
            from .models import Membership
            hide_warehouse = Membership.objects.filter(organization_id=row.organization_id,
                user_id=row.user_id, role='DISPATCHER', active=True, user__is_superuser=False).exists()
        if hide_warehouse:
            body = chat_bodies.get(row.event_id) if chat_bodies is not None else ChatMessage.objects.filter(
                pk=row.event_id, organization_id=row.organization_id,
            ).values_list('body', flat=True).first()
            return (body or 'Вложения / карточка') if body is not None else ''

    if row.event_type == 'private_chat_message':
        return ''
    if row.body:
        return row.body
    company = row.organization_id
    if row.event_type == 'team_chat':
        obj = ChatMessage.objects.filter(pk=row.event_id, organization_id=company).first()
        return (obj.text_summary or 'Вложения / карточка') if obj else ''
    if row.event_type == 'commissioning_team_chat':
        return CommissioningMessage.objects.filter(pk=row.event_id, organization_id=company).values_list('text', flat=True).first() or 'Вложения'
    if row.event_type == 'commissioning_progress':
        return CommissioningProgress.objects.filter(pk=row.event_id, lift__project__organization_id=company).values_list('description', flat=True).first() or ''
    if row.event_type in ('ticket', 'ticket_delivery'):
        event = TicketEvent.objects.select_related('ticket__elevator__building', 'ticket__second_elevator').filter(pk=row.event_id, organization_id=company).first()
        return ticket_text(event) if event else ''
    if row.event_type == 'ticket_comment':
        return TicketComment.objects.filter(pk=row.event_id, organization_id=company).values_list('body', flat=True).first() or ''
    if row.event_type == 'task':
        event = PersonalTaskEvent.objects.select_related('task').filter(pk=row.event_id, task__organization_id=company).first()
        return task_text(event) if event else ''
    return row.body


def content_token(session, company, target, event):
    return signing.dumps([session.pk, company, target, event], salt=SALT)


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([DeliveryThrottle])
def fetch_content(request):
    raw = request.data.get('token')
    if not isinstance(raw, str) or len(raw) > 500:
        raise PermissionDenied('Недействительное уведомление.')
    try:
        session_id, company, target, event_id = signing.loads(raw, salt=SALT, max_age=900)
    except (signing.BadSignature, ValueError, TypeError) as exc:
        raise PermissionDenied('Уведомление устарело.') from exc
    session = get_object_or_404(MobileSession.objects.select_related('user'), pk=session_id,
        revoked_at__isnull=True, expires_at__gt=timezone.now(), user__is_active=True)
    user = session.user
    if not constant_time_compare(session.password_stamp, user.get_session_auth_hash()) or not Membership.objects.filter(
            user=user, organization_id=company, active=True).exists():
        raise PermissionDenied('Доступ отозван.')
    user._organization_id = company
    from .access import membership
    if not membership(user):
        raise PermissionDenied('Доступ отозван.')
    if target == 'ticket':
        from .notification_preferences import ticket_recipients
        event = get_object_or_404(TicketEvent.objects.select_related('ticket__elevator__building', 'ticket__second_elevator'), pk=event_id, organization_id=company)
        if not ticket_recipients(event.ticket, event.action).filter(user=user).exists():
            raise PermissionDenied('Нет доступа.')
        body = ticket_text(event)
    elif target == 'task':
        from .access import role, technician_id
        event = get_object_or_404(PersonalTaskEvent.objects.select_related('task'), pk=event_id, task__organization_id=company)
        if role(user) not in ('ADMIN', 'DIRECTOR', 'DISPATCHER') and not (
                role(user) == 'MECHANIC' and event.task.assigned_to_id == technician_id(user)):
            raise PermissionDenied('Нет доступа.')
        body = task_text(event)
    else:
        from .notification_inbox import _visible_inbox
        from .models import Organization
        row = get_object_or_404(_visible_inbox(user, Organization.objects.get(pk=company)), pk=event_id)
        from .ticket_delivery import is_ordinary_delivery_warning, ordinary_delivery_warning_current
        if is_ordinary_delivery_warning(row) and not ordinary_delivery_warning_current(row):
            raise PermissionDenied('Оповещение устарело.')
        if row.event_type == 'ticket' and row.kind == 'duty_handover_blocked' and row.is_entrapment:
            from .commissioning_push import inbox_push_allowed
            if not inbox_push_allowed(row, timezone.now()):
                raise PermissionDenied('Оповещение устарело.')
        body = inbox_text(row)
        row.__class__.objects.filter(pk=row.pk, delivered_at__isnull=True).update(delivered_at=timezone.now())
    return Response({'body': body}, headers={'Cache-Control': 'private, no-store'})

"""Deliver already scoped commissioning inbox events to active Android devices."""
import logging
import os
from datetime import timedelta

import requests
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare

from . import native_push
from .models import NativePushDevice, NotificationInbox
from .notification_inbox import _visible_inbox
from .notification_preferences import allows, personal_commissioning

logger = logging.getLogger('liftcontrol.push')
INBOX_PUSH_TARGET_KEYS = {'vacation':'vacation_id', 'duty':'duty_id', 'commissioning': 'project_id', 'commissioning_chat': 'message_id',
                          'inspection': 'elevator_id', 'ticket_delivery': 'ticket_id', 'chat': 'message_id', 'ticket': 'ticket_id'}


def is_delivery_alarm(item):
    return item.event_type == 'ticket_delivery' and item.kind == 'unconfirmed' and item.is_entrapment


def inbox_push_allowed(item, now):
    from .ticket_delivery import is_ordinary_delivery_warning, ordinary_delivery_warning_current
    if is_ordinary_delivery_warning(item):
        return (ordinary_delivery_warning_current(item) and
                allows(item.user_id, item.organization_id, 'updates', personal=True, now=now))
    if is_delivery_alarm(item):
        from .models import Membership, Ticket, TicketDeliveryReceipt, TicketEvent
        from .ticket_delivery import DISPATCH
        from .ticket_flow import PRIVILEGED
        return bool(Membership.objects.filter(
            organization_id=item.organization_id, user_id=item.user_id,
            active=True, user__is_active=True, role__in=PRIVILEGED,
        ).exists() and Ticket.objects.filter(
            organization_id=item.organization_id, pk=item.target_id, priority=Ticket.Priority.ENTRAPMENT,
        ).exclude(status__in=(Ticket.Status.DONE, Ticket.Status.CANCELED)).exists()
            and not TicketEvent.objects.filter(ticket_id=item.target_id, pk__gt=item.event_id,
                action__in=(*DISPATCH, 'entrapment_acknowledged')).exists()
            and not TicketDeliveryReceipt.objects.filter(event_id=item.event_id, received_at__isnull=False).exists()
            and allows(item.user_id, item.organization_id, 'entrapment', now=now, duty_alarm=True))
    if item.kind == 'duty_handover_blocked' and item.event_type == 'ticket':
        from .duty_handover import OPEN_STATES
        from .models import Membership, Ticket, TicketEvent
        from .ticket_flow import PRIVILEGED
        return bool(item.is_entrapment and Membership.objects.filter(
            organization_id=item.organization_id, user_id=item.user_id,
            active=True, user__is_active=True, role__in=PRIVILEGED,
        ).exists() and Ticket.objects.filter(
            organization_id=item.organization_id, pk=item.target_id,
            priority=Ticket.Priority.ENTRAPMENT, status__in=OPEN_STATES,
        ).exists() and not TicketEvent.objects.filter(
            ticket_id=item.target_id, action='reassigned', pk__gt=item.event_id,
        ).exists()
            and allows(item.user_id, item.organization_id, 'entrapment', now=now, duty_alarm=True))
    return allows(item.user_id, item.organization_id, 'updates', now=now,
                  personal=lambda: item.target_type in ('inspection', 'ticket_delivery', 'vacation', 'duty') or
                  item.event_type == 'commissioning_action' or personal_commissioning(item))


def inbox_push_payload(item):
    return {
        'target': 'ticket_comment' if item.event_type == 'ticket_comment' else item.target_type, 'organization_id': str(item.organization_id),
        INBOX_PUSH_TARGET_KEYS[item.target_type]: str(item.target_id),
        'event_id': str(item.pk), 'kind': item.kind,
    }


def _send(item):
    user = item.user
    user._organization_id = item.organization_id
    now = timezone.now()
    if (not user.is_active or item.created_at < now - timedelta(minutes=30)
            or not _visible_inbox(user, item.organization).filter(pk=item.pk, read_at__isnull=True).exists()
            or not inbox_push_allowed(item, now)):
        return True
    data = inbox_push_payload(item)
    if item.event_type == 'ticket' and item.kind == 'duty_handover_blocked' and item.is_entrapment:
        data['priority'] = 'ENTRAPMENT'
    devices = NativePushDevice.objects.select_related('session').filter(
        active=True, session__user=user, session__revoked_at__isnull=True, session__expires_at__gt=now,
    )
    complete = True
    for device in devices:
        if not constant_time_compare(device.session.password_stamp, user.get_session_auth_hash()):
            continue
        from .notification_content import content_token
        data['content_token'] = content_token(device.session, item.organization_id, 'inbox', item.pk)
        result = requests.post(
            f"https://fcm.googleapis.com/v1/projects/{native_push.client_config()['projectId']}/messages:send",
            headers={'Authorization': 'Bearer ' + native_push.access_token()},
            json={'message': {'token': device.token, 'data': data,
                              'android': {'priority': 'NORMAL' if item.target_type == 'inspection' else 'HIGH',
                                          'ttl': '300s'}}},
            timeout=8, allow_redirects=False,
        )
        if result.status_code == 404:
            NativePushDevice.objects.filter(pk=device.pk).update(active=False)
        elif result.status_code != 200:
            complete = False
    return complete


def process_commissioning_batch(limit=20):
    if not native_push.enabled() or not os.path.isfile(os.getenv('FCM_SERVICE_ACCOUNT_FILE', '')):
        return 0
    with transaction.atomic():
        now = timezone.now()
        rows = list(NotificationInbox.objects.select_for_update(skip_locked=True).filter(
            commissioning_push_after__lte=now,
        ).order_by('commissioning_push_after', 'pk')[:limit])
        for row in rows:
            row.commissioning_push_attempts += 1
            row.commissioning_push_after = now + timedelta(minutes=2)
        NotificationInbox.objects.bulk_update(rows, ['commissioning_push_attempts', 'commissioning_push_after'])
    for row in rows:
        try:
            complete = _send(row)
        except Exception as exc:
            logger.warning('commissioning_push_failed error=%s', type(exc).__name__)
            complete = False
        row.commissioning_push_after = (
            None if complete or row.commissioning_push_attempts >= 4 else
            timezone.now() + timedelta(seconds=20 * 2 ** row.commissioning_push_attempts)
        )
        row.save(update_fields=['commissioning_push_after'])
    return len(rows)

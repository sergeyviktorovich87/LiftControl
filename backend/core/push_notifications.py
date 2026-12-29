"""Web Push: strict endpoint allowlist, secret VAPID key, durable delivery outbox.

No HTTP request sends outbound push traffic. Background worker does so from an
isolated container with egress access. Do not log subscription endpoints or keys.
"""
from .webpush_transport import retry_delay,confirmation_delay
import json
import logging
import os
import re
from datetime import timedelta
from urllib.parse import urlsplit
from .dispatch_content import dispatch_content

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q,Case,When,Value,IntegerField
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied
from .access import org, role, memberships
from .models import PushSubscription, PushDelivery

logger = logging.getLogger('liftcontrol.push')


def push_config():
    private_file = os.getenv('WEBPUSH_VAPID_PRIVATE_KEY_FILE', '')
    public_key = os.getenv('WEBPUSH_VAPID_PUBLIC_KEY', '')
    subject = os.getenv('WEBPUSH_VAPID_SUBJECT', '')
    return {'enabled': bool(public_key and subject and (os.getenv('WEBPUSH_ENABLED','').lower() == 'true' or private_file and os.path.isfile(private_file))),
            'private_file': private_file, 'public_key': public_key, 'subject': subject}


def valid_endpoint(endpoint):
    if not isinstance(endpoint, str) or len(endpoint) > 2048:
        return False
    try:
        url = urlsplit(endpoint)
        host = (url.hostname or '').lower()
        allowed = (
            host in ('fcm.googleapis.com', 'updates.push.services.mozilla.com', 'web.push.apple.com')
            or host.endswith('.push.apple.com')
            or host.endswith('.notify.windows.com')
        )
        return (url.scheme == 'https' and allowed and url.port in (None, 443)
                and bool(url.path and url.path != '/') and not url.username
                and not url.password and not url.fragment)
    except ValueError:
        return False


def _key(value):
    return (isinstance(value, str) and 12 <= len(value) <= 255
            and re.fullmatch(r'[A-Za-z0-9_-]+={0,2}', value) is not None)


@transaction.atomic
def register_subscription(user, data):
    if not user.is_superuser and not memberships(user).exists():
        raise PermissionDenied('Для push требуется действующее членство в организации.')
    if not push_config()['enabled']:
        raise ValidationError('Push пока не настроен администратором.')
    expected = data.get('expected_user')
    if expected is not None and str(expected) != str(user.pk):
        raise PermissionDenied('Учётная запись изменилась. Повторите подключение.')
    endpoint = data.get('endpoint', '')
    # Only the new acting service worker advertises this capability. Missing/
    # old clients explicitly reset it rather than inheriting a stale opt-in.
    ticket_lifecycle = data.get('ticket_lifecycle') is True
    keys = data.get('keys', {})
    if not isinstance(keys, dict) or not valid_endpoint(endpoint) or not _key(keys.get('p256dh')) or not _key(keys.get('auth')):
        raise ValidationError('Неверные данные подписки браузера.')
    get_user_model().objects.select_for_update(no_key=True).get(pk=user.pk)
    existing = PushSubscription.objects.filter(endpoint=endpoint).first()
    if existing and existing.user_id != user.pk:
        raise PermissionDenied('Этот браузер уже привязан к другому пользователю. Отпишитесь и войдите заново.')
    if existing:
        existing.p256dh, existing.auth = keys['p256dh'], keys['auth']
        existing.ticket_lifecycle = ticket_lifecycle
        existing.save(update_fields=['p256dh', 'auth', 'ticket_lifecycle'])
        return existing
    previous = data.get('previous_endpoint', '')
    if previous != endpoint and valid_endpoint(previous):
        replaced = PushSubscription.objects.filter(user=user, endpoint=previous).first()
        if replaced:
            replaced.endpoint, replaced.p256dh, replaced.auth = endpoint, keys['p256dh'], keys['auth']
            replaced.ticket_lifecycle = ticket_lifecycle
            replaced.save(update_fields=['endpoint','p256dh','auth','ticket_lifecycle'])
            return replaced
    if PushSubscription.objects.filter(user=user).count() >= 5:
        raise ValidationError('На пользователя допускается не более 5 устройств.')
    sub,_=PushSubscription.objects.get_or_create(endpoint=endpoint,defaults={'user':user,'organization':org(user),'p256dh':keys['p256dh'],'auth':keys['auth'],'ticket_lifecycle':ticket_lifecycle})
    if sub.user_id!=user.pk:
        raise PermissionDenied('Этот браузер привязан к другой учётной записи.')
    return sub


def unregister_subscription(user, endpoint):
    return PushSubscription.objects.filter(user=user, endpoint=endpoint).delete()[0]


def deliver_one(item, config):
    from pywebpush import webpush, WebPushException
    from .models import PushSubscription
    from .ticket_tray import KINDS, deliver
    if item.kind in KINDS:
        return deliver(item, config)
    if item.kind=='canceled':return 'DISABLED'
    sub = item.subscription
    # An already queued legacy lifecycle announcement must not become a new
    # visible alert after this device upgrades to tray synchronization.
    if item.kind in ('accepted', 'completed') and PushSubscription.objects.filter(pk=sub.pk, ticket_lifecycle=True).exists():
        return 'SUPERSEDED'
    # A former employee must not receive previously queued notifications.
    ticket = item.ticket
    if ticket.status=='CANCELED':return 'SUPERSEDED'
    from .notification_preferences import allows, auto_accepted_creation, category, is_duty_alarm, is_reassigned_alarm, obsolete_alarm, pending_alarm_after_accept, personal_ticket, quiet_entrapment_acceptance, ticket_recipients
    event = ticket.events.filter(action=item.kind, created_at__lte=item.created_at).order_by('-pk').first()
    if event is not None and event.actor_id==sub.user_id:return 'DISABLED'
    if event is not None and obsolete_alarm(event):
        return 'SUPERSEDED'
    if event is not None and quiet_entrapment_acceptance(event):
        return 'DISABLED'
    if not ticket_recipients(ticket, item.kind).filter(user_id=sub.user_id).exists():
        return 'DISABLED'
    if not allows(sub.user_id, item.organization_id, category(ticket.priority, item.kind),
                  personal=lambda: personal_ticket(ticket, sub.user_id), duty_alarm=is_duty_alarm(ticket, item.kind, sub.user_id),
                  reassigned_alarm=is_reassigned_alarm(ticket, item.kind, sub.user_id, event.pk if event else None)):
        return 'DISABLED'
    expected = {'created':'NEW','escalated':ticket.status,'accepted':'IN_PROGRESS','completed':'DONE',
                'canceled':'CANCELED','stopped':'STOPPED','resumed':'IN_PROGRESS',
                'long_repair':'LONG_REPAIR'}
    if event is not None and auto_accepted_creation(event):
        expected['created'] = 'IN_PROGRESS'
    pending_alarm = event is not None and pending_alarm_after_accept(event)
    later_actions = [action for action in expected if action != 'accepted' or not pending_alarm]
    # An offline/retrying worker must not announce a historical NEW state.
    if (item.kind == 'escalated' and (ticket.priority != 'ENTRAPMENT' or ticket.status not in ('NEW','IN_PROGRESS','STOPPED','LONG_REPAIR'))
            or not pending_alarm and expected.get(item.kind, ticket.status) != ticket.status
            or ticket.events.filter(created_at__gt=item.created_at,
                action__in=later_actions+['reassigned']).exists()
            or item.created_at < timezone.now() - timedelta(minutes=30)):
        return 'SUPERSEDED'
    if event is None:
        return 'SUPERSEDED'
    payload = {
        **dispatch_content(event),
        'url': f'/?organization={item.organization_id}&ticket={ticket.pk}#tickets',
        'organization_id':item.organization_id, 'ticket_id':ticket.pk,
        'organization_name':ticket.organization.name,'recipient_id':sub.user_id,
        'event_id': event.pk if event else item.pk, 'status': ticket.status,
        'kind': 'created' if item.kind == 'escalated' else item.kind, 'priority': ticket.priority,
        'tag': f'org-{item.organization_id}-ticket-{ticket.pk}',
    }
    from .webpush_health import receipt_token
    payload['receipt_token'] = receipt_token('ticket',item)
    from .webpush_transport import send
    return send(sub,payload,config,ttl=max(60,1800-(timezone.now()-item.created_at).total_seconds()),urgent=ticket.priority in ('ENTRAPMENT','EMERGENCY','HIGH'))


def process_batch(limit=20, *, parallel=False):
    config = push_config()
    if not config['enabled'] or not config['private_file'] or not os.path.isfile(config['private_file']):
        return 0
    now = timezone.now()
    with transaction.atomic():
        rows = list(PushDelivery.objects.select_for_update(skip_locked=True,of=('self',))
                    .filter(Q(state='PENDING') | Q(state='PROCESSING') | Q(state='SENT',attempts__lt=3), next_attempt_at__lte=now)
                    .annotate(urgency=Case(When(ticket__priority='ENTRAPMENT',then=Value(0)),When(ticket__priority__in=['EMERGENCY','HIGH'],then=Value(1)),default=Value(2),output_field=IntegerField())).order_by('urgency','pk')[:limit])
        for row in rows:
            row.state = 'PROCESSING'
            row.attempts += 1
            row.next_attempt_at = now + timedelta(minutes=4)
        PushDelivery.objects.bulk_update(rows, ['state', 'attempts', 'next_attempt_at'])
    def deliver_claimed(row):
        try:
            result = deliver_one(row, config)
        except PushSubscription.DoesNotExist:
            result = 'EXPIRED'
        except Exception as exc:
            logger.warning('webpush_item_failed delivery=%s error=%s',row.pk,type(exc).__name__)
            result = 'RETRY'
        if result == 'EXPIRED':
            # The subscription (and its cascading deliveries) is already gone.
            return
        if result == 'RETRY' and row.attempts < 8:
            row.state = 'PENDING'
            row.next_attempt_at = timezone.now() + retry_delay(row.attempts)
        else:
            row.state = result if result != 'RETRY' else 'FAILED'
            row.sent_at = timezone.now() if result == 'SENT' else None
            if result == 'SENT':row.next_attempt_at=timezone.now()+confirmation_delay(row.attempts)
        PushDelivery.objects.filter(pk=row.pk,attempts=row.attempts,state='PROCESSING').update(state=row.state,sent_at=row.sent_at,next_attempt_at=row.next_attempt_at)
    from .push_dispatch import dispatch
    dispatch(rows, deliver_claimed, parallel=parallel)
    return len(rows)


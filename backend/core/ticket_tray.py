"""Best-effort PWA tray synchronization, separate from audible dispatch receipts."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from .models import PushDelivery, PushSubscription, Ticket

ACTIONS = {'accepted': 'tray_accepted', 'completed': 'tray_completed', 'canceled': 'tray_canceled',
           'entrapment_acknowledged': 'tray_acknowledged'}
KINDS = {kind: action for action, kind in ACTIONS.items()}
STATE_EVENTS = ('created', 'accepted', 'completed', 'canceled', 'reassigned', 'escalated',
                'stopped', 'resumed', 'long_repair', 'type_changed', 'entrapment_acknowledged',
                'repair_requested')


def current_action(event):
    """An obsolete lifecycle event must never replace a newer alarm or state."""
    from .notification_preferences import quiet_entrapment_acceptance
    ticket = event.ticket
    if event.organization_id != ticket.organization_id or event.action not in ACTIONS:
        return None
    expected = {'accepted': Ticket.Status.IN_PROGRESS, 'completed': Ticket.Status.DONE,
                'canceled': Ticket.Status.CANCELED, 'entrapment_acknowledged': Ticket.Status.IN_PROGRESS}
    if event.action == 'entrapment_acknowledged' and ticket.priority != Ticket.Priority.ENTRAPMENT:
        return None
    if ticket.status != expected[event.action] or quiet_entrapment_acceptance(event):
        return None
    if ticket.events.filter(organization_id=ticket.organization_id, pk__gt=event.pk,
                            action__in=STATE_EVENTS).exists():
        return None
    return 'update' if event.action in ('accepted', 'entrapment_acknowledged') else 'close'


def current_event(event):
    """Hydrate a late control message as the latest authoritative tray state.

    If the ticket entered an alarm or another non-lifecycle state, there is
    no authorized control operation; the client must preserve the newer item.
    """
    if event.action not in ACTIONS or event.organization_id != event.ticket.organization_id:
        return None, None
    latest = event.ticket.events.filter(organization_id=event.organization_id,
                                        action__in=STATE_EVENTS, pk__gte=event.pk).order_by('-pk').first()
    return (latest, current_action(latest)) if latest else (None, None)


@transaction.atomic
def enqueue(event):
    """Only a capable, current member whose device may have an older notice."""
    from .notification_preferences import ticket_recipients
    if not current_action(event):
        return
    ticket = event.ticket
    users = ticket_recipients(ticket, event.action).values('user_id')
    # Serialize the decision with the worker's bounded claim transaction. If
    # it claimed first, PROCESSING is visible and a control row is required.
    # If we lock a never-attempted PENDING dispatch first, the worker skips it
    # until the ticket change commits and then rejects the stale dispatch.
    # No locks are held across provider calls. Distinct IDs deduplicate history.
    previous = PushDelivery.objects.select_for_update(of=('self',)).filter(
        ticket=ticket, organization_id=ticket.organization_id,
        subscription__ticket_lifecycle=True, subscription__user_id__in=users,
    ).exclude(kind__in=KINDS).order_by('pk').values_list('subscription_id', 'state', 'attempts')
    possible = {sub_id for sub_id, state, attempts in previous
                if attempts > 0 or state in ('PROCESSING', 'SENT', 'DISPLAYED')}
    subscriptions = PushSubscription.objects.filter(ticket_lifecycle=True, user_id__in=users, pk__in=possible)
    PushDelivery.objects.bulk_create([
        PushDelivery(organization_id=ticket.organization_id, ticket=ticket,
                     subscription_id=sub_id, kind=ACTIONS[event.action])
        for sub_id in subscriptions.values_list('pk', flat=True)
    ])


def deliver(item, config):
    from .notification_preferences import ticket_recipients
    from .webpush_health import receipt_token
    from .webpush_transport import send
    # Fresh reads: queue claims, auth membership and device capability can change.
    subscription = PushSubscription.objects.filter(pk=item.subscription_id, ticket_lifecycle=True).first()
    ticket = Ticket.objects.filter(pk=item.ticket_id, organization_id=item.organization_id).first()
    if subscription is None or ticket is None or not ticket_recipients(ticket, KINDS[item.kind]).filter(user_id=subscription.user_id).exists():
        return 'DISABLED'
    event = ticket.events.filter(organization_id=item.organization_id, action=KINDS[item.kind],
                                 created_at__lte=item.created_at).order_by('-pk').first()
    # Existing display policy is 30 minutes. Lifecycle maintenance cannot be a
    # delayed alert days later and must not retry indefinitely.
    if not event or item.created_at < timezone.now() - timedelta(minutes=30):
        return 'SUPERSEDED'
    action = current_action(event)
    if not action:
        return 'SUPERSEDED'
    # No business text or assignee in control payload. Hydrate only after the
    # recipient's current authenticated membership is checked in web_ticket.
    # Legacy workers ignore this target because there is no legacy ticket_id.
    ticket = event.ticket
    item.subscription = subscription
    payload = {'target': 'ticket-tray', 'lifecycle': action, 'organization_id': item.organization_id,
               'tray_ticket_id': ticket.pk, 'recipient_id': subscription.user_id,
               'event_id': event.pk, 'status': ticket.status,
               'tag': f'org-{item.organization_id}-ticket-{ticket.pk}',
               'receipt_token': receipt_token('tray', item)}
    return send(subscription, payload, config,
                ttl=max(60, 1800-(timezone.now()-item.created_at).total_seconds()))

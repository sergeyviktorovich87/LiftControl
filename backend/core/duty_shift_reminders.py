"""One morning reminder for the current unacknowledged duty shift."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from .models import AuditEvent, DutyShift, Membership, NotificationInbox, Organization
from .notification_preferences import allows
from .open_ticket_reminders import day_event_id
from .push_actions import check_push_context

TARGET = 'duty_shift_reminder'
WINDOW = timedelta(minutes=15)

def morning(company, now):
    local = now.astimezone(ZoneInfo(company.timezone))
    start = datetime.combine(local.date(), time(9), tzinfo=local.tzinfo)
    return local.date(), start, start + WINDOW

def active_shift(company, now):
    _, start, _ = morning(company, now)
    rows = list(DutyShift.objects.filter(organization=company, start__lte=start, end__gt=now)
                .filter(technician__active=True, technician__organization=company)
                .order_by('pk')[:2])
    if len(rows) == 1 and not DutyShift.objects.filter(
            organization=company, start__lte=now, end__gt=now).exclude(pk=rows[0].pk).exists():
        return rows[0]

def mechanics(company, shift):
    return Membership.objects.filter(organization=company, technician_id=shift.technician_id,
        technician__active=True, technician__organization=company, role='MECHANIC',
        active=True, user__is_active=True)

def routing_only_since(item, shift):
    # A shift's routing-only revision does not change who is on duty.
    # Prove every intervening revision using the event recorded under the
    # organization's lock. Missing, old, malformed or discontinuous evidence
    # fails closed, including an actual handover or new schedule revision.
    if shift.updated_at <= item.created_at:
        return True
    stamp = shift.updated_at
    mode = shift.assignment_mode
    identity = [shift.technician_id, shift.start.isoformat(), shift.end.isoformat()]
    events = AuditEvent.objects.filter(
        organization_id=item.organization_id, action='duty.assignment',
        object_id=str(shift.pk), created_at__gte=item.created_at,
    ).order_by('-created_at', '-pk')[:64]
    for event in events:
        details = event.details
        if not isinstance(details, dict) or details.get('shift_identity') != identity:
            return False
        if (details.get('before') not in DutyShift.AssignmentMode.values or
                details.get('after') not in DutyShift.AssignmentMode.values or
                details.get('before') == details.get('after') or details.get('after') != mode):
            return False
        try:
            before = datetime.fromisoformat(details['before_updated_at'])
            after = datetime.fromisoformat(details['after_updated_at'])
        except (KeyError, TypeError, ValueError):
            return False
        if before.utcoffset() is None or after.utcoffset() is None or after != stamp or not before < after:
            return False
        if before <= item.created_at:
            return True
        stamp = before
        mode = details['before']
    return False

def current(item, now, *, pending=True):
    day, start, _ = morning(item.organization, now)
    if now < start or item.event_id != day_event_id(item.organization_id, day):
        return None
    shift = active_shift(item.organization, now)
    if not shift or shift.pk != item.target_id or not routing_only_since(item, shift):
        return None
    if pending and shift.acknowledged_at:
        return None
    if not mechanics(item.organization, shift).filter(user_id=item.user_id).exists():
        return None
    return shift

def expires_at(item, now):
    _, start, deadline = morning(item.organization, now)
    return deadline if start <= now < deadline and current(item, now) else None

def allowed(item, now):
    return bool(expires_at(item, now) and allows(item.user_id, item.organization_id, 'updates', now=now))

def push_context(item, now):
    shift = current(item, now)
    if not shift or not allowed(item, now):
        return None
    return {'recipient': item.user_id, 'updated_at': shift.updated_at.isoformat(),
            'inbox_id': item.pk, 'shift_id': shift.pk}

def check_acknowledgement(user, shift, context, now):
    if not isinstance(context, dict) or type(context.get('inbox_id')) is not int or context.get('shift_id') != shift.pk:
        raise ValidationError('Откройте актуальный график.')
    check_push_context(user, shift, context)
    item = NotificationInbox.objects.filter(pk=context['inbox_id'], user=user,
        organization=shift.organization, event_type=TARGET, target_type=TARGET, target_id=shift.pk).first()
    if not item or not current(item, now, pending=False):
        raise PermissionDenied('Уведомление устарело. Откройте актуальный график.')

def process_reminders(now=None):
    from .duty_flow import lock_duty_boundary
    from .planning_push import enqueue
    now = now or timezone.now()
    count = 0
    for company in Organization.objects.all().iterator():
        day, start, deadline = morning(company, now)
        if not start <= now < deadline:
            continue
        event_id = day_event_id(company.pk, day)
        with transaction.atomic():
            lock_duty_boundary(company.pk)
            shift = active_shift(company, now)
            if not shift or shift.acknowledged_at:
                continue
            for user_id in mechanics(company, shift).values_list('user_id', flat=True):
                if not allows(user_id, company.pk, 'updates', now=now):
                    continue
                _, created = NotificationInbox.objects.get_or_create(
                    organization=company, user_id=user_id, event_type=TARGET, event_id=event_id,
                    defaults={'kind':'reminder', 'target_type':TARGET, 'target_id':shift.pk,
                              'title':'Подтвердите выход на связь', 'body':'Подтвердите, что вы на связи в своей дежурной смене.'})
                if created:
                    enqueue(company, [user_id], TARGET, event_id)
                    count += 1
    return count

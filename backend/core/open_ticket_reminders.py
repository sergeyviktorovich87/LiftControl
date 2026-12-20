"""One non-critical PWA reminder at the organization's working-day start."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .duty_routing import is_day_off, policy_for
from .home_feed import workday_period
from .models import Membership, NotificationInbox, Organization, Ticket
from .notification_preferences import allows

TARGET = 'open_ticket_reminder'
WINDOW = timedelta(minutes=15)


def reminder_window(company, policy, now):
    zone = ZoneInfo(company.timezone)
    day, start, _ = workday_period(now, zone, time.fromisoformat(policy['start']))
    if (day == now.astimezone(zone).date() and not is_day_off(policy, day)
            and now < start + WINDOW and now.astimezone(zone).strftime('%H:%M') < policy['end']):
        end=datetime.combine(day,time.fromisoformat(policy['end']),tzinfo=zone).astimezone(start.tzinfo)
        return day,min(start+WINDOW,end)
    return None


def reminder_day(company, policy, now):
    window=reminder_window(company,policy,now)
    return window[0] if window else None


def expires_at(item, now):
    window=reminder_window(item.organization,policy_for(item.organization),now)
    return window[1] if window and item.event_id==day_event_id(item.organization_id,window[0]) else None


def day_event_id(organization_id, day):
    # The inbox unique key excludes organization; dates fit in 22 bits.
    return (organization_id << 22) | day.toordinal()


def mechanics(organization_id):
    return Membership.objects.filter(
        organization_id=organization_id, role='MECHANIC', active=True,
        user__is_active=True, technician__active=True,
        technician__organization_id=organization_id,
    )


def open_for(organization_id, technician_ids):
    return Ticket.objects.filter(organization_id=organization_id).exclude(
        status__in=(Ticket.Status.DONE, Ticket.Status.CANCELED),
    ).filter(
        Q(assigned_to_id__in=technician_ids)
        | (Q(assigned_to__isnull=True, second_elevator__isnull=True,
             elevator__assigned_technician_id__in=technician_ids)
           & ~Q(priority=Ticket.Priority.ENTRAPMENT)),
    )


def allowed(item, now):
    day = reminder_day(item.organization, policy_for(item.organization), now)
    if not day or item.event_id != day_event_id(item.organization_id, day):
        return False
    own = mechanics(item.organization_id).filter(user_id=item.user_id).values('technician_id')
    return (allows(item.user_id, item.organization_id, 'updates', now=now)
            and open_for(item.organization_id, own).exists())


def process_reminders(now=None):
    from .planning_push import enqueue

    now = now or timezone.now()
    count = 0
    for company in Organization.objects.all().iterator():
        day = reminder_day(company, policy_for(company), now)
        if not day:
            continue
        event_id = day_event_id(company.pk, day)
        users_with_reminder = NotificationInbox.objects.filter(
            organization=company, event_type=TARGET, event_id=event_id,
        ).values('user_id')
        eligible = mechanics(company.pk).exclude(user_id__in=users_with_reminder)
        refs = set()
        for assigned, elevator_assigned in open_for(company.pk, eligible.values('technician_id')).values_list(
            'assigned_to_id', 'elevator__assigned_technician_id',
        ).iterator():
            refs.add(assigned or elevator_assigned)
        for user_id in eligible.filter(technician_id__in=refs).values_list('user_id', flat=True):
            if not allows(user_id, company.pk, 'updates', now=now):
                continue
            with transaction.atomic():
                # Only the worker that creates the per-day inbox row enqueues delivery.
                _, created = NotificationInbox.objects.get_or_create(
                    organization=company, user_id=user_id, event_type=TARGET, event_id=event_id,
                    defaults={'kind': 'reminder', 'target_type': TARGET, 'target_id': company.pk,
                              'title': 'Есть открытые заявки',
                              'body': 'Проверьте назначенные вам заявки в начале рабочего дня.'},
                )
                if created:
                    enqueue(company, [user_id], TARGET, event_id)
                    count += 1
    return count

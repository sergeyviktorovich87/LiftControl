"""Administrative morning acceptance, never evidence of a mechanic's contact."""
from datetime import timezone as utc
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from .models import AuditEvent, DutyShift, Organization
from .duty_shift_reminders import active_shift, mechanics, morning
from .roster import get_config, on_leave

ACTION = 'duty.auto_accepted'


def identity(shift):
    return [shift.technician_id, shift.start.astimezone(utc.utc).isoformat()]


def event_for(shift):
    return AuditEvent.objects.filter(organization_id=shift.organization_id,
        action=ACTION, object_id=str(shift.pk), actor__isnull=True,
        created_at__gte=shift.start).order_by('-pk').first()


def auto_accepted_at(shift):
    # Started shifts cannot be edited in place. A later handover may shorten
    # end, but must not erase the old shift's actual historical acceptance.
    if shift.start > timezone.now():
        return None
    event = event_for(shift)
    if not event or not isinstance(event.details, dict) or event.details.get('identity') != identity(shift):
        return None
    try:
        stamp = parse_datetime(event.details['effective_at'])
    except (ValueError, KeyError, TypeError):
        return None
    return stamp if stamp and timezone.is_aware(stamp) and stamp >= shift.start else None


def accept_locked(company, now, expected_shift_id=None):
    """Called only with the organization's duty boundary locked."""
    day, begin, deadline = morning(company, now)
    if not begin <= now < deadline:
        return False
    candidate = active_shift(company, now)
    if not candidate or (expected_shift_id is not None and candidate.pk != expected_shift_id):
        return False
    shift = DutyShift.objects.select_for_update().get(pk=candidate.pk, organization=company)
    # Do not backfill a shift from a previous calendar day or a known absence.
    if (shift.acknowledged_at or shift.start.astimezone(begin.tzinfo).date() != day
            or event_for(shift) or not mechanics(company, shift).exists()
            or on_leave(get_config(company), shift.technician_id, now, shift.end, company)):
        return False
    AuditEvent.objects.create(organization=company, action=ACTION, object_id=str(shift.pk),
        details={'identity': identity(shift), 'scheduled_at': begin.isoformat(),
                 'effective_at': now.isoformat(), 'shift_end': shift.end.isoformat()})
    return True


def process_auto_acceptance(now=None):
    scan_at = now or timezone.now()
    count = 0
    for company in Organization.objects.all().iterator():
        _, begin, deadline = morning(company, scan_at)
        if not begin <= scan_at < deadline:
            continue
        with transaction.atomic():
            # Same row and lock class as manual acknowledge and duty routing.
            company = Organization.objects.select_for_update(no_key=True).get(pk=company.pk)
            count += int(accept_locked(company, now or timezone.now()))
    return count

"""A person's choices are scoped to one employer and checked again before delivery."""
from zoneinfo import ZoneInfo

from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from .access import MemberAccess, org
from .models import (
    CommissioningAssignment, CommissioningProgress, CommissioningProject,
    DutyShift, Membership, NotificationPreference,
)

CATEGORIES = ('ordinary', 'urgent', 'entrapment', 'updates', 'tasks')
FIELDS = (*CATEGORIES, 'only_mine', 'quiet_enabled', 'quiet_start', 'quiet_end', 'muted_weekdays')
NEW_TICKET_EVENTS = ('created', 'reassigned', 'escalated')

# Immutable, server-generated marker on the creation event. Unlike a manual
# acceptance event, it proves no delivery/reading or physical action.
AUTO_DUTY_ACCEPT_REASON = 'Заявка автоматически принята дежурным.'


def auto_accepted_creation(event):
    ticket = event.ticket
    return (event.action == 'created' and event.after == 'IN_PROGRESS'
            and event.reason == AUTO_DUTY_ACCEPT_REASON
            and ticket.priority != 'ENTRAPMENT' and ticket.status == 'IN_PROGRESS'
            and ticket.accepted_at is not None and ticket.assigned_to_id is not None)



def ticket_recipients(ticket, kind):
    members = Membership.objects.filter(
        organization=ticket.organization, active=True, user__is_active=True,
    ).exclude(role='ADJUSTER').exclude(
        role='MECHANIC', technician__isnull=True,
    ).exclude(role='MECHANIC', technician__active=False)
    # Every active mechanic can follow the organization's ticket queue. Personal
    # category/only-mine/quiet-hour choices are checked again by each transport.
    # Reject corrupt cross-tenant technician links as well as inactive accounts.
    return members.filter(
        Q(role__in=('ADMIN', 'DIRECTOR', 'DISPATCHER'))
        | Q(role='MECHANIC', technician__organization_id=ticket.organization_id)
    ).distinct()


def category(priority, kind='created'):
    if kind not in NEW_TICKET_EVENTS:
        return 'updates'
    return 'entrapment' if priority == 'ENTRAPMENT' else 'urgent' if priority in ('HIGH','EMERGENCY') else 'ordinary'


def personal_ticket(ticket, user_id, now=None):
    if ticket.created_by_id == user_id:
        return True
    team = Membership.objects.filter(
        user_id=user_id, organization_id=ticket.organization_id, active=True,
        technician__active=True, technician__organization_id=ticket.organization_id,
    )
    responsible = ticket.responsible_id
    if ticket.priority == 'ENTRAPMENT' and ticket.elevator_id and team.filter(technician_id=ticket.elevator.assigned_technician_id).exists():
        return True
    if responsible and team.filter(technician_id=responsible).exists():
        return True
    if responsible and ticket.priority not in ('HIGH', 'EMERGENCY', 'ENTRAPMENT'):
        return False
    current = now or timezone.now()
    return DutyShift.objects.filter(
        organization_id=ticket.organization_id, start__lte=current, end__gt=current,
        technician_id__in=team.filter(role='MECHANIC').values('technician_id'),
    ).exists()


def personal_commissioning(item):
    if item.target_type == 'commissioning_chat':
        return False
    if CommissioningProject.objects.filter(
        pk=item.target_id, organization_id=item.organization_id, created_by_id=item.user_id,
    ).exists():
        return True
    assignments = CommissioningAssignment.objects.filter(
        lift__project_id=item.target_id, lift__project__organization_id=item.organization_id,
        user_id=item.user_id, active=True,
    )
    if item.kind == 'progress':
        assignments = assignments.filter(lift_id__in=CommissioningProgress.objects.filter(
            pk=item.event_id, lift__project_id=item.target_id,
        ).values('lift_id'))
    return assignments.exists()


def preferences_allow(row, group, *, personal=True, now=None, duty_alarm=False, reassigned_alarm=False):
    if row is None:
        return True
    if group and not getattr(row, group):
        return False
    if duty_alarm:
        return True
    if not reassigned_alarm and (row.quiet_enabled or row.muted_weekdays):
        local = (now or timezone.now()).astimezone(ZoneInfo(row.organization.timezone))
        if local.weekday() in row.muted_weekdays:
            return False
        if row.quiet_enabled:
            start, end = row.quiet_start, row.quiet_end
            clock = local.time()
            quiet = start <= clock < end if start < end else clock >= start or clock < end
            if quiet:
                return False
    return not row.only_mine or reassigned_alarm or (personal() if callable(personal) else personal)


def allows(user_id, organization_id, group, *, personal=True, now=None, duty_alarm=False, reassigned_alarm=False):
    row = NotificationPreference.objects.select_related('organization').filter(
        user_id=user_id, organization_id=organization_id,
    ).first()
    return preferences_allow(row, group, personal=personal, now=now, duty_alarm=duty_alarm, reassigned_alarm=reassigned_alarm)


def is_reassigned_alarm(ticket, kind, user_id, event_id):
    """Match a pending alarm owed by the direct assignee, including duty gaps."""
    if (kind not in NEW_TICKET_EVENTS or ticket.priority != 'ENTRAPMENT' or not event_id
            or not ticket.responsible_id or not ticket.assigned_to_id
            or ticket.status in ('DONE', 'CANCELED')):
        return False
    if not Membership.objects.filter(organization_id=ticket.organization_id, user_id=user_id,
            active=True, user__is_active=True, role='MECHANIC', technician__active=True,
            technician_id=ticket.assigned_to_id, technician__organization_id=ticket.organization_id).exists():
        return False
    from .ticket_delivery import DISPATCH
    latest = ticket.events.filter(action__in=(*DISPATCH, 'entrapment_acknowledged')).order_by('-pk')
    if latest.values_list('pk', 'action').first() != (event_id, kind):
        return False
    if kind == 'reassigned':
        return True
    # The assigned mechanic is the fallback confirmer only while there is no
    # eligible current duty mechanic (same rule as can_acknowledge_entrapment).
    from .ticket_delivery import active_confirmation_duty
    return not active_confirmation_duty(ticket, ticket_recipients(ticket, kind).filter(role='MECHANIC')).exists()


def is_duty_alarm(ticket, kind, user_id, now=None):
    if category(ticket.priority, kind) != 'entrapment':
        return False
    now = now or timezone.now()
    mechanics = Membership.objects.filter(organization_id=ticket.organization_id, user_id=user_id,
        active=True, user__is_active=True, role='MECHANIC', technician__active=True).values('technician_id')
    return DutyShift.objects.filter(organization_id=ticket.organization_id, technician_id__in=mechanics,
        start__lte=now, end__gt=now).exists()


def pending_alarm_after_accept(event):
    """Accepting the work is not the separate entrapment acknowledgement."""
    ticket = event.ticket
    if (event.action not in ('created', 'reassigned', 'escalated') or ticket.priority != 'ENTRAPMENT'
            or ticket.status != 'IN_PROGRESS'):
        return False
    later = ticket.events.filter(pk__gt=event.pk)
    return (later.filter(action='accepted').exists()
            and not later.filter(action='entrapment_acknowledged').exists())


def quiet_entrapment_acceptance(event):
    """Do not let a routine status update replace an unacknowledged alarm."""
    ticket = event.ticket
    if event.action != 'accepted' or ticket.priority != 'ENTRAPMENT' or ticket.status != 'IN_PROGRESS':
        return False
    from .ticket_flow import entrapment_acknowledged
    return not entrapment_acknowledged(ticket)


def obsolete_alarm(event):
    if event.action not in NEW_TICKET_EVENTS:
        return False
    later = event.ticket.events.filter(pk__gt=event.pk)
    # A resolved or acknowledged incident must not be brought back by a delayed dispatch.
    return (later.filter(action='type_changed', before='ENTRAPMENT').exists()
            or event.ticket.priority == 'ENTRAPMENT'
            and later.filter(action='entrapment_acknowledged').exists())


class PreferenceSerializer(serializers.ModelSerializer):
    quiet_start = serializers.TimeField(format='%H:%M', input_formats=['%H:%M'], required=False)
    quiet_end = serializers.TimeField(format='%H:%M', input_formats=['%H:%M'], required=False)
    muted_weekdays = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=6),
        max_length=7, required=False,
    )

    class Meta:
        model = NotificationPreference
        fields = FIELDS

    def validate_muted_weekdays(self, values):
        if len(values) != len(set(values)):
            raise serializers.ValidationError('Выберите каждый день только один раз.')
        return sorted(values)

    def validate(self, attrs):
        current = self.instance
        if attrs.get('quiet_enabled', current.quiet_enabled):
            start = attrs.get('quiet_start', current.quiet_start)
            end = attrs.get('quiet_end', current.quiet_end)
            if start == end:
                raise serializers.ValidationError({'quiet_end': 'Время окончания должно отличаться от времени начала.'})
        return attrs


@api_view(['GET', 'PATCH'])
@permission_classes([MemberAccess])
def preferences(request):
    organization = org(request.user)
    lookup = {'user': request.user, 'organization': organization}
    if request.method == 'GET':
        row = NotificationPreference.objects.filter(**lookup).first() or NotificationPreference(**lookup)
        return Response(PreferenceSerializer(row).data, headers={'Cache-Control': 'private, no-store'})

    with transaction.atomic():
        row, _ = NotificationPreference.objects.select_for_update().get_or_create(**lookup)
        serializer = PreferenceSerializer(row, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
    return Response(serializer.data, headers={'Cache-Control': 'private, no-store'})

"""Foreground activity, with one timestamp per active organization membership."""
from datetime import timedelta

from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .access import MemberAccess, membership, org
from .avatars import avatar_members
from .models import MemberPresence, Membership
from .private_chat import COMMISSIONING, OPERATIONS, eligible_people

WRITE_AFTER=timedelta(seconds=25)
ONLINE_FOR=timedelta(seconds=90)
RECENT=timedelta(days=7)


@api_view(['POST'])
@permission_classes([MemberAccess])
def heartbeat(request):
    if not isinstance(request.data,dict) or set(request.data)!={'scope'}:
        raise ValidationError('Передайте только область активности.')
    scope=request.data['scope']
    if scope not in ('self','operations','commissioning','staff'):
        raise ValidationError('Неизвестная область активности.')
    company=org(request.user)
    member=membership(request.user)
    if not member or member.organization_id!=company.pk:
        raise PermissionDenied('Нет действующей учётной записи в этой организации.')
    if scope=='staff':
        if member.role not in (Membership.Role.ADMIN,Membership.Role.DISPATCHER):
            raise PermissionDenied('Статус сотрудников доступен администратору и диспетчеру.')
        people=avatar_members(company.pk)
    elif scope in ('operations','commissioning'):
        people=eligible_people(company.pk,COMMISSIONING if scope=='commissioning' else OPERATIONS)
        if not people.filter(pk=member.pk).exists():
            raise PermissionDenied('Нет доступа к чатам этой области.')
    else:
        people=None
    now=timezone.now()
    # Competing tabs/devices never mark someone offline or move their timestamp
    # backwards. Only the server clock is accepted and SQL checks the cadence.
    state,created=MemberPresence.objects.get_or_create(member=member,defaults={'last_seen':now})
    if not created and state.last_seen<=now-WRITE_AFTER:
        MemberPresence.objects.filter(member=member,last_seen__lte=now-WRITE_AFTER).update(last_seen=now)
    rows=[]
    if people is not None:
        key='member_id' if scope=='staff' else 'member__user_id'
        states=MemberPresence.objects.filter(member_id__in=people.values('pk'),
            last_seen__gte=now-RECENT).exclude(member=member).order_by('-last_seen','member_id')
        rows=[{'id':ident,'last_seen':seen.isoformat()} for ident,seen in states.values_list(key,'last_seen')[:500]]
    return Response({'server_time':now.isoformat(),'online_for':int(ONLINE_FOR.total_seconds()),'rows':rows},
                    headers={'Cache-Control':'private, no-store'})

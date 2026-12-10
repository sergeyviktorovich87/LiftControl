"""Work calendar and fallback for assigning newly registered tickets."""
import logging
from datetime import date
from zoneinfo import ZoneInfo

from django.db import transaction
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from .access import ManagerWrite, audit, manager, org
from .models import DutyRoster, Membership, Organization

log = logging.getLogger('liftcontrol.duty')
DEFAULT = {'enabled':False, 'start':'09:00', 'end':'18:00', 'weekends':[5,6],
           'days_off':[], 'working_dates':[]}


class PolicyForm(serializers.Serializer):
    enabled = serializers.BooleanField()
    start = serializers.RegexField(r'^(?:[01]\d|2[0-3]):[0-5]\d$')
    end = serializers.RegexField(r'^(?:[01]\d|2[0-3]):[0-5]\d$')
    weekends = serializers.ListField(child=serializers.IntegerField(min_value=0,max_value=6),max_length=7)
    days_off = serializers.ListField(child=serializers.DateField(),max_length=730)
    working_dates = serializers.ListField(child=serializers.DateField(),max_length=730)

    def validate(self, attrs):
        if attrs['start'] >= attrs['end']:
            raise serializers.ValidationError('Конец рабочего дня должен быть позже начала.')
        if set(attrs['days_off']) & set(attrs['working_dates']):
            raise serializers.ValidationError('Дата указана и как рабочая, и как выходная.')
        attrs['weekends'] = sorted(set(attrs['weekends']))
        for key in ('days_off','working_dates'):
            attrs[key] = sorted({day.isoformat() for day in attrs[key]})
        return attrs


def policy_for(company):
    config = DutyRoster.objects.filter(organization=company).values_list('config',flat=True).first() or {}
    return config.get('routing',DEFAULT)


def is_day_off(policy, day: date):
    value = day.isoformat()
    if value in policy['working_dates']:
        return False
    return value in policy['days_off'] or day.weekday() in policy['weekends']


def decision(company, shift, now):
    if shift and shift.assignment_mode == 'DUTY':
        return 'shift'
    policy = policy_for(company)
    if policy['enabled']:
        local = now.astimezone(ZoneInfo(company.timezone))
        if is_day_off(policy,local.date()):
            return 'day_off'
        if not policy['start'] <= local.strftime('%H:%M') < policy['end']:
            return 'after_hours'
    return 'lift'


def available(company, shift):
    return bool(shift and Membership.objects.filter(organization=company,technician_id=shift.technician_id,
                technician__organization=company,technician__active=True,active=True,role='MECHANIC',user__is_active=True).exists())


@api_view(['GET','PUT'])
@permission_classes([ManagerWrite])
def settings(request):
    if not manager(request.user):
        raise PermissionDenied()
    company = org(request.user)
    if request.method == 'GET':
        return Response(policy_for(company),headers={'Cache-Control':'private, no-store'})
    if not isinstance(request.data,dict):
        raise serializers.ValidationError('Некорректные настройки.')
    form = PolicyForm(data=request.data.get('policy'))
    form.is_valid(raise_exception=True)
    with transaction.atomic():
        company = Organization.objects.select_for_update().get(pk=company.pk)
        row,_ = DutyRoster.objects.get_or_create(organization=company)
        if request.data.get('previous') != row.config.get('routing',DEFAULT):
            return Response({'detail':'Правило уже изменилось. Загрузите актуальные настройки.'},status=409)
        row.config = {**row.config,'routing':form.validated_data}
        row.save(update_fields=['config'])
        audit(request.user,'duty.routing.settings',company.pk,form.validated_data)
        log.info('duty_routing_saved organization=%s actor=%s',company.pk,request.user.pk)
    return Response(form.validated_data)

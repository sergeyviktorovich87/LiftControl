"""Organization-local daily queue and administrator-owned home preferences."""
from datetime import datetime, time, timedelta, timezone as utc
from zoneinfo import ZoneInfo
from django.db import transaction, connection
from django.db.models import Case, When, Value, IntegerField, Q, Func, TextField, F, Exists, OuterRef
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework import serializers
from .access import MemberAccess, admin_user, audit, org, technician_id
from .duty_routing import policy_for
from .models import Elevator, HomePreference, Organization, Ticket

DEFAULTS = {'refresh_seconds':30, 'attention_count':6, 'attention_days':7}
LIMITS = {'refresh_seconds':(10,300), 'attention_count':(2,100), 'attention_days':(1,90)}
CLOSED = ('DONE','CANCELED')


def preferences(company):
    row = HomePreference.objects.filter(organization=company).first()
    return {**{key:getattr(row,key) if row else value for key,value in DEFAULTS.items()},
            'updated_at':row.updated_at.isoformat() if row else None}



# The pulse is only for optional in-app toasts. It is not the active alarm
# list, an alarm receipt or a replacement for the existing urgent transport.
TICKET_PULSE_SIZE = 32


@api_view(['GET'])
@permission_classes([MemberAccess])
def ticket_pulse(request):
    company = org(request.user)
    rows = Ticket.objects.filter(organization=company)
    head = rows.order_by('-pk').values_list('pk',flat=True).first() or 0
    after = request.query_params.get('after')
    result = {'cursor': head, 'items': [], 'has_more': False}
    if after is not None:
        after = serializers.IntegerField(min_value=0,max_value=2**63-1).run_validation(after)
        if after < head:
            current = list(rows.filter(pk__gt=after,pk__lte=head,status=Ticket.Status.NEW).exclude(
                created_by=request.user,
            ).order_by('pk').values('id','building__address','elevator__building__address')[:TICKET_PULSE_SIZE+1])
            window = current[:TICKET_PULSE_SIZE]
            result['items'] = [{'id': row['id'], 'address': row['building__address'] or row['elevator__building__address'] or ''}
                               for row in window]
            if len(current) > TICKET_PULSE_SIZE:
                result['cursor'], result['has_more'] = window[-1]['id'], True
    return Response(result,headers={'Cache-Control':'private, no-store'})

@api_view(['GET','PUT'])
@permission_classes([MemberAccess])
def settings(request):
    if not admin_user(request.user):
        raise PermissionDenied('Настройки главной страницы доступны только администратору.')
    company = org(request.user)
    if request.method == 'GET':
        return Response(preferences(company), headers={'Cache-Control':'private, no-store'})
    if not isinstance(request.data,dict) or set(request.data) != {*DEFAULTS, 'expected_updated_at'}:
        raise ValidationError('Передайте параметры главной страницы и версию настроек.')
    values = {}
    for key,(low,high) in LIMITS.items():
        value=request.data[key]
        if type(value) is not int or not low <= value <= high:
            raise ValidationError({key:f'Допустимо целое число от {low} до {high}.'})
        values[key]=value
    with transaction.atomic():
        Organization.objects.select_for_update().get(pk=company.pk)
        previous=preferences(company)
        if request.data['expected_updated_at'] != previous['updated_at']:
            return Response({'detail':'Настройки уже изменены. Загрузите актуальные значения.'},status=409)
        HomePreference.objects.update_or_create(organization=company,defaults=values)
        audit(request.user,'home.settings',company.pk,{'before':{k:previous[k] for k in DEFAULTS},'after':values})
    return Response(preferences(company), headers={'Cache-Control':'private, no-store'})


def workday_period(instant, zone, work_start):
    """Return the organization-local label and half-open UTC workday bounds.

    Number every local date, including days off: the 24-hour feed also
    serves emergency calls. Compare UTC instants across offset transitions.
    """
    day = instant.astimezone(zone).date()

    def boundary(date):
        return datetime.combine(date, work_start, zone).astimezone(utc.utc)

    start = boundary(day)
    effective = instant.astimezone(utc.utc)
    while effective < start:
        day -= timedelta(days=1)
        start = boundary(day)
    return day, start, boundary(day + timedelta(days=1))


def day_numbers(rows, company, zone, now, work_start):
    if not rows:
        return {}, {}

    def period(created):
        return workday_period(created, zone, work_start)

    blocks = {period(row.created_at) for row in rows}
    periods = Q()
    for _, start, end in blocks:
        periods |= Q(created_at__gte=start, created_at__lt=end)
    entries = (Ticket.objects.filter(periods, organization=company, created_at__lte=now)
               .order_by('created_at', 'pk').values_list('pk', 'created_at'))
    wanted = {row.pk for row in rows}
    numbers, counters, labels = {}, {}, {}
    for pk, created in entries.iterator():
        day, start, _ = period(created)
        counters[start] = counters.get(start, 0) + 1
        if pk in wanted:
            numbers[pk] = counters[start]
            labels[pk] = day
    return numbers, labels


HISTORY_STATES = {
    'new': Q(status__in=('NEW','ASSIGNED')),
    'progress': Q(status='IN_PROGRESS'),
    'done': Q(status='DONE'),
    'canceled': Q(status='CANCELED'),
}
REPAIR_MARKED = Q(has_repair_decision=True, status__in=('NEW','IN_PROGRESS')) & ~Q(priority='ENTRAPMENT')
HISTORY_STATES['new'] &= ~REPAIR_MARKED
HISTORY_STATES['progress'] &= ~REPAIR_MARKED
HISTORY_STATES['repair'] = Q(status__in=('STOPPED','LONG_REPAIR')) | REPAIR_MARKED


@api_view(['GET'])
@permission_classes([MemberAccess])
def feed(request):
    from .views import TicketViewSet
    from .serializers import TicketSerializer
    company,now=org(request.user),timezone.now()
    zone=ZoneInfo(company.timezone)
    # Routing enabled/disabled controls assignment only, never the day boundary.
    work_start = time.fromisoformat(policy_for(company)['start'])
    day, start, end = workday_period(now, zone, work_start)
    # Use the same annotated, tenant-scoped records and serializer as tickets.
    all_rows = TicketViewSet.queryset.filter(organization=company, created_at__lte=now)
    today = all_rows.filter(created_at__gte=start, created_at__lt=end)
    active=all_rows.exclude(status__in=CLOSED)
    older=active.filter(created_at__lt=start)
    alarms=active.filter(priority='ENTRAPMENT')
    view=request.query_params.get('view','today')
    state=request.query_params.get('state','all')
    states = ('all','open',*HISTORY_STATES) if view == 'history' else ('all','open','done')
    if view not in ('today','older','alarms','history') or state not in states:
        raise ValidationError('Неизвестный фильтр заявок.')
    rows={'today':today,'older':older,'alarms':alarms,'history':all_rows}[view]
    if state=='open':rows=rows.exclude(status__in=CLOSED)
    elif state in HISTORY_STATES:rows=rows.filter(HISTORY_STATES[state])
    if view == 'history':
        priority = request.query_params.get('priority')
        assignee = request.query_params.get('assignee')
        if priority:
            if priority not in Ticket.Priority.values:
                raise ValidationError('Неизвестный приоритет заявки.')
            rows = rows.filter(priority=priority)
        if assignee:
            if not assignee.isascii() or not assignee.isdecimal() or len(assignee)>15 or int(assignee)<1:
                raise ValidationError('Некорректный исполнитель.')
            rows = rows.filter(assigned_to_id=int(assignee))
    if request.query_params.get('mine')=='1':
        person=technician_id(request.user)
        if not person:
            rows=rows.none()
        else:
            rows=rows.filter(Q(assigned_to_id=person) | Q(assigned_to__isnull=True, second_elevator__isnull=True,
                elevator__assigned_technician_id=person) & ~Q(priority='ENTRAPMENT'))
    search=request.query_params.get('search','').strip()
    if len(search)>150:raise ValidationError('Поиск ограничен 150 символами.')
    if search:
        names = ('title','description','building__address','elevator__building__address',
                 'entrance_hint','elevator__entrance','elevator__inventory_number','elevator__factory_number',
                 'second_elevator__entrance','second_elevator__inventory_number','second_elevator__factory_number',
                 'assigned_to__full_name')
        match = Q()
        for name in names:
            match |= Q(**{name+'__icontains':search})
        # SQLite LIKE folds ASCII only. Preserve Cyrillic search in local installs.
        if connection.vendor=='sqlite':
            connection.ensure_connection()
            connection.connection.create_function('lc_casefold_join',-1,lambda *values:' '.join(str(value or '') for value in values).casefold(),deterministic=True)
            rows=rows.annotate(home_search=Func(*(F(name) for name in names),function='lc_casefold_join',output_field=TextField()))
            match=Q(home_search__contains=search.casefold())
        if view == 'history':
            extra = Elevator.objects.filter(organization=company, additional_tickets=OuterRef('pk'))
            lift_fields = ('entrance','inventory_number','factory_number')
            if connection.vendor == 'sqlite':
                extra = extra.annotate(history_search=Func(*lift_fields, function='lc_casefold_join', output_field=TextField()))
                extra = extra.filter(history_search__contains=search.casefold())
            else:
                extra = extra.filter(Q(entrance__icontains=search)|Q(inventory_number__icontains=search)|Q(factory_number__icontains=search))
            match |= Q(Exists(extra))
        if search.isascii() and search.isdigit() and len(search)<15:match|=Q(pk=int(search))
        rows=rows.filter(match)
    try:page=int(request.query_params.get('page','1'))
    except (ValueError,TypeError):raise ValidationError('Некорректная страница.')
    if not 1<=page<=100000:raise ValidationError('Некорректная страница.')
    size = 20 if view == 'history' else 10
    count=rows.count();page=min(page,max(1,(count+size-1)//size))
    # Descending instants keep distinct workdays contiguous in non-today views.
    ordering = ('-created_at','-pk')
    if view == 'today':
        ordering = ('home_urgency', '-created_at', '-pk')
    rows = list(rows.annotate(
        home_urgency=Case(When(Q(priority='ENTRAPMENT') & ~Q(status__in=CLOSED), then=Value(0)),
                          default=Value(1), output_field=IntegerField()),
    ).order_by(*ordering)[(page-1)*size:page*size])
    numbers, labels = day_numbers(rows, company, zone, now, work_start)
    tickets = TicketSerializer(rows, many=True, context={'request': request}).data
    for row, ticket in zip(rows, tickets):
        ticket['day_number'] = numbers.get(row.pk)
        ticket['day'] = (labels.get(row.pk) or workday_period(row.created_at, zone, work_start)[0]).isoformat()

    return Response({'date':day,'since':start,'until':end,'through':now,'duty_period':False,'timezone':company.timezone,
        'preferences':preferences(company),'count':count,'page':page,'page_size':size,
        'counts':{'all':today.count(),'open':today.exclude(status__in=CLOSED).count(),
                  'done':today.filter(status='DONE').count(),'older':older.count(),'alarms':alarms.count()},
        'results':tickets},
        headers={'Cache-Control':'private, no-store'})

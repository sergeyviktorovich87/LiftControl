"""Organization-local daily queue and administrator-owned home preferences."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
from django.db import transaction, connection
from django.db.models import Case, When, Value, IntegerField, Q, Func, TextField, F
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from .access import MemberAccess, admin_user, audit, org, technician_id
from .models import HomePreference, Organization, Ticket

DEFAULTS = {'refresh_seconds':30, 'attention_count':6, 'attention_days':7}
LIMITS = {'refresh_seconds':(10,300), 'attention_count':(2,100), 'attention_days':(1,90)}
CLOSED = ('DONE','CANCELED')


def preferences(company):
    row = HomePreference.objects.filter(organization=company).first()
    return {**{key:getattr(row,key) if row else value for key,value in DEFAULTS.items()},
            'updated_at':row.updated_at.isoformat() if row else None}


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


def day_numbers(rows, company, zone, now):
    if not rows:
        return {}

    dates = {row.home_day for row in rows}
    days = Q()
    for day in dates:
        start = datetime.combine(day, time.min, zone)
        end = datetime.combine(day + timedelta(days=1), time.min, zone)
        days |= Q(created_at__gte=start, created_at__lt=end)
    entries = (Ticket.objects.filter(days, organization=company, created_at__lte=now)
               .order_by('created_at', 'pk').values_list('pk', 'created_at'))
    wanted = {row.pk for row in rows}
    numbers, counters = {}, {}
    for pk, created in entries.iterator():
        day = created.astimezone(zone).date()
        counters[day] = counters.get(day, 0) + 1
        if pk in wanted:
            numbers[pk] = counters[day]
    return numbers


@api_view(['GET'])
@permission_classes([MemberAccess])
def feed(request):
    from .views import TicketViewSet
    from .serializers import TicketSerializer
    company,now=org(request.user),timezone.now()
    zone=ZoneInfo(company.timezone)
    day=now.astimezone(zone).date()
    start=datetime.combine(day,time.min,zone)
    end=datetime.combine(day+timedelta(days=1),time.min,zone)
    # Use the same annotated, tenant-scoped records and serializer as tickets.
    all_rows=TicketViewSet.queryset.filter(organization=company,created_at__lte=now)
    today=all_rows.filter(created_at__gte=start,created_at__lt=end)
    active=all_rows.exclude(status__in=CLOSED)
    older=active.filter(created_at__lt=start)
    alarms=active.filter(priority='ENTRAPMENT')
    view=request.query_params.get('view','today')
    state=request.query_params.get('state','all')
    if view not in ('today','older','alarms') or state not in ('all','open','done'):
        raise ValidationError('Неизвестный фильтр заявок.')
    rows={'today':today,'older':older,'alarms':alarms}[view]
    if state=='open':rows=rows.exclude(status__in=CLOSED)
    elif state=='done':rows=rows.filter(status='DONE')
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
        match=Q(title__icontains=search)|Q(description__icontains=search)|Q(building__address__icontains=search)|Q(elevator__building__address__icontains=search)|Q(elevator__entrance__icontains=search)|Q(elevator__inventory_number__icontains=search)|Q(elevator__factory_number__icontains=search)|Q(assigned_to__full_name__icontains=search)
        # SQLite's built-in LIKE only folds ASCII; keep Cyrillic searches
        # consistent with PostgreSQL without loading unpaginated rows in Python.
        if connection.vendor=='sqlite':
            connection.ensure_connection()
            connection.connection.create_function('lc_casefold_join',-1,lambda *values:' '.join(str(value or '') for value in values).casefold(),deterministic=True)
            fields=[F(name) for name in ('title','description','building__address','elevator__building__address','elevator__entrance','elevator__inventory_number','elevator__factory_number','assigned_to__full_name')]
            rows=rows.annotate(home_search=Func(*fields,function='lc_casefold_join',output_field=TextField()))
            match=Q(home_search__contains=search.casefold())
        if search.isascii() and search.isdigit() and len(search)<15:match|=Q(pk=int(search))
        rows=rows.filter(match)
    try:page=int(request.query_params.get('page','1'))
    except (ValueError,TypeError):raise ValidationError('Некорректная страница.')
    if not 1<=page<=100000:raise ValidationError('Некорректная страница.')
    count=rows.count();page=min(page,max(1,(count+9)//10))
    rows = list(rows.annotate(
        home_day=TruncDate('created_at', tzinfo=zone),
        home_urgency=Case(When(Q(priority='ENTRAPMENT') & ~Q(status__in=CLOSED), then=Value(0)),
                          default=Value(1), output_field=IntegerField()),
    ).order_by('-home_day', 'home_urgency', '-created_at', '-pk')[(page-1)*10:page*10])
    numbers = day_numbers(rows, company, zone, now)
    tickets = TicketSerializer(rows, many=True, context={'request': request}).data
    for row, ticket in zip(rows, tickets):
        ticket['day_number'] = numbers.get(row.pk)
        ticket['day'] = row.home_day.isoformat()

    return Response({'date':day,'since':start,'until':end,'through':now,'timezone':company.timezone,
        'preferences':preferences(company),'count':count,'page':page,'page_size':10,
        'counts':{'all':today.count(),'open':today.exclude(status__in=CLOSED).count(),
                  'done':today.filter(status='DONE').count(),'older':older.count(),'alarms':alarms.count()},
        'results':tickets},
        headers={'Cache-Control':'private, no-store'})

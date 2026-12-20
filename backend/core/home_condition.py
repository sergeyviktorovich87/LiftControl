"""Current repair work and repeated calls. No invented links for house-only calls."""
from datetime import timedelta
from django.db.models import Count, Max, Q, Exists, OuterRef, Subquery
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from .access import MemberAccess, manager, org
from .models import Elevator, Ticket
from .home_interventions import intervention_rows


def current_lifts(company):
    return Elevator.objects.filter(organization=company, active=True, deleted_at__isnull=True,
        building__organization=company, building__deleted_at__isnull=True).select_related('building', 'assigned_technician')


def recent(company, now, days=7):
    return Ticket.objects.filter(organization=company,
        created_at__gte=now-timedelta(days=days), created_at__lte=now).exclude(status='CANCELED')


def lift_data(lift):
    return {'id':lift.pk, 'address':lift.building.address, 'entrance':lift.entrance,
            'entrance_kind':lift.entrance_kind, 'number':lift.display_number}


@api_view(['GET'])
@permission_classes([MemberAccess])
def condition(request):
    company, now = org(request.user), timezone.now()
    from .home_feed import preferences
    config=preferences(company)
    lifts = {lift.pk:lift for lift in current_lifts(company)}
    from .repair_state import repair_events
    decisions=repair_events().filter(organization=company,ticket_id=OuterRef('pk')).order_by('-pk')
    can_intervene = manager(request.user)
    work = Ticket.objects.filter(Q(elevator_id__in=lifts) | Q(second_elevator_id__in=lifts) | Q(extra_elevators__in=lifts), organization=company,
        status__in=['NEW','IN_PROGRESS','STOPPED','LONG_REPAIR']).annotate(
            repair_decision=Exists(decisions),repair_note=Subquery(decisions.values('reason')[:1])
        ).filter(Q(status__in=['STOPPED','LONG_REPAIR']) | Q(repair_decision=True)).exclude(
            priority='ENTRAPMENT').order_by('-updated_at','-pk')
    if can_intervene:
        work = work.annotate(repair_started=Subquery(decisions.order_by('created_at', 'pk').values('created_at')[:1])
        ).select_related('building', 'elevator__building', 'elevator__assigned_technician', 'assigned_to')
    work = list(work.distinct().prefetch_related('extra_elevators'))
    ranks = {'LONG_REPAIR':0,'STOPPED':1,'IN_PROGRESS':2,'NEW':3}
    chosen = {}
    for ticket in work:
        for lift_id in (ticket.elevator_id, ticket.second_elevator_id, *(lift.pk for lift in ticket.extra_elevators.all())):
            if lift_id not in lifts:
                continue
            previous = chosen.get(lift_id)
            if previous is None or ranks[ticket.status] < ranks[previous.status]:
                chosen[lift_id] = ticket
    repairs = []
    for lift in lifts.values():
        ticket = chosen.get(lift.pk)
        if ticket is None and lift.stopped_at is None:
            continue
        from .ticket_flow import current_ticket_title
        repairs.append({**lift_data(lift), 'ticket_id':ticket.pk if ticket else None,
            'status':ticket.status if ticket else 'STOPPED',
            'reason':(ticket.long_repair_reason or ticket.stop_reason or ticket.repair_note or current_ticket_title(ticket)) if ticket else lift.stop_reason,
            'since':(ticket.stopped_at or ticket.accepted_at or ticket.created_at) if ticket else lift.stopped_at})
    calls = recent(company, now, config['attention_days'])
    totals = {}
    for field in ('elevator_id', 'second_elevator_id', 'extra_elevators'):
        for row in calls.filter(**{f'{field}__in': lifts}).values(field).annotate(count=Count('pk'), latest_at=Max('created_at')):
            lift_id = row[field]
            count, latest = totals.get(lift_id, (0, row['latest_at']))
            totals[lift_id] = (count + row['count'], max(latest, row['latest_at']))
    attention = [{**lift_data(lifts[lift_id]), 'count': count, 'latest_at': latest}
        for lift_id, (count, latest) in sorted(totals.items(), key=lambda item: (-item[1][0], -item[1][1].timestamp(), item[0]))
        if count >= config['attention_count']]
    payload = {'repairs':repairs, 'attention':attention, 'since':now-timedelta(days=config['attention_days']), 'through':now,'preferences':config}
    if can_intervene:
        payload['interventions'] = intervention_rows(company, now, lifts, work, chosen)
    return Response(payload, headers={'Cache-Control':'private, no-store'})


@api_view(['GET'])
@permission_classes([MemberAccess])
def attention_tickets(request, pk):
    company, now = org(request.user), timezone.now()
    from .home_feed import preferences
    config=preferences(company)
    lift = get_object_or_404(current_lifts(company), pk=pk)
    from .serializers import TicketSerializer
    rows = recent(company, now, config['attention_days']).filter(Q(elevator=lift) | Q(second_elevator=lift) | Q(extra_elevators=lift)).distinct().select_related('elevator', 'second_elevator').prefetch_related('extra_elevators').order_by('-created_at','-pk')
    return Response({'lift':lift_data(lift), 'since':now-timedelta(days=config['attention_days']), 'preferences':config, 'tickets':TicketSerializer(rows,many=True,context={'request':request}).data},
        headers={'Cache-Control':'private, no-store'})


@api_view(['GET'])
@permission_classes([MemberAccess])
def monthly_lift_tickets(request, pk):
    from datetime import datetime, time, timezone as utc
    from zoneinfo import ZoneInfo
    from rest_framework.exceptions import ValidationError

    company, now = org(request.user), timezone.now()
    lift = get_object_or_404(current_lifts(company), pk=pk)
    zone = ZoneInfo(company.timezone)
    through = now.astimezone(zone).date()
    since = through - timedelta(days=29)
    start = datetime.combine(since, time.min, zone).astimezone(utc.utc)
    rows = Ticket.objects.filter(
        Q(elevator_id=lift.pk) | Q(second_elevator_id=lift.pk) | Q(extra_elevators=lift),
        organization=company, created_at__gte=start, created_at__lte=now,
    ).exclude(status=Ticket.Status.CANCELED).order_by('-created_at', '-pk').distinct()
    total = rows.count()
    if (before := request.query_params.get('before')) is not None:
        if not before.isascii() or not before.isdecimal() or len(before) > 18:
            raise ValidationError({'before': 'Некорректная страница.'})
        cursor = rows.filter(pk=int(before)).values('created_at', 'pk').first()
        if (request.query_params.get('through') not in (None, through.isoformat()) or cursor is None):
            return Response({'detail':'Период или список изменился. Откройте первую страницу.'},
                            status=409, headers={'Cache-Control':'private, no-store'})
        rows = rows.filter(Q(created_at__lt=cursor['created_at'])
                           | Q(created_at=cursor['created_at'], pk__lt=cursor['pk']))
    page = list(rows.values('pk', 'created_at', 'title', 'description', 'priority', 'status', 'repair')[:21])
    has_more = len(page) > 20
    tickets = []
    for row in page[:20]:
        tickets.append({
            'id': row['pk'], 'created_at': row['created_at'], 'title': row['title'],
            'description': row['description'][:600], 'priority': row['priority'], 'status': row['status'],
            'resolution': row['repair'][:500] if row['status'] == Ticket.Status.DONE else '',
        })
    return Response({
        'lift': lift_data(lift), 'since': since.isoformat(), 'through': through.isoformat(), 'total': total,
        'tickets': tickets, 'next_before': tickets[-1]['id'] if has_more else None,
    }, headers={'Cache-Control': 'private, no-store'})

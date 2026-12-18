from datetime import datetime, time, timedelta, timezone as utc
from unittest.mock import patch
from zoneinfo import ZoneInfo
from django.utils import timezone
from django.test import TestCase
from . import tests_home_condition as fixture
from .models import Elevator,HomePreference,Membership,Technician,Ticket,AuditEvent,DutyRoster
from .duty_routing import DEFAULT
from .home_feed import workday_period


class HomeFeedTests(TestCase):
    setUp=fixture.HomeConditionTests.setUp
    ticket=fixture.HomeConditionTests.ticket
    condition=fixture.HomeConditionTests.condition
    def feed(self,**params):
        return self.client.get('/api/home/feed/',params)

    def save_settings(self,**overrides):
        body={'refresh_seconds':30,'attention_count':6,'attention_days':7,'expected_updated_at':None,**overrides}
        return self.client.put('/api/home/settings/',body,format='json')

    def test_daily_calendar_includes_done_canceled_and_older_open_is_separate(self):
        self.org.timezone='Asia/Chita';self.org.save(update_fields=['timezone'])
        # Saturday still has a request day, and the disabled flag only governs routing.
        start=datetime(2026,12,4,22,30,tzinfo=utc.utc)  # 07:30 Saturday in Chita
        now=start+timedelta(hours=1)
        old_policy=self.client.get('/api/duty/routing/').data
        saved=self.client.put('/api/duty/routing/', {
            'previous':old_policy, 'policy':{**old_policy, 'enabled':False, 'start':'07:30'},
        },format='json')
        self.assertEqual(saved.status_code,200,saved.data)
        ids=[]
        for state,stamp in [('NEW',start),('DONE',start+timedelta(minutes=10)),('CANCELED',start+timedelta(minutes=20)),('NEW',start-timedelta(seconds=1)),('NEW',now+timedelta(seconds=1))]:
            ticket=self.ticket(status=state);Ticket.objects.filter(pk=ticket.pk).update(created_at=stamp);ids.append(ticket.pk)
        with patch('core.home_feed.timezone.now',return_value=start-timedelta(seconds=1)):
            data=self.feed().data
            self.assertEqual(str(data['date']),'2026-12-04')
            self.assertEqual(data['until'],start)
            self.assertEqual([row['id'] for row in data['results']],[ids[3]])
        with patch('core.home_feed.timezone.now',return_value=start):
            data=self.feed().data
            self.assertEqual([row['id'] for row in data['results']],[ids[0]])
        with patch('core.home_feed.timezone.now',return_value=now):
            data=self.feed().data
            self.assertEqual((data['since'],data['until']),(start,start+timedelta(days=1)))
            self.assertEqual(str(data['date']),'2026-12-05')
            self.assertEqual(data['counts'],{'all':3,'open':1,'done':1,'older':1,'alarms':0})
            self.assertEqual([(row['id'], row['day_number'], row['day']) for row in data['results']],
                             [(ids[i], i + 1, '2026-12-05') for i in (2, 1, 0)])
            self.assertEqual([(row['id'], row['day_number'], row['day']) for row in self.feed(view='older').data['results']],
                             [(ids[3], 1, '2026-12-04')])
            self.assertEqual([(row['id'], row['day_number']) for row in self.feed(state='done').data['results']],
                             [(ids[1], 2)])

    def test_active_policy_is_scoped_to_organization_and_reflected_in_history(self):
        self.org.timezone = 'Asia/Yakutsk'
        self.org.save(update_fields=['timezone'])
        self.other.timezone = 'Asia/Chita'
        self.other.save(update_fields=['timezone'])
        Membership.objects.create(user=self.sender,organization=self.other,role='ADMIN')
        DutyRoster.objects.create(organization=self.org,config={'routing':{**DEFAULT,'start':'10:00'}})
        DutyRoster.objects.create(organization=self.other,config={'routing':{**DEFAULT,'start':'11:30'}})
        now = datetime(2026,12,5,1,29,tzinfo=utc.utc)
        morning = self.ticket()
        Ticket.objects.filter(pk=morning.pk).update(created_at=now)
        with patch('core.home_feed.timezone.now',return_value=now):
            self.assertEqual(self.feed().data['since'],datetime(2026,12,5,1,tzinfo=utc.utc))
            foreign = self.client.get('/api/home/feed/',HTTP_X_ORGANIZATION_ID=str(self.other.pk)).data
            self.assertEqual(foreign['since'],datetime(2026,12,4,2,30,tzinfo=utc.utc))
            self.assertEqual(foreign['results'],[])
            previous=self.client.get('/api/duty/routing/').data
            result=self.client.put('/api/duty/routing/',{
                'previous':previous,'policy':{**previous,'start':'11:30'},
            },format='json')
            self.assertEqual(result.status_code,200,result.data)
            active=self.feed().data
            self.assertEqual(active['until'],datetime(2026,12,5,2,30,tzinfo=utc.utc))
            self.assertEqual([t['id'] for t in active['results']],[morning.pk])
            history=self.feed(view='history').data['results']
            self.assertEqual([(t['id'],t['day'],t['day_number']) for t in history],
                             [(morning.pk,'2026-12-04',1)])
        boundary=datetime(2026,12,5,2,30,tzinfo=utc.utc)
        with patch('core.home_feed.timezone.now',return_value=boundary):
            self.assertEqual(self.feed().data['results'],[])
            older=self.feed(view='older').data['results']
            self.assertEqual([t['id'] for t in older],[morning.pk])
        morning.refresh_from_db()
        self.assertEqual(morning.created_at,now)

    def test_dst_fall_back_does_not_restart_the_workday_twice(self):
        zone=ZoneInfo('America/New_York')
        work_start=time(1,30)
        boundary=datetime(2026,11,1,5,30,tzinfo=utc.utc)
        self.assertEqual(workday_period(boundary-timedelta(seconds=1),zone,work_start)[2],boundary)
        for minutes in (0,30,60):
            self.assertEqual(workday_period(boundary+timedelta(minutes=minutes),zone,work_start)[1],boundary)

    def test_older_groups_are_chronological_across_the_same_calendar_morning(self):
        self.org.timezone='Asia/Chita'
        self.org.save(update_fields=['timezone'])
        start=datetime(2026,12,5,tzinfo=utc.utc)  # 09:00 locally
        alarm=self.ticket(priority='ENTRAPMENT')
        normal=self.ticket()
        for ticket,stamp in ((alarm,start-timedelta(minutes=1)),(normal,start+timedelta(minutes=1))):
            Ticket.objects.filter(pk=ticket.pk).update(created_at=stamp)
        with patch('core.home_feed.timezone.now',return_value=start+timedelta(days=1,minutes=1)):
            data=self.feed(view='older').data
            self.assertEqual([(t['id'],t['day']) for t in data['results']],
                             [(normal.pk,'2026-12-05'),(alarm.pk,'2026-12-04')])
            self.assertEqual(data['counts']['alarms'],1)

    def test_all_pages_and_old_entrapments_remain_reachable(self):
        for _ in range(23):self.ticket(status='DONE')
        urgent=self.ticket(priority='ENTRAPMENT');Ticket.objects.filter(pk=urgent.pk).update(created_at=timezone.now()-timedelta(days=3))
        seen=[]
        for page in (1,2,3):
            result=self.feed(page=page)
            self.assertEqual(result.status_code,200,result.data)
            self.assertEqual(result.data['count'],23)
            seen.extend(row['day_number'] for row in result.data['results'])
        self.assertEqual(seen, list(range(23, 0, -1)))
        self.assertEqual(self.feed().data['counts']['alarms'],1)
        self.assertEqual(self.feed(view='alarms').data['results'][0]['id'],urgent.pk)
        self.assertEqual(self.feed(page='nope').status_code,400)
        self.assertEqual(self.feed(view='foreign').status_code,400)

    def test_settings_only_admin_and_tenant_scoped(self):
        for role in ('DIRECTOR','DISPATCHER','MECHANIC'):
            person=Technician.objects.create(organization=self.org,full_name=role)
            Membership.objects.filter(user=self.sender,organization=self.org).update(role=role,technician=person)
            self.assertEqual(self.client.get('/api/home/settings/').status_code,403)
            self.assertEqual(self.save_settings().status_code,403)
            self.assertEqual(self.feed().status_code,200)
            self.assertFalse(self.client.get('/api/me/').data['can_configure_home'])
        Membership.objects.filter(user=self.sender,organization=self.org).update(role='ADMIN')
        self.assertEqual(self.save_settings(attention_count=3).status_code,200)
        self.assertEqual(self.client.get('/api/home/settings/',HTTP_X_ORGANIZATION_ID=str(self.other.pk)).status_code,403)
        Membership.objects.create(user=self.sender,organization=self.other,role='ADMIN')
        other=self.client.get('/api/home/settings/',HTTP_X_ORGANIZATION_ID=str(self.other.pk))
        self.assertEqual(other.data['attention_count'],6)
        self.assertEqual(HomePreference.objects.get(organization=self.org).attention_count,3)

    def test_validation_conflict_and_read_does_not_write(self):
        self.assertEqual(self.client.get('/api/home/settings/').status_code,200)
        self.assertFalse(HomePreference.objects.exists())
        for key,value in [('refresh_seconds',1),('refresh_seconds',301),('attention_count',True),('attention_count',1),('attention_days',0),('attention_days',91)]:
            self.assertEqual(self.save_settings(**{key:value}).status_code,400)
        self.assertEqual(self.client.put('/api/home/settings/',[{}],format='json').status_code,400)
        first=self.save_settings(refresh_seconds=60,attention_count=3,attention_days=2)
        self.assertEqual(first.status_code,200,first.data)
        self.assertEqual(self.save_settings().status_code,409)
        self.assertTrue(AuditEvent.objects.filter(action='home.settings').exists())
        self.assertEqual(self.feed().data['preferences']['refresh_seconds'],60)

    def test_attention_rule_applies_to_counts_and_history(self):
        now=timezone.now()
        first=self.ticket(status='DONE');second=self.ticket()
        old=self.ticket();Ticket.objects.filter(pk=old.pk).update(created_at=now-timedelta(days=3))
        self.ticket(status='CANCELED')
        result=self.save_settings(attention_count=2,attention_days=2)
        self.assertEqual(result.status_code,200,result.data)
        rows=self.condition().data['attention']
        self.assertEqual([(row['id'],row['count']) for row in rows],[(self.lift.pk,2)])
        history=self.client.get(f'/api/home/attention/{self.lift.pk}/').data
        self.assertEqual({row['id'] for row in history['tickets']},{first.pk,second.pk})

    def test_feed_search_and_scope_never_include_another_organization(self):
        self.ticket(title='Особая дверь')
        self.assertEqual(self.feed(search='особая').data['count'],1)
        self.assertEqual(self.feed(search='not found').data['count'],0)
        self.assertEqual(self.feed(search='x'*151).status_code,400)
        self.assertEqual(self.client.get('/api/home/feed/',HTTP_X_ORGANIZATION_ID=str(self.other.pk)).status_code,403)

    def test_history_includes_previous_days_with_status_search_and_paging(self):
        older = self.ticket(status='DONE', title='Старые двери')
        Ticket.objects.filter(pk=older.pk).update(created_at=timezone.now()-timedelta(days=30))
        alarm = self.ticket(priority='ENTRAPMENT')
        for _ in range(20):
            self.ticket(status='CANCELED')
        history = self.feed(view='history').data
        self.assertEqual((history['count'], history['page_size']), (22,20))
        self.assertNotEqual(history['results'][0]['id'],alarm.pk)
        self.assertEqual([row['id'] for row in self.feed(view='history',page=2).data['results']], [alarm.pk,older.pk])
        self.assertEqual([row['id'] for row in self.feed(view='history',state='done',search='двери').data['results']], [older.pk])
        self.assertEqual(self.feed(view='history',state='canceled').data['count'],20)
        self.assertEqual(self.feed(view='history',priority='ENTRAPMENT').data['count'],1)
        self.assertEqual(self.feed(view='history',assignee='oops').status_code,400)

    def test_history_search_returns_one_result_for_matching_extra_lifts(self):
        ticket = self.ticket()
        for index in (1, 2):
            extra = Elevator.objects.create(organization=self.org, building=self.building,
                                            inventory_number=f'СТАРЫЙ-{index}')
            ticket.extra_elevators.add(extra)
        result = self.feed(view='history',search='старый').data
        self.assertEqual(result['count'],1)
        self.assertEqual(result['results'][0]['id'],ticket.pk)

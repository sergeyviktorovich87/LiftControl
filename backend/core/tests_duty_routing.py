from datetime import datetime, timedelta, timezone as utc
from unittest.mock import patch
from zoneinfo import ZoneInfo
from django.utils import timezone
from . import tests_field_ops as fixture
from .models import DutyShift, Ticket, Membership, Building, AuditEvent, NotificationInbox, Elevator
from .duty_handover import handover_due_tickets


class DutyRoutingTests(fixture.TestCase):
    setUp=fixture.FieldOperationsTests.setUp
    login=fixture.FieldOperationsTests.login

    def shift(self, **values):
        now=timezone.now()
        return DutyShift.objects.create(organization=self.org,technician=self.second,
            start=values.pop('start',now-timedelta(hours=1)),end=values.pop('end',now+timedelta(hours=1)),**values)

    def create(self, **values):
        return self.client.post('/api/tickets/',{'building':self.lift.building_id,'elevator':self.lift.pk,
            'title':'Проверить двери','description':'Поступила заявка',**values},format='json')

    def setting(self,shift,mode,stamp=None):
        return self.client.post(f'/api/duty/{shift.pk}/assignment/',{'assignment_mode':mode,
            'expected_updated_at':stamp or shift.updated_at.isoformat()},format='json')

    def roster(self,shift):
        zone=ZoneInfo(self.org.timezone)
        response=self.client.get('/api/duty/roster/',{
            'from':shift.start.astimezone(zone).date().isoformat(),
            'to':shift.end.astimezone(zone).date().isoformat()})
        self.assertEqual(response.status_code,200,response.data)
        return response.data

    def test_every_priority_explicit_other_assignment_and_unknown_lift_follow_duty(self):
        self.lift.assigned_technician=self.tech;self.lift.save()
        shift=self.shift(assignment_mode='DUTY')
        for priority in Ticket.Priority.values:
            result=self.create(priority=priority,assigned_to=self.tech.pk)
            self.assertEqual(result.status_code,201,result.data)
            self.assertEqual(result.data['assigned_to'],self.second.pk)
        result=self.create(elevator=None)
        self.assertEqual(result.status_code,201,result.data);self.assertEqual(result.data['assigned_to'],self.second.pk)
        self.assertEqual(self.client.get('/api/me/').data['duty_shift']['assignment_mode'],'DUTY')
        rows=self.roster(shift)
        self.assertEqual(next(s for day in rows for s in day['shifts'] if s['id']==shift.pk)['assignment_mode'],'DUTY')

    def test_handover_transfers_new_and_in_progress_without_touching_completed(self):
        self.lift.assigned_technician = self.tech
        self.lift.save(update_fields=['assigned_technician'])
        shift = self.shift(assignment_mode='DUTY')
        # Entrapment still requires explicit acceptance; ordinary duty work is
        # automatically accepted on creation, including before handover.
        new_id = self.create(priority=Ticket.Priority.ENTRAPMENT).data['id']
        accepted_id, finished_id = [self.create().data['id'] for _ in range(2)]
        self.login(self.colleague)
        self.assertEqual(Ticket.objects.get(pk=accepted_id).status, Ticket.Status.IN_PROGRESS)
        finished = self.client.post(f'/api/tickets/{finished_id}/complete/',
                                    {'work_description':'Двери отрегулированы'}, format='json')
        self.assertEqual(finished.status_code, 200, finished.data)
        self.assertEqual(handover_due_tickets(), 0)
        accepted_at = Ticket.objects.get(pk=accepted_id).accepted_at

        with patch('core.duty_handover.timezone.now', return_value=shift.end):
            self.assertEqual(handover_due_tickets(), 2)
            self.assertEqual(handover_due_tickets(), 0)
        new, working, finished = (Ticket.objects.get(pk=pk) for pk in (new_id, accepted_id, finished_id))
        self.assertEqual((new.assigned_to_id, new.status, new.duty_shift_id), (self.tech.pk, 'NEW', None))
        self.assertEqual((working.assigned_to_id, working.status, working.accepted_at),
                         (self.tech.pk, 'IN_PROGRESS', accepted_at))
        self.assertEqual((finished.assigned_to_id, finished.status), (self.second.pk, 'DONE'))
        event = working.events.get(action='reassigned')
        self.assertIsNone(event.actor_id)
        self.assertTrue(working.delivery_receipts.filter(event=event, recipient=self.worker).exists())
        self.assertTrue(NotificationInbox.objects.filter(user=self.worker, event_type='ticket',
                                                         event_id=event.pk).exists())

    def test_handover_requires_one_eligible_mechanic_and_leaves_manual_assignment(self):
        self.lift.assigned_technician = self.tech
        self.lift.save(update_fields=['assigned_technician'])
        other_lift = Elevator.objects.create(organization=self.org, building=self.lift.building,
                                             assigned_technician=self.second, inventory_number='OPS-2')
        shift = self.shift(assignment_mode='DUTY')
        blocked_id = self.create(second_elevator=other_lift.pk).data['id']
        manual_id = self.create().data['id']
        changed = self.client.post(f'/api/tickets/{manual_id}/assign/',
                                   {'assigned_to':self.tech.pk, 'reason':'Передано вручную'}, format='json')
        self.assertEqual(changed.status_code, 200, changed.data)
        self.assertIsNone(Ticket.objects.get(pk=manual_id).duty_shift_id)

        with patch('core.duty_handover.timezone.now', return_value=shift.end):
            self.assertEqual(handover_due_tickets(), 1)
            self.assertEqual(handover_due_tickets(), 0)
        blocked = Ticket.objects.get(pk=blocked_id)
        self.assertEqual((blocked.assigned_to_id, blocked.status), (self.second.pk, 'IN_PROGRESS'))
        event = blocked.events.get(action='duty_handover_blocked')
        self.assertEqual(set(NotificationInbox.objects.filter(event_type='ticket', event_id=event.pk)
                             .values_list('user_id', flat=True)), {self.owner.pk})
        self.assertEqual(Ticket.objects.get(pk=manual_id).events.filter(action='reassigned').count(), 1)

    def test_early_swap_uses_ended_shift_and_skips_tickets_routed_by_lift(self):
        self.lift.assigned_technician = self.tech
        self.lift.save(update_fields=['assigned_technician'])
        ordinary_id = self.create().data['id']
        shift = self.shift(assignment_mode='DUTY')
        duty_id = self.create().data['id']
        ended = timezone.now()
        DutyShift.objects.filter(pk=shift.pk).update(end=ended)
        DutyShift.objects.create(organization=self.org, technician=self.tech, start=ended,
                                 end=shift.end, assignment_mode='DUTY')
        self.assertEqual(handover_due_tickets(), 1)
        self.assertEqual(Ticket.objects.get(pk=duty_id).assigned_to_id, self.tech.pk)
        self.assertFalse(Ticket.objects.get(pk=ordinary_id).events.filter(action='reassigned').exists())

    def test_manual_assignee_in_regular_mode_is_not_tied_to_current_shift(self):
        self.lift.assigned_technician = self.tech
        self.lift.save(update_fields=['assigned_technician'])
        shift = self.shift(assignment_mode='LIFT')
        response = self.create(assigned_to=self.second.pk)
        self.assertEqual(response.status_code, 201, response.data)
        ticket = Ticket.objects.get(pk=response.data['id'])
        self.assertIsNone(ticket.duty_shift_id)
        with patch('core.duty_handover.timezone.now', return_value=shift.end):
            self.assertEqual(handover_due_tickets(), 0)
        ticket.refresh_from_db()
        self.assertEqual(ticket.assigned_to_id, self.second.pk)

    def test_legacy_assigned_can_be_accepted_after_handover_to_same_mechanic(self):
        self.lift.assigned_technician = self.second
        self.lift.save(update_fields=['assigned_technician'])
        shift = self.shift(assignment_mode='DUTY')
        response = self.create()
        self.assertEqual(response.status_code, 201, response.data)
        ticket = Ticket.objects.get(pk=response.data['id'])
        ticket.status = Ticket.Status.ASSIGNED
        ticket.save(update_fields=['status'])
        with patch('core.duty_handover.timezone.now', return_value=shift.end):
            self.assertEqual(handover_due_tickets(), 1)
        ticket.refresh_from_db()
        self.assertEqual((ticket.assigned_to_id, ticket.status, ticket.duty_shift_id),
                         (self.second.pk, Ticket.Status.NEW, None))
        self.login(self.colleague)
        accepted = self.client.post(f'/api/tickets/{ticket.pk}/accept/', {}, format='json')
        self.assertEqual(accepted.status_code, 200, accepted.data)

    def test_roster_uses_company_calendar_when_utc_date_differs(self):
        self.org.timezone='Asia/Chita';self.org.save(update_fields=['timezone'])
        instant=datetime(2026,12,4,22,30,tzinfo=utc.utc)
        shift=self.shift(start=instant-timedelta(hours=1),end=instant+timedelta(hours=1),assignment_mode='DUTY')
        self.assertNotEqual(shift.start.date(),shift.start.astimezone(ZoneInfo(self.org.timezone)).date())
        rows=self.roster(shift)
        row=next(day for day in rows if str(day['date'])=='2026-12-05')
        self.assertEqual(next(s for s in row['shifts'] if s['id']==shift.pk)['assignment_mode'],'DUTY')

    def test_regular_mode_end_boundary_and_existing_tickets_are_unchanged(self):
        self.lift.assigned_technician=self.tech;self.lift.save()
        shift=self.shift()
        first=self.create();self.assertEqual(first.data['assigned_to'],self.tech.pk)
        result=self.setting(shift,'DUTY');self.assertEqual(result.status_code,200,result.data)
        self.assertEqual(Ticket.objects.get(pk=first.data['id']).assigned_to_id,self.tech.pk)
        self.assertEqual(self.create().data['assigned_to'],self.second.pk)
        with patch('core.ticket_flow.timezone.now',return_value=shift.end):
            self.assertEqual(self.create().data['assigned_to'],self.tech.pk)
        shift.refresh_from_db()
        self.assertEqual(self.setting(shift,'LIFT').status_code,200)
        self.assertEqual(self.create().data['assigned_to'],self.tech.pk)

    def test_permissions_tenant_stale_completed_invalid_and_revocation(self):
        shift=self.shift()
        self.login(self.worker);self.assertEqual(self.setting(shift,'DUTY').status_code,403)
        self.login(self.owner,self.other);self.assertEqual(self.setting(shift,'DUTY').status_code,404)
        self.login(self.owner)
        self.assertEqual(self.setting(shift,'wrong').status_code,400)
        self.assertEqual(self.setting(shift,'DUTY').status_code,200)
        self.assertEqual(self.setting(shift,'LIFT').status_code,409)
        self.assertTrue(AuditEvent.objects.filter(action='duty.assignment').exists())
        DutyShift.objects.filter(pk=shift.pk).update(end=timezone.now()-timedelta(seconds=1))
        shift.refresh_from_db();self.assertEqual(self.setting(shift,'LIFT').status_code,400)
        Membership.objects.filter(user=self.owner,organization=self.org).update(active=False)
        self.assertEqual(self.setting(shift,'DUTY').status_code,403)

    def test_pending_handover_preserves_mode_and_routes_only_future_tickets(self):
        self.lift.assigned_technician=self.second;self.lift.save()
        shift=self.shift()
        self.login(self.colleague)
        pending=self.client.post(f'/api/duty/{shift.pk}/swap/',{'technician':self.tech.pk,'reason':'Нужна подмена'},format='json')
        self.assertEqual(pending.status_code,201,pending.data)
        self.login(self.owner)
        self.assertEqual(self.setting(shift,'DUTY').status_code,200)
        old=self.create();self.assertEqual(old.data['assigned_to'],self.second.pk)
        self.login(self.worker)
        response=self.client.post(f'/api/duty-swaps/{pending.data["id"]}/accept/',{},format='json')
        self.assertEqual(response.status_code,200,response.data)
        replacement=DutyShift.objects.exclude(pk=shift.pk).get(organization=self.org)
        self.assertEqual(replacement.assignment_mode,'DUTY')
        self.login(self.owner)
        self.assertEqual(self.create().data['assigned_to'],self.tech.pk)
        self.assertEqual(Ticket.objects.get(pk=old.data['id']).assigned_to_id,self.second.pk)

    def test_ineligible_duty_fails_without_silent_fallback(self):
        self.shift(assignment_mode='DUTY')
        Membership.objects.filter(user=self.colleague,organization=self.org).update(active=False)
        self.assertEqual(self.create().status_code,400)
        self.assertEqual(Ticket.objects.count(),0)

    def test_offline_replay_uses_same_routing_and_is_idempotent(self):
        import uuid
        self.shift(assignment_mode='DUTY')
        op={'id':str(uuid.uuid4()),'type':'create','occurred_at':timezone.now().isoformat(),'body':{
            'building':self.lift.building_id,'elevator':self.lift.pk,'title':'Офлайн заявка','description':'Проверить двери'}}
        result=self.client.post('/api/mobile/sync/',op,format='json');self.assertEqual(result.status_code,201,result.data)
        self.assertEqual(result.data['ticket']['assigned_to'],self.second.pk)
        replay=self.client.post('/api/mobile/sync/',op,format='json');self.assertEqual(replay.status_code,200,replay.data)
        self.assertEqual(replay.data['ticket']['id'],result.data['ticket']['id'])

    def test_repair_marker_permissions_validation_and_entrapment_guard(self):
        result=self.create(assigned_to=self.tech.pk)
        pk=result.data['id']
        url=f'/api/tickets/{pk}/mark-repair/'
        self.login(self.colleague)
        self.assertEqual(self.client.post(url,{'reason':'Требуется ремонт'},format='json').status_code,403)
        self.login(self.owner,self.other)
        self.assertEqual(self.client.post(url,{'reason':'Требуется ремонт'},format='json').status_code,404)
        self.login(self.owner)
        self.assertEqual(self.client.post(url,{'reason':' '},format='json').status_code,400)
        marked=self.client.post(url,{'reason':'Требуется замена платы'},format='json')
        self.assertEqual(marked.status_code,200,marked.data)
        self.assertEqual(marked.data['status'],'NEW')
        urgent=self.create(priority='ENTRAPMENT')
        self.assertEqual(self.client.post(f'/api/tickets/{urgent.data["id"]}/mark-repair/',{'reason':'Обход освобождения'},format='json').status_code,400)

    def test_legacy_republication_preserves_shift_routing(self):
        from datetime import datetime,time
        from zoneinfo import ZoneInfo
        day=timezone.now().date()+timedelta(days=3)
        start=datetime.combine(day,time(9),ZoneInfo(self.org.timezone))
        shift=self.shift(start=start,end=start+timedelta(days=1),assignment_mode='DUTY')
        body={'from':day.isoformat(),'to':day.isoformat(),'time':'09:00','hours':24,'technicians':[self.tech.pk],'replace':True}
        preview=self.client.post('/api/duty/preview/',body,format='json')
        self.assertEqual(preview.status_code,200,preview.data)
        result=self.client.post('/api/duty/apply/',{'token':preview.data['token']},format='json')
        self.assertEqual(result.status_code,200,result.data)
        new=DutyShift.objects.get(organization=self.org,start=start)
        self.assertEqual((new.assignment_mode,new.technician_id),('DUTY',self.tech.pk))

    def enable_calendar(self, **options):
        url='/api/duty/routing/'
        previous=self.client.get(url).data
        result=self.client.put(url,{'previous':previous,'policy':{**previous,'enabled':True,**options}},format='json')
        self.assertEqual(result.status_code,200,result.data)
        return result.data

    def test_calendar_uses_local_work_hours_weekend_and_transfers(self):
        self.org.timezone='Asia/Chita'
        self.org.save(update_fields=['timezone'])
        self.lift.assigned_technician=self.tech
        self.lift.save()
        self.enable_calendar(days_off=['2026-12-11'],working_dates=['2026-12-12'])
        zone=ZoneInfo(self.org.timezone)
        begin=datetime(2026,12,10,tzinfo=zone)
        self.shift(start=begin,end=begin+timedelta(days=5))
        for day,hour,minute,on_duty in [(10,8,59,True),(10,9,0,False),(10,17,59,False),
                                        (10,18,0,True),(11,10,0,True),(12,10,0,False),(13,10,0,True)]:
            instant=datetime(2026,12,day,hour,minute,tzinfo=zone).astimezone(utc.utc)
            with self.subTest(instant=instant),patch('core.ticket_flow.timezone.now',return_value=instant):
                profile=self.client.get('/api/me/').data
                self.assertEqual(profile['ticket_routing']['available'],on_duty)
                result=self.create()
                self.assertEqual(result.status_code,201,result.data)
                self.assertEqual(result.data['assigned_to'],self.second.pk if on_duty else self.tech.pk)

    def test_missing_calendar_shift_and_manual_assignment(self):
        self.enable_calendar(weekends=list(range(7)))
        self.lift.assigned_technician=self.tech
        self.lift.save()
        self.assertIsNone(self.create().data['assigned_to'])
        self.assertIsNone(self.create(priority='ENTRAPMENT').data['assigned_to'])
        self.assertEqual(self.create(assigned_to=self.tech.pk).data['assigned_to'],self.tech.pk)

    def test_calendar_permissions_conflicts_and_roster_settings_preservation(self):
        url='/api/duty/routing/'
        before=self.client.get(url).data
        active=self.enable_calendar()
        res=self.client.put(url,{'previous':before,'policy':before},format='json')
        self.assertEqual(res.status_code,409)
        roster_url='/api/duty/roster-settings/'
        config=self.client.get(roster_url).data
        self.assertEqual(self.client.put(roster_url,{'previous':config,'config':config},format='json').status_code,200)
        self.assertEqual(self.client.get(url).data,active)
        self.login(self.owner,self.other)
        self.assertFalse(self.client.get(url).data['enabled'])
        self.login(self.worker)
        self.assertEqual(self.client.put(url,{'previous':active,'policy':before},format='json').status_code,403)

    def test_only_blocked_entrapment_enqueues_an_urgent_push_and_retries_once(self):
        from .models import PlanningPushDelivery, PushSubscription
        from .planning_push import allowed
        PushSubscription.objects.create(organization=self.org, user=self.owner,
            endpoint='https://fcm.googleapis.com/fcm/send/handover-test', p256dh='key', auth='secret')
        shift = self.shift(assignment_mode='DUTY')
        blocked_id = self.create(priority='ENTRAPMENT', elevator=None).data['id']
        ordinary_id = self.create(elevator=None).data['id']
        self.lift.assigned_technician = self.tech
        self.lift.save(update_fields=['assigned_technician'])
        normal_alarm = self.create(priority='ENTRAPMENT').data['id']
        with patch('core.duty_handover.timezone.now', return_value=shift.end):
            self.assertEqual(handover_due_tickets(), 3)
            self.assertEqual(handover_due_tickets(), 0)
        blocked = Ticket.objects.get(pk=blocked_id)
        self.assertEqual((blocked.status, blocked.priority, blocked.assigned_to_id),
                         ('NEW', 'ENTRAPMENT', self.second.id))
        self.assertFalse(blocked.events.filter(action='entrapment_acknowledged').exists())
        self.assertEqual(blocked.events.filter(action='duty_handover_blocked').count(), 1)
        urgent = NotificationInbox.objects.get(kind='duty_handover_blocked', target_id=blocked_id, user=self.owner)
        self.assertTrue(urgent.is_entrapment and urgent.commissioning_push_after)
        self.assertTrue(allowed(urgent, shift.end))
        self.assertEqual(PlanningPushDelivery.objects.filter(notification=urgent).count(), 1)
        self.assertFalse(PlanningPushDelivery.objects.filter(notification__kind='duty_handover_blocked',
                                                              notification__target_id=ordinary_id).exists())
        self.assertTrue(NotificationInbox.objects.filter(kind='duty_handover_blocked', target_id=ordinary_id).exists())
        self.assertFalse(NotificationInbox.objects.filter(kind='duty_handover_blocked', target_id=normal_alarm).exists())
        self.assertEqual(Ticket.objects.get(pk=normal_alarm).assigned_to_id, self.tech.id)
        Ticket.objects.filter(pk=blocked.pk).update(priority='NORMAL')
        self.assertFalse(allowed(urgent, shift.end))

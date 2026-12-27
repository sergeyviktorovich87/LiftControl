from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from django.test import TestCase
from . import tests_duty_routing as fixture
from .models import DutyShift, NotificationInbox, NotificationPreference, PlanningPushDelivery, AuditEvent, PushSubscription
from .duty_shift_reminders import process_reminders, TARGET
from .planning_push import deliver

class DutyShiftReminderTests(TestCase):
    login = fixture.DutyRoutingTests.login
    def setUp(self):
        fixture.DutyRoutingTests.setUp(self)
        self.org.timezone = 'Asia/Yakutsk'
        self.org.save(update_fields=['timezone'])
        self.at = datetime(2026,12,26,0,0,tzinfo=timezone.utc) # Saturday
        self.shift = DutyShift.objects.create(organization=self.org, technician=self.second,
            start=self.at-timedelta(hours=1), end=self.at+timedelta(days=1), updated_at=self.at)
        DutyShift.objects.filter(pk=self.shift.pk).update(updated_at=self.at-timedelta(hours=1))
        self.shift.refresh_from_db()
    def run_at(self, at):
        with patch('django.utils.timezone.now',return_value=at):
            return process_reminders(at)
    def row(self):
        return NotificationInbox.objects.get(event_type=TARGET)
    def content(self, at, item=None):
        with patch('django.utils.timezone.now',return_value=at):
            return self.client.get(f'/api/push/inbox/{(item or self.row()).pk}/?organization={self.org.pk}')
    def ack(self, at, context):
        with patch('django.utils.timezone.now',return_value=at):
            return self.client.post(f'/api/duty/{self.shift.pk}/acknowledge/',{'push_context':context},format='json')

    def test_weekend_boundary_one_and_accept_same_shift(self):
        self.assertEqual(self.run_at(self.at-timedelta(seconds=1)),0)
        self.assertEqual(self.run_at(self.at+timedelta(minutes=4)),1)
        self.assertEqual(self.run_at(self.at+timedelta(minutes=5)),0)
        self.assertEqual(self.row().user_id,self.colleague.pk)
        self.login(self.colleague)
        res=self.content(self.at+timedelta(minutes=6))
        self.assertEqual(res.status_code,200,res.data)
        self.assertEqual(res.data['url'],f'/?organization={self.org.pk}#duty')
        ctx=res.data['duty_context']
        for n in (10,30):
            res=self.ack(self.at+timedelta(minutes=n),ctx)
            self.assertEqual(res.status_code,200,res.data)
        self.shift.refresh_from_db()
        self.assertEqual(self.shift.acknowledged_at,self.at+timedelta(minutes=10))
        self.assertEqual(AuditEvent.objects.filter(action='duty.shift_taken',object_id=str(self.shift.pk)).count(),1)
        self.assertEqual(self.content(self.at+timedelta(minutes=11)).status_code,404)

    def test_disabled_preferences_and_acknowledged_shift(self):
        pref=NotificationPreference.objects.create(organization=self.org,user=self.colleague,updates=False)
        self.assertEqual(self.run_at(self.at),0)
        pref.updates=True
        pref.save(update_fields=['updates'])
        DutyShift.objects.filter(pk=self.shift.pk).update(acknowledged_at=self.at)
        self.assertEqual(self.run_at(self.at),0)

    def test_wrong_recipient_and_stale_shift(self):
        self.assertEqual(self.run_at(self.at),1)
        self.login(self.colleague)
        ctx=self.content(self.at).data['duty_context']
        self.login(self.worker)
        self.assertEqual(self.content(self.at).status_code,404)
        self.assertIn(self.ack(self.at,ctx).status_code,(403,404))
        self.login(self.colleague)
        DutyShift.objects.filter(pk=self.shift.pk).update(updated_at=self.at+timedelta(seconds=1))
        self.assertIn(self.ack(self.at+timedelta(minutes=2),ctx).status_code,(400,403))
        self.assertEqual(self.content(self.at+timedelta(minutes=2)).status_code,404)
        self.shift.refresh_from_db()
        self.assertIsNone(self.shift.acknowledged_at)

    def test_no_upcoming_and_no_late_queue(self):
        DutyShift.objects.filter(pk=self.shift.pk).update(start=self.at+timedelta(hours=1))
        self.assertEqual(self.run_at(self.at),0)
        DutyShift.objects.filter(pk=self.shift.pk).update(start=self.at)
        self.assertEqual(self.run_at(self.at+timedelta(minutes=15)),0)

    def test_delivery_ttl_and_reassignment_suppression(self):
        from .models import PushSubscription
        sub=PushSubscription.objects.create(organization=self.org,user=self.colleague,
            endpoint='https://fcm.googleapis.com/fcm/send/shift-reminder',p256dh='test',auth='test')
        self.assertEqual(self.run_at(self.at),1)
        row=PlanningPushDelivery.objects.get(notification=self.row(),subscription=sub)
        with patch('django.utils.timezone.now',return_value=self.at+timedelta(minutes=14,seconds=58)),patch('core.planning_push.send',return_value='SENT') as send:
            self.assertEqual(deliver(row,{}),'SENT')
            self.assertEqual(send.call_args.kwargs,{'ttl':2,'urgent':False,'minimum_ttl':1})
            self.assertEqual(send.call_args.args[1]['target'],'duty-shift-reminder')
        with patch('django.utils.timezone.now',return_value=self.at+timedelta(minutes=15)),patch('core.planning_push.send') as send:
            self.assertEqual(deliver(row,{}),'DISABLED')
            send.assert_not_called()
        DutyShift.objects.filter(pk=self.shift.pk).update(technician=self.tech)
        with patch('django.utils.timezone.now',return_value=self.at+timedelta(minutes=1)),patch('core.planning_push.send') as send:
            self.assertEqual(deliver(row,{}),'DISABLED')
            send.assert_not_called()

    def test_same_user_other_organization_timezone_independent(self):
        from .models import Membership, Organization, Technician
        company=Organization.objects.create(name='Иная',timezone='Asia/Vladivostok')
        tech=Technician.objects.create(organization=company,full_name='Иной механик')
        Membership.objects.create(organization=company,user=self.colleague,technician=tech,role='MECHANIC')
        shift=DutyShift.objects.create(organization=company,technician=tech,start=self.at-timedelta(hours=2),end=self.at+timedelta(hours=1))
        DutyShift.objects.filter(pk=shift.pk).update(updated_at=self.at-timedelta(hours=2))
        self.assertEqual(self.run_at(self.at-timedelta(hours=1)+timedelta(minutes=3)),1)
        self.assertEqual(self.run_at(self.at),1)
        self.assertEqual(self.run_at(self.at+timedelta(minutes=2)),0)
        rows=NotificationInbox.objects.filter(event_type=TARGET,user=self.colleague)
        self.assertEqual(rows.values('event_id').distinct().count(),2)
        foreign=rows.get(organization=company)
        self.login(self.colleague,organization=self.org)
        self.assertEqual(self.content(self.at,foreign).status_code,404)

    def test_logged_out_action_and_expired_day(self):
        self.assertEqual(self.run_at(self.at),1)
        self.login(self.colleague)
        ctx=self.content(self.at).data['duty_context']
        self.client.force_authenticate(user=None)
        self.assertIn(self.ack(self.at,ctx).status_code,(401,403))
        self.login(self.colleague)
        self.assertIn(self.ack(self.at+timedelta(days=1),ctx).status_code,(400,403,404))
        self.shift.refresh_from_db()
        self.assertIsNone(self.shift.acknowledged_at)

    def test_assignment_mode_changes_during_window(self):
        sub=PushSubscription.objects.create(organization=self.org,user=self.colleague,
            endpoint='https://fcm.googleapis.com/fcm/send/shift-reminder-route-change',p256dh='test',auth='test')
        self.assertEqual(self.run_at(self.at),1)
        item=self.row()
        self.login(self.colleague)
        original=self.content(self.at,item)
        self.assertEqual(original.status_code,200)
        old_ctx=original.data['duty_context']
        self.login(self.owner)
        with patch('django.utils.timezone.now',return_value=self.at+timedelta(minutes=1)):
            res=self.client.post(f'/api/duty/{self.shift.pk}/assignment/',{'assignment_mode':'DUTY','expected_updated_at':self.shift.updated_at.isoformat()},format='json')
        self.assertEqual(res.status_code,200,res.data)
        self.shift.refresh_from_db()
        self.assertEqual(self.shift.assignment_mode,'DUTY')
        self.assertEqual(self.run_at(self.at+timedelta(minutes=2)),0)
        self.assertEqual(NotificationInbox.objects.filter(event_type=TARGET).count(),1)
        self.login(self.colleague)
        self.assertIn(self.ack(self.at+timedelta(minutes=2),old_ctx).status_code,(400,403))
        fresh=self.content(self.at+timedelta(minutes=2),item)
        self.assertEqual(fresh.status_code,200,fresh.data)
        row=PlanningPushDelivery.objects.get(notification=item,subscription=sub)
        with patch('django.utils.timezone.now',return_value=self.at+timedelta(minutes=3)),patch('core.planning_push.send',return_value='SENT') as send:
            self.assertEqual(deliver(row,{}),'SENT')
            send.assert_called_once()
        self.assertEqual(self.ack(self.at+timedelta(minutes=4),fresh.data['duty_context']).status_code,200)
        self.assertEqual(self.run_at(self.at+timedelta(minutes=5)),0)
        self.assertEqual(self.run_at(self.at+timedelta(minutes=15)),0)

    def route_at(self, minutes, mode):
        self.login(self.owner)
        self.shift.refresh_from_db()
        with patch('django.utils.timezone.now',return_value=self.at+timedelta(minutes=minutes)):
            res=self.client.post(f'/api/duty/{self.shift.pk}/assignment/',{'assignment_mode':mode,'expected_updated_at':self.shift.updated_at.isoformat()},format='json')
        self.assertEqual(res.status_code,200,res.data)
        self.shift.refresh_from_db()

    def test_two_revisions_and_unrecorded_change_are_distinguished(self):
        self.assertEqual(self.run_at(self.at),1)
        item=self.row()
        self.route_at(1,'DUTY')
        self.route_at(2,'LIFT')
        self.login(self.colleague)
        now=self.at+timedelta(minutes=3)
        fresh=self.content(now,item)
        self.assertEqual(fresh.status_code,200,fresh.data)
        self.assertEqual(self.run_at(now),0)
        self.assertEqual(NotificationInbox.objects.filter(event_type=TARGET).count(),1)
        self.assertEqual(AuditEvent.objects.filter(action='duty.assignment').count(),2)
        DutyShift.objects.filter(pk=self.shift.pk).update(updated_at=now+timedelta(seconds=1))
        self.assertEqual(self.content(now+timedelta(minutes=1),item).status_code,404)
        self.assertIn(self.ack(now+timedelta(minutes=1),fresh.data['duty_context']).status_code,(400,403))
        self.shift.refresh_from_db()
        self.assertIsNone(self.shift.acknowledged_at)

    def test_missing_audit_and_wrong_identity_fail_closed(self):
        self.assertEqual(self.run_at(self.at),1)
        item=self.row()
        self.route_at(1,'DUTY')
        event=AuditEvent.objects.get(action='duty.assignment')
        self.login(self.colleague)
        now=self.at+timedelta(minutes=2)
        self.assertEqual(self.content(now,item).status_code,200)
        for details in ({},{**event.details,'shift_identity':[99999,'x','y']},{**event.details,'after_updated_at':'bad'}):
            AuditEvent.objects.filter(pk=event.pk).update(details=details)
            self.assertEqual(self.content(now,item).status_code,404)
        AuditEvent.objects.filter(pk=event.pk).delete()
        self.assertEqual(self.content(now,item).status_code,404)

    def test_routing_revision_does_not_extend_reminder_window(self):
        self.assertEqual(self.run_at(self.at),1)
        item=self.row()
        self.route_at(14,'DUTY')
        self.login(self.colleague)
        self.assertEqual(self.content(self.at+timedelta(minutes=14,seconds=59),item).status_code,200)
        self.assertEqual(self.content(self.at+timedelta(minutes=15),item).status_code,404)
        self.assertEqual(self.run_at(self.at+timedelta(minutes=15)),0)

    def test_returned_identity_does_not_hide_unrecorded_revision(self):
        self.assertEqual(self.run_at(self.at),1)
        item=self.row()
        self.route_at(1,'DUTY')
        DutyShift.objects.filter(pk=self.shift.pk).update(technician=self.tech,updated_at=self.at+timedelta(minutes=2))
        DutyShift.objects.filter(pk=self.shift.pk).update(technician=self.second,updated_at=self.at+timedelta(minutes=3))
        self.route_at(4,'LIFT')
        self.login(self.colleague)
        self.assertEqual(self.content(self.at+timedelta(minutes=5),item).status_code,404)
        self.shift.refresh_from_db()
        self.assertIsNone(self.shift.acknowledged_at)

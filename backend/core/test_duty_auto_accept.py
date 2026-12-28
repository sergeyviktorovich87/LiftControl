from datetime import datetime, timedelta, timezone as utc
from unittest.mock import patch
from django.core.management import call_command
from django.test import TestCase
from . import tests_duty_routing as fixture
from .duty_auto_accept import ACTION, auto_accepted_at, process_auto_acceptance
from .duty_shift_reminders import process_reminders, TARGET
from .models import AuditEvent, DutyShift, Membership, NotificationInbox, NotificationPreference, Technician, Ticket, DutyRoster

class AutomaticDutyAcceptanceTests(TestCase):
    login = fixture.DutyRoutingTests.login
    create = fixture.DutyRoutingTests.create
    def setUp(self):
        fixture.DutyRoutingTests.setUp(self)
        self.org.timezone = 'Asia/Yakutsk'
        self.org.save(update_fields=['timezone'])
        self.at = datetime(2026,12,26,0,0,tzinfo=utc.utc) # Sat, 09:00 local
        self.shift = DutyShift.objects.create(organization=self.org, technician=self.second,
            start=self.at-timedelta(hours=1), end=self.at+timedelta(hours=23))
        DutyShift.objects.filter(pk=self.shift.pk).update(updated_at=self.at-timedelta(hours=1))
        self.shift.refresh_from_db()
    def events(self):
        return AuditEvent.objects.filter(organization=self.org, action=ACTION, object_id=str(self.shift.pk))
    def tick(self, at):
        with patch('django.utils.timezone.now',return_value=at):
            return process_auto_acceptance(at)
    def me(self, at):
        with patch('django.utils.timezone.now',return_value=at):
            r=self.client.get('/api/me/')
        self.assertEqual(r.status_code,200,r.data)
        return r.data['duty_shift']
    def ack(self, at, **body):
        with patch('django.utils.timezone.now',return_value=at):
            return self.client.post(f'/api/duty/{self.shift.pk}/acknowledge/',body,format='json')
    def test_exact_morning_acceptance_is_not_contact_or_emergency_ack(self):
        self.assertEqual(self.tick(self.at-timedelta(seconds=1)),0)
        with patch('django.utils.timezone.now',return_value=self.at):
            alarm=self.create(priority='ENTRAPMENT')
        self.assertEqual(alarm.status_code,201,alarm.data)
        ticket=Ticket.objects.get(pk=alarm.data['id'])
        self.assertEqual(ticket.status,'NEW')
        self.assertEqual(self.tick(self.at),1)
        self.assertEqual(self.tick(self.at+timedelta(minutes=1)),0)
        self.shift.refresh_from_db(); ticket.refresh_from_db()
        self.assertIsNone(self.shift.acknowledged_at)
        self.assertIsNone(self.shift.acknowledged_by)
        self.assertEqual(ticket.status,'NEW'); self.assertIsNone(ticket.accepted_at)
        self.assertFalse(ticket.events.filter(action='entrapment_acknowledged').exists())
        self.assertIsNone(self.events().get().actor_id)
        self.assertFalse(AuditEvent.objects.filter(action='duty.shift_taken',object_id=str(self.shift.pk)).exists())
        self.login(self.colleague)
        status=self.me(self.at+timedelta(minutes=1))
        self.assertEqual(status['auto_accepted_at'],self.at)
        self.assertIsNone(status['acknowledged_at'])
        # Reminder still awaits the mechanic's real confirmation.
        with patch('django.utils.timezone.now',return_value=self.at+timedelta(minutes=1)):
            self.assertEqual(process_reminders(),1)
        item=NotificationInbox.objects.get(event_type=TARGET,organization=self.org)
        with patch('django.utils.timezone.now',return_value=self.at+timedelta(minutes=2)):
            push=self.client.get(f'/api/push/inbox/{item.pk}/?organization={self.org.pk}')
        self.assertEqual(push.status_code,200,push.data)
        r=self.ack(self.at+timedelta(minutes=3),push_context=push.data['duty_context'])
        self.assertEqual(r.status_code,200,r.data)
        self.assertEqual(r.data['auto_accepted_at'],self.at)
        self.shift.refresh_from_db(); self.assertEqual(self.shift.acknowledged_at,self.at+timedelta(minutes=3))
        self.assertEqual(self.shift.acknowledged_by,self.colleague)
        self.assertEqual(self.events().count(),1)
        self.assertTrue(AuditEvent.objects.filter(action='duty.shift_taken',object_id=str(self.shift.pk),actor=self.colleague).exists())
    def test_manual_before_nine_stays_manual(self):
        self.login(self.colleague)
        early=self.at-timedelta(minutes=10)
        r=self.ack(early); self.assertEqual(r.status_code,200,r.data)
        self.assertIsNone(r.data['auto_accepted_at'])
        self.assertEqual(self.tick(self.at),0)
        self.assertFalse(self.events().exists())
        self.assertEqual(self.me(self.at)['acknowledged_at'],early)
    def test_manual_after_nine_before_worker_keeps_auto_origin(self):
        self.login(self.colleague)
        near=self.at+timedelta(seconds=30)
        r=self.ack(near); self.assertEqual(r.status_code,200,r.data)
        self.assertEqual(r.data['auto_accepted_at'],near)
        self.assertEqual(r.data['acknowledged_at'],near)
        self.assertEqual(self.tick(near),0); self.assertEqual(self.events().count(),1)
    def test_worker_without_push_provider_and_preferences_off(self):
        NotificationPreference.objects.create(organization=self.org,user=self.colleague,updates=False)
        with patch('django.utils.timezone.now',return_value=self.at),patch('core.management.commands.run_inspection_reminders.handover_due_tickets',return_value=0),patch('core.management.commands.run_inspection_reminders.enqueue_due_inspections',return_value=0),patch('core.management.commands.run_inspection_reminders.enqueue_due_receipt_warnings',return_value=0),patch('core.push_notifications.push_config',side_effect=AssertionError('No push provider needed')),patch('core.native_push.enabled',side_effect=AssertionError('No push provider needed')):
            call_command('run_inspection_reminders',once=True)
        self.assertEqual(self.events().count(),1)
        self.shift.refresh_from_db(); self.assertIsNone(self.shift.acknowledged_at)
    def test_no_past_future_late_overlap_or_ineligible_acceptance(self):
        original=self.shift.start
        for start,end,at in (
            (self.at-timedelta(days=1),self.at+timedelta(hours=1),self.at),
            (self.at-timedelta(hours=2),self.at-timedelta(seconds=1),self.at),
            (self.at+timedelta(seconds=1),self.at+timedelta(hours=1),self.at),
            (original,self.shift.end,self.at+timedelta(minutes=15)),
        ):
            DutyShift.objects.filter(pk=self.shift.pk).update(start=start,end=end)
            self.assertEqual(self.tick(at),0)
        DutyShift.objects.filter(pk=self.shift.pk).update(start=original,end=self.shift.end)
        conflict=DutyShift.objects.create(organization=self.org,technician=self.tech,start=original,end=self.shift.end)
        self.assertEqual(self.tick(self.at),0); conflict.delete()
        DutyRoster.objects.update_or_create(organization=self.org, defaults={'config':{'cycles':[],'periods':[{'type':'leave','worker':self.second.pk,'from':'2026-12-26','to':'2026-12-26'}]}})
        self.assertEqual(self.tick(self.at),0)
        DutyRoster.objects.filter(organization=self.org).delete()
        Membership.objects.filter(organization=self.org,user=self.colleague).update(active=False)
        self.assertEqual(self.tick(self.at),0)
        self.assertFalse(self.events().exists())
    def test_foreign_and_wrong_technician_cannot_confirm_and_timezones_independent(self):
        self.other.timezone='Asia/Vladivostok'; self.other.save(update_fields=['timezone'])
        Membership.objects.create(organization=self.other,user=self.colleague,technician=self.foreign,role='MECHANIC')
        second=DutyShift.objects.create(organization=self.other,technician=self.foreign,start=self.at-timedelta(hours=2),end=self.at+timedelta(hours=20))
        self.assertEqual(self.tick(self.at-timedelta(hours=1)),1)
        self.assertFalse(self.events().exists()); self.assertEqual(self.tick(self.at),1)
        self.login(self.worker); self.assertEqual(self.ack(self.at).status_code,403)
        self.login(self.colleague,self.other); self.assertIn(self.ack(self.at).status_code,(403,404))
        status=self.me(self.at)
        self.assertEqual(status['id'],second.pk)
        self.assertEqual(status['auto_accepted_at'],self.at-timedelta(hours=1))
        self.shift.refresh_from_db(); self.assertIsNone(self.shift.acknowledged_at)
    def test_worker_resamples_after_lock_beyond_window(self):
        from itertools import chain, repeat
        late=self.at+timedelta(minutes=15)
        with patch('core.duty_auto_accept.timezone.now',side_effect=chain([self.at],repeat(late))):
            self.assertEqual(process_auto_acceptance(),0)
        self.assertFalse(self.events().exists())
        self.shift.refresh_from_db(); self.assertIsNone(self.shift.acknowledged_at)
    def test_historical_marker_survives_end_change_but_not_identity_change(self):
        self.assertEqual(self.tick(self.at),1)
        DutyShift.objects.filter(pk=self.shift.pk).update(end=self.at+timedelta(hours=1))
        self.shift.refresh_from_db()
        with patch('django.utils.timezone.now',return_value=self.at+timedelta(hours=2)):
            self.assertEqual(auto_accepted_at(self.shift),self.at)
            DutyShift.objects.filter(pk=self.shift.pk).update(technician=self.tech)
            self.shift.refresh_from_db(); self.assertIsNone(auto_accepted_at(self.shift))
    def test_approved_absence_blocks_automatic_acceptance(self):
        from uuid import uuid4
        from .models import VacationRequest
        from zoneinfo import ZoneInfo
        day=self.at.astimezone(ZoneInfo(self.org.timezone)).date()
        vacation=VacationRequest.objects.create(organization=self.org,employee=self.colleague,
            technician=self.second,employee_name='Участник',start=day,end=day,status='APPROVED',operation_id=uuid4())
        self.assertEqual(self.tick(self.at),0)
        self.assertFalse(self.events().exists())
        vacation.status='CANCELLED'; vacation.save(update_fields=['status'])
        self.assertEqual(self.tick(self.at+timedelta(minutes=1)),1)
    def test_routing_revision_does_not_change_auto_origin(self):
        self.assertEqual(self.tick(self.at),1)
        self.login(self.owner); self.shift.refresh_from_db()
        with patch('django.utils.timezone.now',return_value=self.at+timedelta(minutes=1)):
            r=self.client.post(f'/api/duty/{self.shift.pk}/assignment/',{'assignment_mode':'DUTY','expected_updated_at':self.shift.updated_at.isoformat()},format='json')
        self.assertEqual(r.status_code,200,r.data)
        self.assertEqual(r.data['auto_accepted_at'],self.at)
        self.assertEqual(self.tick(self.at+timedelta(minutes=2)),0)
        self.assertEqual(self.me(self.at+timedelta(minutes=2))['assignment_mode'],'DUTY')
        self.assertEqual(self.events().count(),1)

from threading import Barrier, Thread
from unittest import skipUnless
from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection, connections
from django.test import TransactionTestCase
from rest_framework.test import APIClient
from .models import Organization

@skipUnless(connection.vendor == 'postgresql', 'Requires PostgreSQL row locks')
class AutomaticDutyRaceTests(TransactionTestCase):
    def test_worker_and_real_acknowledgement_race_once(self):
        company=Organization.objects.create(name='Race duty',timezone='Asia/Yakutsk')
        mechanic=get_user_model().objects.create_user(username='race-auto-duty')
        tech=Technician.objects.create(organization=company,full_name='Участник')
        Membership.objects.create(organization=company,user=mechanic,technician=tech,role='MECHANIC')
        at=datetime(2026,12,26,0,0,tzinfo=utc.utc)
        shift=DutyShift.objects.create(organization=company,technician=tech,start=at,end=at+timedelta(days=1))
        barrier=Barrier(2); results={}; errors=[]
        def attempt(name):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                if name=='worker': results[name]=process_auto_acceptance(at)
                else:
                    client=APIClient(); client.force_authenticate(user=get_user_model().objects.get(pk=mechanic.pk))
                    result=client.post(f'/api/duty/{shift.pk}/acknowledge/',{},format='json',HTTP_X_ORGANIZATION_ID=str(company.pk))
                    results[name]=result.status_code
            except Exception as exc: errors.append(exc)
            finally: connections.close_all()
        worker=Thread(target=attempt,args=('worker',)); manual=Thread(target=attempt,args=('manual',))
        with patch('django.utils.timezone.now',return_value=at):
            worker.start(); manual.start(); worker.join(15); manual.join(15)
        self.assertFalse(worker.is_alive() or manual.is_alive()); self.assertFalse(errors,errors)
        self.assertIn(results['worker'],(0,1)); self.assertEqual(results['manual'],200)
        self.assertEqual(AuditEvent.objects.filter(organization=company,action=ACTION,object_id=str(shift.pk)).count(),1)
        self.assertEqual(AuditEvent.objects.filter(organization=company,action='duty.shift_taken',object_id=str(shift.pk),actor=mechanic).count(),1)
        shift.refresh_from_db(); self.assertEqual(shift.acknowledged_by,mechanic); self.assertEqual(shift.acknowledged_at,at)

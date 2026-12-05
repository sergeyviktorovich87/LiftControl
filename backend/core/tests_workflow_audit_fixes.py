from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from .tests_duty_completion import DutyCompletionTests
from .tests_duty_routing import DutyRoutingTests
from .models import Ticket, Membership, DutyShift

class WorkflowAudit(TestCase):
    setUp=DutyCompletionTests.setUp
    login=DutyCompletionTests.login
    ticket=DutyCompletionTests.ticket
    duty=DutyCompletionTests.duty
    post=DutyCompletionTests.post
    shift=DutyRoutingTests.shift
    create=DutyRoutingTests.create

    def test_journal_attributes_work_to_actual_performer(self):
        t=self.ticket(priority='ENTRAPMENT')
        self.duty()
        self.assertEqual(self.post(t,'complete',{'work_description':'Освободил людей','people_released':True}).status_code,200)
        self.login(self.owner)
        j=self.client.get(f'/api/maintenance/{self.lift.pk}/journal/')
        self.assertEqual(j.status_code,200,j.data)
        self.assertNotIn(self.tech.full_name,j.data['rows'][0]['performer'])
        self.assertIn(self.second.full_name,j.data['rows'][0]['performer'])
        self.assertEqual(t.events.get(action='completed').actor_id,self.colleague.pk)

    def test_unavailable_duty_still_registers_entrapment_without_assignee(self):
        self.shift(assignment_mode='DUTY')
        Membership.objects.filter(user=self.colleague,organization=self.org).update(active=False)
        result=self.create(priority='ENTRAPMENT')
        self.assertEqual(result.status_code,201,result.data)
        ticket=Ticket.objects.get()
        self.assertIsNone(ticket.assigned_to_id)
        self.assertIn('назначьте',ticket.events.get(action='created').reason)

    def test_open_entrapment_requires_explicit_false_alarm(self):
        t=self.ticket(priority='ENTRAPMENT')
        response=self.post(t,'cancel',{'reason':'Неверное обращение'})
        self.assertEqual(response.status_code,400,response.data)
        t.refresh_from_db()
        self.assertEqual(t.status,'NEW')
        response=self.post(t,'cancel',{'reason':'Неверное обращение','outcome':'false_alarm'})
        self.assertEqual(response.status_code,200,response.data)
        t.refresh_from_db()
        self.assertEqual(t.status,'CANCELED')
        self.assertFalse(t.events.filter(action__in=['completed','type_changed']).exists())

    def test_cancel_cannot_orphan_last_stopping_ticket(self):
        t=self.ticket(priority='NORMAL',status='IN_PROGRESS')
        self.login(self.worker)
        r=self.post(t,'stop',{'reason':'Неисправны двери'}); self.assertEqual(r.status_code,200,r.data)
        self.login(self.owner)
        r=self.post(t,'cancel',{'reason':'Дубль заявки'}); self.assertEqual(r.status_code,400,r.data)
        t.refresh_from_db();self.assertEqual(t.status,'STOPPED')
        self.lift.refresh_from_db(); self.assertIsNotNone(self.lift.stopped_at)

    def test_in_progress_transfers_without_losing_stage(self):
        t=self.ticket(priority='NORMAL',status='IN_PROGRESS')
        r=self.post(t,'assign',{'assigned_to':self.second.pk,'reason':'Передача по смене'})
        self.assertEqual(r.status_code,200,r.data)
        t.refresh_from_db()
        self.assertEqual((t.status,t.assigned_to_id),('IN_PROGRESS',self.second.pk))

    def subscription(self, user, tag):
        from .models import PushSubscription
        return PushSubscription.objects.create(organization=self.org,user=user,
            endpoint='https://fcm.googleapis.com/fcm/send/'+tag,p256dh='abcdefghijklmnop',auth='abcdefghijklmnop')

    def test_logout_never_deletes_other_devices(self):
        self.login(self.worker)
        phone=self.subscription(self.worker,'phone'); desktop=self.subscription(self.worker,'desktop')
        for body in ({},{'push_endpoint':'invalid'}):
            self.assertEqual(self.client.post('/api/logout/',body,format='json').status_code,200)
            self.assertTrue(phone.__class__.objects.filter(pk=phone.pk).exists())
        self.assertEqual(self.client.post('/api/logout/',{'push_endpoint':desktop.endpoint},format='json').status_code,200)
        self.assertTrue(phone.__class__.objects.filter(pk=phone.pk).exists())
        self.assertFalse(desktop.__class__.objects.filter(pk=desktop.pk).exists())

    def test_duty_entrapment_bypasses_quiet_day_and_old_alarm_is_superseded(self):
        from unittest.mock import patch
        from zoneinfo import ZoneInfo
        from .models import NotificationPreference, PushDelivery
        from .push_notifications import deliver_one
        self.shift(assignment_mode='DUTY')
        sub=self.subscription(self.colleague,'duty-phone')
        NotificationPreference.objects.create(organization=self.org,user=self.colleague,
            muted_weekdays=[timezone.now().astimezone(ZoneInfo(self.org.timezone)).weekday()])
        result=self.create(priority='ENTRAPMENT')
        self.assertEqual(result.status_code,201,result.data)
        row=PushDelivery.objects.select_related('ticket').get(ticket_id=result.data['id'],subscription=sub)
        with patch('core.webpush_transport.send',return_value='SENT') as send:
            self.assertEqual(deliver_one(row,{}),'SENT');send.assert_called_once()
        ticket=row.ticket
        response=self.post(ticket,'transfer-to-repair',{'people_released':True,'description':''})
        self.assertEqual(response.status_code,200,response.data)
        row.refresh_from_db()
        with patch('core.webpush_transport.send') as send:
            self.assertEqual(deliver_one(row,{}),'SUPERSEDED');send.assert_not_called()

    def test_browser_rotation_at_five_devices_replaces_same_subscription(self):
        from unittest.mock import patch
        self.login(self.worker)
        old=self.subscription(self.worker,'old')
        for i in range(4):
            self.subscription(self.worker,str(i))
        data={'endpoint':'https://fcm.googleapis.com/fcm/send/replacement','previous_endpoint':old.endpoint,
              'keys':{'p256dh':'abcdefghijklmnop','auth':'abcdefghijklmnop'}}
        with patch('core.push_notifications.push_config',return_value={'enabled':True}):
            reply=self.client.post('/api/push/subscription/',data,format='json')
        self.assertEqual(reply.status_code,201,reply.data)
        old.refresh_from_db()
        self.assertEqual(old.endpoint,data['endpoint'])
        self.assertEqual(old.__class__.objects.filter(user=self.worker).count(),5)

    def test_warning_targets_sender_even_outside_assignee_scope(self):
        from .models import NotificationInbox
        from .ticket_delivery import enqueue_due_receipt_warnings
        from .planning_push import allowed
        self.duty()
        result=self.create(assigned_to=self.tech.pk)
        self.assertEqual(result.status_code,201,result.data)
        ticket=Ticket.objects.get(pk=result.data['id'])
        ticket.delivery_receipts.update(warn_after=timezone.now()-timedelta(seconds=1))
        enqueue_due_receipt_warnings()
        row=NotificationInbox.objects.get(event_type='ticket_delivery',target_id=ticket.pk,user=self.colleague)
        self.assertTrue(allowed(row,timezone.now()))

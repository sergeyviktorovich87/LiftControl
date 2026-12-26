from datetime import datetime, timedelta, timezone as utc
from unittest.mock import patch
import uuid
from zoneinfo import ZoneInfo
from django.utils import timezone
from . import tests_field_ops as fixture
from .models import DutyShift, Ticket, Membership, NotificationInbox, PushSubscription, PushDelivery, NativePushDelivery, TicketDeliveryReceipt, AuditEvent
from .duty_routing import DEFAULT
from .notification_preferences import auto_accepted_creation


class DutyAutoAcceptTests(fixture.TestCase):
    setUp = fixture.FieldOperationsTests.setUp
    login = fixture.FieldOperationsTests.login
    native_device = fixture.FieldOperationsTests.native_device

    def shift(self, now=None, mode='LIFT'):
        now = now or timezone.now()
        return DutyShift.objects.create(organization=self.org, technician=self.second,
            start=now-timedelta(hours=1), end=now+timedelta(hours=1), assignment_mode=mode)

    def create(self, **kw):
        response = self.client.post('/api/tickets/', {
            'elevator': self.lift.pk, 'title':'Проверить двери', **kw}, format='json')
        self.assertEqual(response.status_code,201,response.data)
        return Ticket.objects.get(pk=response.data['id'])

    def assert_auto(self, ticket):
        self.assertEqual(ticket.status,Ticket.Status.IN_PROGRESS)
        self.assertIsNotNone(ticket.accepted_at)
        event = ticket.events.get(action='created')
        self.assertEqual(event.after,Ticket.Status.IN_PROGRESS)
        self.assertTrue(auto_accepted_creation(event))
        self.assertTrue(AuditEvent.objects.filter(action='ticket.auto_accepted',object_id=str(ticket.pk)).exists())

    def test_self_and_manual_other_and_non_duty(self):
        shift = self.shift()
        self.login(self.colleague)
        own = self.create(assigned_to=self.second.pk)
        self.assert_auto(own)
        self.assertEqual(own.created_by_id,self.colleague.pk)
        other = self.create(assigned_to=self.tech.pk)
        self.assertEqual(other.status,Ticket.Status.NEW)
        self.assertIsNone(other.accepted_at)
        self.login(self.owner)
        manual = self.create(assigned_to=self.second.pk)
        self.assertEqual(manual.status,Ticket.Status.NEW)
        self.login(self.worker)
        result = self.client.post('/api/tickets/', {'elevator':self.lift.pk,'title':'Нет дежурства','assigned_to':self.tech.pk},format='json')
        self.assertEqual(result.status_code,403)
        self.login(self.owner,self.other)
        result = self.client.post('/api/tickets/', {'elevator':self.lift.pk,'title':'Чужой лифт'},format='json')
        self.assertEqual(result.status_code,400)

    def test_calendar_boundaries_and_entrapment(self):
        self.org.timezone='Asia/Yakutsk';self.org.save(update_fields=['timezone'])
        from .models import DutyRoster
        DutyRoster.objects.get_or_create(organization=self.org,defaults={'config':{'routing':{**DEFAULT,'enabled':True}}})
        roster=DutyRoster.objects.get(organization=self.org)
        roster.config={**roster.config,'routing':{**DEFAULT,'enabled':True}}
        roster.save(update_fields=['config'])
        self.lift.assigned_technician=self.tech;self.lift.save(update_fields=['assigned_technician'])
        z=ZoneInfo(self.org.timezone)
        start=datetime(2026,12,24,tzinfo=z)
        DutyShift.objects.create(organization=self.org,technician=self.second,start=start,end=start+timedelta(days=5))
        for day,hour,minute,automatic in [(24,8,59,True),(24,9,0,False),(24,17,59,False),(24,18,0,True),(26,12,0,True)]:
            now=datetime(2026,12,day,hour,minute,tzinfo=z).astimezone(utc.utc)
            with self.subTest(now=now),patch('core.ticket_flow.timezone.now',return_value=now):
                ticket=self.create()
                if automatic:
                    self.assert_auto(ticket)
                    self.assertEqual(ticket.assigned_to_id,self.second.pk)
                    self.assertIsNotNone(ticket.duty_shift_id)
                else:
                    self.assertEqual((ticket.status,ticket.assigned_to_id),(Ticket.Status.NEW,self.tech.pk))
                alarm=self.create(priority='ENTRAPMENT')
                self.assertEqual(alarm.status,Ticket.Status.NEW)
                self.assertIsNone(alarm.accepted_at)
                self.assertFalse(alarm.events.filter(action='entrapment_acknowledged').exists())
                self.assertTrue(alarm.delivery_receipts.filter(recipient=self.colleague,received_at__isnull=True).exists())

    def test_automatic_shift_receipt_and_push_and_offline_retry(self):
        shift=self.shift(mode='DUTY')
        sub=PushSubscription.objects.create(organization=self.org,user=self.colleague,endpoint='https://fcm.googleapis.com/fcm/send/auto',p256dh='key',auth='auth')
        device=self.native_device(self.colleague)
        op={'id':str(uuid.uuid4()),'type':'create','occurred_at':timezone.now().isoformat(),'body':{
            'elevator':self.lift.pk,'title':'Офлайн заявка','priority':'HIGH'}}
        result=self.client.post('/api/mobile/sync/',op,format='json')
        self.assertEqual(result.status_code,201,result.data)
        ticket=Ticket.objects.get(pk=result.data['ticket']['id'])
        self.assert_auto(ticket)
        event=ticket.events.get(action='created')
        repeat=self.client.post('/api/mobile/sync/',op,format='json')
        self.assertEqual(repeat.status_code,200,repeat.data)
        self.assertEqual(repeat.data['ticket']['id'],ticket.pk)
        self.assertEqual(ticket.events.count(),1)
        self.assertEqual(ticket.assigned_to_id,self.second.pk)
        self.assertTrue(NotificationInbox.objects.filter(user=self.colleague,event_type='ticket',event_id=event.pk).exists())
        self.assertTrue(TicketDeliveryReceipt.objects.filter(ticket=ticket,event=event,recipient=self.colleague,received_at__isnull=True).exists())
        from .native_push import stale
        from .self_push import _current_ticket
        from .push_notifications import deliver_one
        from .ticket_delivery import enqueue_due_receipt_warnings, ordinary_delivery_warning_current
        self.assertFalse(stale(NativePushDelivery.objects.get(ticket=ticket,device=device,kind='created')))
        self.assertTrue(_current_ticket(event,timezone.now()))
        with patch('core.webpush_transport.send', return_value='SENT') as send:
            self.assertEqual(deliver_one(PushDelivery.objects.get(ticket=ticket,subscription=sub,kind='created'),{}),'SENT')
            self.assertEqual(send.call_args.args[1]['status'],Ticket.Status.IN_PROGRESS)
        self.login(self.colleague)
        payload=self.client.get(f'/api/push/ticket/{ticket.pk}/',{'recipient':self.colleague.pk,'event':event.pk})
        self.assertEqual(payload.status_code,200,payload.data)
        self.assertFalse(payload.data['can_accept'])
        self.assertIsNone(payload.data['accept_context'])
        self.assertEqual(self.client.post(f'/api/tickets/{ticket.pk}/accept/',{},format='json').status_code,403)
        with patch('core.ticket_delivery.timezone.now',return_value=event.created_at+timedelta(minutes=6)):
            self.assertEqual(enqueue_due_receipt_warnings(),1)
        warning=NotificationInbox.objects.get(event_type='ticket_delivery',event_id=event.pk)
        self.assertTrue(ordinary_delivery_warning_current(warning))

import json
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from . import tests_push_reliability as fixture
from .models import (Membership, Organization, PushDelivery, PushSubscription, Ticket,
                     TicketDeliveryReceipt, Technician, NotificationInbox)
from .push_notifications import deliver_one, register_subscription
from .webpush_health import queue_status, receipt_token


class TicketTrayTests(TestCase):
    setUp = fixture.PushReliabilityTests.setUp
    user = fixture.PushReliabilityTests.user
    ticket = fixture.PushReliabilityTests.ticket

    def capable(self, sub=None):
        sub = sub or self.sub
        sub.ticket_lifecycle = True
        sub.save(update_fields=['ticket_lifecycle'])
        return sub

    def peer(self, name, capable=True):
        user = self.user(name, 'DISPATCHER')
        return PushSubscription.objects.create(organization=self.company, user=user,
            endpoint=f'https://fcm.googleapis.com/fcm/send/{name}', p256dh='test-key', auth='test-auth',
            ticket_lifecycle=capable)

    def attempted(self, ticket, sub=None, state='SENT'):
        row = PushDelivery.objects.get(ticket=ticket, subscription=sub or self.sub, kind='created')
        row.state, row.attempts = state, 1
        row.save(update_fields=['state','attempts'])
        return row

    def accept(self, ticket):
        worker = APIClient(); worker.force_authenticate(self.worker)
        reply = worker.post(f'/api/tickets/{ticket.pk}/accept/', {}, format='json')
        self.assertEqual(reply.status_code, 200, reply.data)
        ticket.refresh_from_db()
        return worker

    def complete(self, ticket, client=None):
        client = client or self.client
        reply = client.post(f'/api/tickets/{ticket.pk}/complete/', {'work_description':'Ремонт выполнен'}, format='json')
        self.assertEqual(reply.status_code, 200, reply.data)
        ticket.refresh_from_db()

    def hydrate(self, ticket, row, user=None, organization=None):
        client = APIClient(); client.force_authenticate(user or row.subscription.user)
        event = ticket.events.get(action={'tray_accepted':'accepted','tray_completed':'completed','tray_canceled':'canceled','tray_acknowledged':'entrapment_acknowledged'}[row.kind])
        return client.get(f'/api/push/ticket/{ticket.pk}/', {'organization': (organization or self.company).pk,
            'recipient': row.subscription.user_id, 'event':event.pk, 'lifecycle':'1'})

    def test_registration_opt_in_resets_on_legacy_and_key_rotation(self):
        data={'endpoint':self.sub.endpoint,'keys':{'p256dh':'abcdefghijklm','auth':'abcdefghijklmn'}, 'ticket_lifecycle':True}
        with patch('core.push_notifications.push_config',return_value={'enabled':True}):
            self.assertTrue(register_subscription(self.worker,data).ticket_lifecycle)
            self.assertFalse(register_subscription(self.worker,{**data,'ticket_lifecycle':'true'}).ticket_lifecycle)
            self.assertTrue(register_subscription(self.worker,data).ticket_lifecycle)
            legacy={k:v for k,v in data.items() if k!='ticket_lifecycle'}
            self.assertFalse(register_subscription(self.worker,legacy).ticket_lifecycle)
            old=self.sub.endpoint
            rotated={**data,'endpoint':old+'-new','previous_endpoint':old}
            same=register_subscription(self.worker,rotated)
            self.assertEqual(same.pk,self.sub.pk);self.assertTrue(same.ticket_lifecycle)
            self.assertFalse(register_subscription(self.worker,{**rotated,'ticket_lifecycle':False}).ticket_lifecycle)

    def test_accept_only_prior_capable_devices_including_actor_no_pii(self):
        self.capable(); other=self.peer('other'); fresh=self.peer('fresh'); legacy=self.peer('legacy',False)
        ticket=self.ticket(); original=self.attempted(ticket); self.attempted(ticket,other,'PROCESSING')
        self.accept(ticket)
        rows=PushDelivery.objects.filter(ticket=ticket,kind='tray_accepted')
        self.assertCountEqual(rows.values_list('subscription_id',flat=True),[self.sub.pk,other.pk])
        self.assertFalse(rows.filter(subscription=fresh).exists())
        self.assertTrue(PushDelivery.objects.filter(ticket=ticket,subscription=legacy,kind='accepted').exists())
        row=rows.get(subscription=self.sub)
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(row,self.config),'SENT')
            payload=json.loads(transport.call_args.kwargs['data'])
            self.assertEqual(payload['target'],'ticket-tray'); self.assertEqual(payload['tray_ticket_id'],ticket.pk)
            self.assertNotIn('ticket_id',payload); self.assertEqual(payload['lifecycle'],'update')
            self.assertEqual(payload['tag'],f'org-{self.company.pk}-ticket-{ticket.pk}')
            self.assertEqual(payload['event_id'],ticket.events.get(action='accepted').pk)
            self.assertNotIn('Описание',json.dumps(payload,ensure_ascii=False))
            self.assertNotIn('Тестовый адрес',json.dumps(payload,ensure_ascii=False))
            self.assertNotIn('Механик',json.dumps(payload,ensure_ascii=False))
        content=self.hydrate(ticket,row)
        self.assertEqual(content.status_code,200,content.data)
        self.assertEqual(content.data['assigned_to_name'],'Механик')
        self.assertFalse(content.data['can_accept'])
        self.assertEqual(content['Cache-Control'],'private, no-store')
        # Distinct signed claims fail closed across old server rollback and
        # cannot register a maintenance action as an ordinary display receipt.
        from django.core import signing
        from .webpush_health import SALT
        claim=signing.loads(payload['receipt_token'],salt=SALT)
        self.assertEqual(claim[0],'tray')
        for wrong in (receipt_token('ticket',row),receipt_token('tray',original)):
            rejected=APIClient().post('/api/push/received/',{'token':wrong},format='json')
            self.assertEqual(rejected.status_code,400,rejected.data)
        response=APIClient().post('/api/push/received/',{'token':payload['receipt_token']},format='json')
        self.assertEqual(response.status_code,200,response.data)
        row.refresh_from_db(); original.refresh_from_db()
        self.assertEqual(row.state,'SYNCED');self.assertEqual(original.state,'SENT')
        self.assertFalse(TicketDeliveryReceipt.objects.filter(ticket=ticket,received_at__isnull=False).exists())
        self.assertEqual(queue_status(self.worker,self.company)['tray_last_24h']['SYNCED'],1)

    def test_completion_canonical_late_update_becomes_exact_close(self):
        self.capable(); legacy=self.peer('legacy',False); ticket=self.ticket(); self.attempted(ticket)
        worker=self.accept(ticket); update=PushDelivery.objects.get(ticket=ticket,kind='tray_accepted')
        self.complete(ticket,worker)
        close=PushDelivery.objects.get(ticket=ticket,kind='tray_completed')
        self.assertTrue(PushDelivery.objects.filter(ticket=ticket,subscription=legacy,kind='completed').exists())
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(update,self.config),'SUPERSEDED');transport.assert_not_called()
            self.assertEqual(deliver_one(close,self.config),'SENT')
            payload=json.loads(transport.call_args.kwargs['data'])
            self.assertEqual(payload['lifecycle'],'close');self.assertEqual(payload['tag'],f'org-{self.company.pk}-ticket-{ticket.pk}')
        expected={'lifecycle':'close','event_id':ticket.events.get(action='completed').pk,'status':'DONE'}
        self.assertEqual(self.hydrate(ticket,update).data,expected)
        self.assertEqual(self.hydrate(ticket,close).data,expected)
        self.complete(ticket,worker)
        self.assertEqual(PushDelivery.objects.filter(ticket=ticket,kind='tray_completed').count(),1)

    def test_cancel_only_capable_previous_devices_without_inbox_or_legacy(self):
        self.capable(); legacy=self.peer('legacy',False); ticket=self.ticket(); self.attempted(ticket); self.attempted(ticket,legacy)
        before=NotificationInbox.objects.count()
        response=self.client.post(f'/api/tickets/{ticket.pk}/cancel/',{'reason':'Дубликат'},format='json')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(NotificationInbox.objects.count(),before)
        self.assertFalse(PushDelivery.objects.filter(ticket=ticket,kind='canceled').exists())
        close=PushDelivery.objects.get(ticket=ticket,kind='tray_canceled');self.assertEqual(close.subscription,self.sub)
        with patch('pywebpush.webpush') as transport:self.assertEqual(deliver_one(close,self.config),'SENT')
        self.assertEqual(self.hydrate(ticket,close).data['status'],'CANCELED')

    def test_stale_membership_scope_capability_and_receipt(self):
        self.capable(); ticket=self.ticket(); self.attempted(ticket); self.accept(ticket)
        row=PushDelivery.objects.get(ticket=ticket,kind='tray_accepted')
        foreign=Organization.objects.create(name='Чужая организация')
        Membership.objects.create(organization=foreign,user=self.worker,role='DISPATCHER')
        self.assertEqual(self.hydrate(ticket,row,organization=foreign).status_code,404)
        self.assertEqual(self.hydrate(ticket,row,user=self.admin).status_code,403)
        # Corrupt cross-tenant outbox scope never sends even without a stale membership.
        copy=PushDelivery.objects.create(organization=foreign,subscription=self.sub,ticket=ticket,kind='tray_accepted')
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(copy,self.config),'DISABLED');transport.assert_not_called()
            self.sub.ticket_lifecycle=False;self.sub.save(update_fields=['ticket_lifecycle'])
            self.assertEqual(deliver_one(row,self.config),'DISABLED');transport.assert_not_called()
            self.capable();Membership.objects.filter(user=self.worker,organization=self.company).update(active=False)
            self.assertEqual(deliver_one(row,self.config),'DISABLED');transport.assert_not_called()
        self.assertIn(self.hydrate(ticket,row).status_code,(403,404))
        receipt=APIClient().post('/api/push/received/',{'token':receipt_token('tray',row)},format='json')
        self.assertEqual(receipt.status_code,403,receipt.data)

    def test_unacknowledged_alarm_acceptance_never_enqueues_lifecycle(self):
        self.capable()
        result=self.client.post('/api/tickets/',{'elevator':self.lift.pk,'title':'Люди в кабине','priority':'ENTRAPMENT','assigned_to':self.tech.pk},format='json')
        self.assertEqual(result.status_code,201,result.data); ticket=Ticket.objects.get(pk=result.data['id'])
        original=self.attempted(ticket); self.accept(ticket)
        self.assertFalse(PushDelivery.objects.filter(ticket=ticket,kind='tray_accepted').exists())
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(original,self.config),'SENT')
            payload=json.loads(transport.call_args.kwargs['data']);self.assertEqual(payload['priority'],'ENTRAPMENT')
            self.assertNotIn('lifecycle',payload)
        worker=APIClient();worker.force_authenticate(self.worker)
        ticket.refresh_from_db()
        acknowledged=worker.post(f'/api/tickets/{ticket.pk}/acknowledge-entrapment/',
            {'expected_updated_at':ticket.updated_at.isoformat()},format='json')
        self.assertEqual(acknowledged.status_code,200,acknowledged.data)
        tray=PushDelivery.objects.get(ticket=ticket,kind='tray_acknowledged')
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(original,self.config),'SUPERSEDED')
            self.assertEqual(deliver_one(tray,self.config),'SENT')
            payload=json.loads(transport.call_args.kwargs['data']);self.assertEqual(payload['lifecycle'],'update')
            self.assertNotIn('priority',payload)
        content=self.hydrate(ticket,tray);self.assertEqual(content.status_code,200,content.data)
        self.assertFalse(content.data['can_acknowledge_entrapment'])
        self.assertTrue(content.data['entrapment_acknowledged'])
        self.assertEqual(content.data['assigned_to_name'],'Механик')

    def test_ack_before_accept_then_reassignment_invalidates_control(self):
        self.capable()
        result=self.client.post('/api/tickets/',{'elevator':self.lift.pk,'title':'Люди в кабине','priority':'ENTRAPMENT','assigned_to':self.tech.pk},format='json')
        self.assertEqual(result.status_code,201,result.data); ticket=Ticket.objects.get(pk=result.data['id'])
        self.attempted(ticket)
        worker=APIClient();worker.force_authenticate(self.worker)
        ack=worker.post(f'/api/tickets/{ticket.pk}/acknowledge-entrapment/',
            {'expected_updated_at':ticket.updated_at.isoformat()},format='json')
        self.assertEqual(ack.status_code,200,ack.data)
        self.assertFalse(PushDelivery.objects.filter(ticket=ticket,kind='tray_acknowledged').exists())
        self.accept(ticket);row=PushDelivery.objects.get(ticket=ticket,kind='tray_accepted')
        self.assertTrue(self.hydrate(ticket,row).data['entrapment_acknowledged'])
        other=Technician.objects.create(full_name='Другой механик');self.user('other-mechanic','MECHANIC',other)
        result=self.client.post(f'/api/tickets/{ticket.pk}/assign/',{'assigned_to':other.pk,'reason':'Передать вызов другому'},format='json')
        self.assertEqual(result.status_code,200,result.data)
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(row,self.config),'SUPERSEDED');transport.assert_not_called()
            alarm=PushDelivery.objects.get(ticket=ticket,subscription=self.sub,kind='reassigned')
            self.assertEqual(deliver_one(alarm,self.config),'SENT')
            self.assertEqual(json.loads(transport.call_args.kwargs['data'])['priority'],'ENTRAPMENT')
        self.assertEqual(self.hydrate(ticket,row).status_code,404)

    def test_escalation_after_ordinary_acceptance_invalidates_control(self):
        self.capable();ticket=self.ticket();self.attempted(ticket);self.accept(ticket)
        row=PushDelivery.objects.get(ticket=ticket,kind='tray_accepted')
        result=self.client.post(f'/api/tickets/{ticket.pk}/change-type/',{'priority':'ENTRAPMENT','reason':'Поступило сообщение о людях в кабине'},format='json')
        self.assertEqual(result.status_code,200,result.data)
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(row,self.config),'SUPERSEDED');transport.assert_not_called()
            alarm=PushDelivery.objects.get(ticket=ticket,subscription=self.sub,kind='escalated')
            self.assertEqual(deliver_one(alarm,self.config),'SENT')
            self.assertEqual(json.loads(transport.call_args.kwargs['data'])['priority'],'ENTRAPMENT')
        self.assertEqual(self.hydrate(ticket,row).status_code,404)

    def test_old_queued_accepted_update_is_not_displayed_after_capability_upgrade(self):
        peer=self.peer('legacy',False);ticket=self.ticket();self.accept(ticket)
        row=PushDelivery.objects.get(ticket=ticket,subscription=peer,kind='accepted')
        self.capable(peer)
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(row,self.config),'SUPERSEDED');transport.assert_not_called()


from django.test import TransactionTestCase, skipUnlessDBFeature


@skipUnlessDBFeature('has_select_for_update', 'has_select_for_update_skip_locked')
class TicketTrayClaimRaceTests(TransactionTestCase):
    """Real PostgreSQL: worker claim and ticket transition cannot miss each other."""

    def setUp(self):
        from django.contrib.auth import get_user_model
        from .models import Building, Elevator
        self.company=Organization.objects.create(name='Lifecycle race')
        self.tech=Technician.objects.create(organization=self.company,full_name='Race mechanic')
        self.admin=get_user_model().objects.create_user(username='tray-race-admin')
        self.worker=get_user_model().objects.create_user(username='tray-race-worker')
        Membership.objects.create(user=self.admin,organization=self.company,role='ADMIN')
        Membership.objects.create(user=self.worker,organization=self.company,role='MECHANIC',technician=self.tech)
        house=Building.objects.create(organization=self.company,name='Race building',address='Race address')
        lift=Elevator.objects.create(organization=self.company,building=house,factory_number='TRAY-RACE',assigned_technician=self.tech)
        self.sub=PushSubscription.objects.create(organization=self.company,user=self.worker,endpoint='https://fcm.googleapis.com/fcm/send/race-tray',p256dh='test-key',auth='test-auth',ticket_lifecycle=True)
        admin=APIClient();admin.force_authenticate(self.admin)
        r=admin.post('/api/tickets/',{'elevator':lift.pk,'title':'Race'},format='json',HTTP_X_ORGANIZATION_ID=self.company.pk)
        self.assertEqual(r.status_code,201,r.data)
        self.ticket_id=r.data['id']
        self.original_id=PushDelivery.objects.get(ticket_id=self.ticket_id,subscription=self.sub,kind='created').pk

    def _accept(self):
        from django.contrib.auth import get_user_model
        client=APIClient();client.force_authenticate(get_user_model().objects.get(pk=self.worker.pk))
        return client.post(f'/api/tickets/{self.ticket_id}/accept/',{},format='json',HTTP_X_ORGANIZATION_ID=self.company.pk)

    def test_worker_claim_first_is_seen_by_acceptance(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from time import monotonic,sleep
        from django.db import close_old_connections, connection, connections, transaction
        from . import ticket_tray
        claimed=Event();release=Event();entered=Event();pid=[]
        original=ticket_tray.enqueue
        def observe(event):
            if event.action=='accepted': entered.set()
            return original(event)
        def claim():
            close_old_connections()
            try:
                with transaction.atomic():
                    row=PushDelivery.objects.select_for_update().get(pk=self.original_id)
                    row.state='PROCESSING';row.attempts=1;row.save(update_fields=['state','attempts'])
                    claimed.set();assert release.wait(15)
            finally: connections.close_all()
        def accept():
            close_old_connections()
            try:
                connection.ensure_connection();pid.append(connection.connection.info.backend_pid)
                return self._accept()
            finally: connections.close_all()
        with patch('core.ticket_tray.enqueue',side_effect=observe), ThreadPoolExecutor(2) as pool:
            worker=pool.submit(claim)
            try:
                self.assertTrue(claimed.wait(5)); acceptance=pool.submit(accept)
                self.assertTrue(entered.wait(5))
                deadline=monotonic()+5; waiting=False
                while monotonic()<deadline and not acceptance.done():
                    with connection.cursor() as cur:
                        cur.execute('SELECT wait_event_type FROM pg_stat_activity WHERE pid=%s',[pid[0]])
                        entry=cur.fetchone()
                    if entry and entry[0]=='Lock':waiting=True;break
                    sleep(.02)
                self.assertTrue(waiting,'Acceptance did not serialize with the claim lock')
            finally:release.set()
            worker.result(timeout=10);result=acceptance.result(timeout=10)
        self.assertEqual(result.status_code,200,result.data)
        self.assertEqual(PushDelivery.objects.filter(ticket_id=self.ticket_id,subscription=self.sub,kind='tray_accepted').count(),1)

    def test_acceptance_first_locks_unattempted_dispatch_until_state_committed(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from django.db import close_old_connections, connections, transaction
        from . import ticket_tray
        entered=Event();release=Event();original=ticket_tray.enqueue
        def observe(event):
            result=original(event)
            if event.action=='accepted': entered.set();assert release.wait(15)
            return result
        def accept():
            close_old_connections()
            try:return self._accept()
            finally:connections.close_all()
        with patch('core.ticket_tray.enqueue',side_effect=observe), ThreadPoolExecutor(1) as pool:
            acceptance=pool.submit(accept)
            try:
                self.assertTrue(entered.wait(5))
                with transaction.atomic():
                    # Production worker uses SKIP LOCKED for pending claims.
                    ids=list(PushDelivery.objects.select_for_update(skip_locked=True,of=('self',)).filter(pk=self.original_id).values_list('pk',flat=True))
                    self.assertEqual(ids,[])
            finally:release.set()
            result=acceptance.result(timeout=10)
        self.assertEqual(result.status_code,200,result.data)
        self.assertFalse(PushDelivery.objects.filter(ticket_id=self.ticket_id,kind='tray_accepted').exists())
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(PushDelivery.objects.get(pk=self.original_id),{}),'SUPERSEDED')
            transport.assert_not_called()

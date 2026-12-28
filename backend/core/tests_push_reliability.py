import io
import json
import tempfile
from datetime import timedelta
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from .models import Organization,Membership,Technician,Building,Elevator,PushSubscription,PushDelivery,PlanningPushDelivery,Ticket,TicketEvent,NotificationInbox,TicketDeliveryReceipt,ChatMessage,CommissioningMessage,NotificationPreference
from .push_notifications import deliver_one,process_batch
from .webpush_health import receipt_token

class PushReliabilityTests(TestCase):
    def setUp(self):
        self.company=Organization.objects.get(pk=1);self.tech=Technician.objects.create(full_name='Механик');self.admin=self.user('admin','ADMIN');self.worker=self.user('worker','MECHANIC',self.tech)
        home=Building.objects.create(name='Дом',address='Тестовый адрес');self.lift=Elevator.objects.create(building=home,factory_number='PUSH-1',assigned_technician=self.tech)
        self.sub=PushSubscription.objects.create(organization=self.company,user=self.worker,endpoint='https://fcm.googleapis.com/fcm/send/private-endpoint',p256dh='test-key',auth='test-auth')
        self.file=tempfile.NamedTemporaryFile();self.addCleanup(self.file.close);self.config={'enabled':True,'private_file':self.file.name,'public_key':'public-test','subject':'mailto:test@example.com'}
        self.client=APIClient();self.client.force_authenticate(self.admin)
    def user(self,name,role,tech=None):
        user=get_user_model().objects.create_user(username=name,password='long-test-password');Membership.objects.create(user=user,organization=self.company,role=role,technician=tech);return user
    def ticket(self):
        result=self.client.post('/api/tickets/',{'elevator':self.lift.pk,'title':'Проверка','description':'Описание'},format='json');self.assertEqual(result.status_code,201,result.data);return Ticket.objects.get(pk=result.data['id'])
    def test_positive_ticket_delivery_uses_real_event_and_bounded_payload(self):
        ticket=self.ticket();ticket.description='Я'*5000;ticket.save();row=PushDelivery.objects.get(ticket=ticket)
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(row,self.config),'SENT')
        payload=json.loads(transport.call_args.kwargs['data']);self.assertIn('receipt_token',payload);self.assertIn('Тестовый адрес',payload['body']);self.assertLessEqual(len(transport.call_args.kwargs['data'].encode('utf8')),3000);self.assertGreater(transport.call_args.kwargs['ttl'],300)
    def test_web_ticket_content_and_actions_are_scoped_to_recipient_and_event(self):
        ticket = self.ticket()
        description = 'Не закрываются двери. ' * 200 + 'Кабина на третьем этаже.'
        Ticket.objects.filter(pk=ticket.pk).update(description=description)
        event = ticket.events.get(action='created')
        other_event = self.ticket().events.get(action='created')
        other_tech = Technician.objects.create(full_name='Другой механик')
        other_worker = self.user('other-worker', 'MECHANIC', other_tech)
        other_org = Organization.objects.create(name='Другая организация')
        Membership.objects.create(organization=other_org, user=self.worker, role='DISPATCHER')
        url = f'/api/push/ticket/{ticket.pk}/'
        params = {'organization': self.company.pk, 'event': event.pk, 'recipient': self.worker.pk}

        self.client.force_authenticate(self.worker)
        response = self.client.get(url, params)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        self.assertEqual(response.data['address'], 'Тестовый адрес')
        self.assertIn(description, response.data['body'])
        self.assertTrue(response.data['can_accept'])
        self.assertEqual(self.client.get(url, {**params, 'event': other_event.pk}).status_code, 404)
        self.assertEqual(self.client.get(url, {**params, 'organization': other_org.pk}).status_code, 404)

        self.client.force_authenticate(other_worker)
        self.assertEqual(self.client.get(url, params).status_code, 403)
        response = self.client.get(url, {**params, 'recipient': other_worker.pk})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data['can_accept'])

    def test_tray_accept_requires_matching_user_and_current_ticket(self):
        ticket = self.ticket()
        self.client.force_authenticate(self.worker)
        url = f'/api/tickets/{ticket.pk}/accept/'
        context = {'recipient':self.admin.pk,'updated_at':ticket.updated_at.isoformat()}
        self.assertEqual(self.client.post(url,{'push_context':context},format='json').status_code,403)
        context['recipient'] = self.worker.pk
        Ticket.objects.filter(pk=ticket.pk).update(updated_at=ticket.updated_at+timedelta(seconds=1))
        self.assertEqual(self.client.post(url,{'push_context':context},format='json').status_code,400)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status,'NEW')
        context['updated_at'] = ticket.updated_at.isoformat()
        self.assertEqual(self.client.post(url,{'push_context':context},format='json').status_code,200)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status,'IN_PROGRESS')

    def test_real_session_accepts_from_push_after_text_correction_but_checks_location(self):
        ticket = self.ticket()
        event = ticket.events.get(action='created')
        client = APIClient(enforce_csrf_checks=True)
        self.assertTrue(client.login(username='worker', password='long-test-password'))
        params = {'organization': self.company.pk, 'event': event.pk, 'recipient': self.worker.pk}
        content_url = f'/api/push/ticket/{ticket.pk}/'
        shown = client.get(content_url, params, secure=True)
        session = client.get('/api/push/action-session/', {'organization': self.company.pk}, secure=True)
        self.assertEqual(session.data['id'], self.worker.pk)
        self.assertEqual(session['Cache-Control'], 'private, no-store')
        url = f'/api/tickets/{ticket.pk}/accept/'
        context = {'recipient': self.worker.pk, 'ticket_context': shown.data['accept_context']}
        headers = {'HTTP_X_ORGANIZATION_ID': self.company.pk, 'HTTP_ORIGIN': 'https://testserver'}
        self.assertEqual(client.post(url, {'push_context': context}, format='json', secure=True, **headers).status_code, 403)
        headers['HTTP_X_CSRFTOKEN'] = session.data['csrf']

        ticket.floor_hint = '5'
        ticket.save()
        self.assertEqual(client.post(url, {'push_context': context}, format='json', secure=True, **headers).status_code, 400)
        refreshed = client.get(content_url, params, secure=True)
        context['ticket_context'] = refreshed.data['accept_context']
        ticket.description = 'Уточнили описание'
        ticket.save()
        accepted = client.post(url, {'push_context': context}, format='json', secure=True, **headers)
        self.assertEqual(accepted.status_code, 200, accepted.data)
        self.assertEqual(accepted.data['status'], 'IN_PROGRESS')
        self.assertEqual(ticket.events.filter(action='accepted', actor=self.worker).count(), 1)

    def test_poisoned_row_does_not_starve_other_ticket_and_recovers_lease(self):
        first=self.ticket();second=self.ticket();calls=[]
        def send(row,config):
            calls.append(row.ticket_id)
            if row.ticket_id==first.pk:raise RuntimeError('do-not-log-secret-endpoint')
            return 'SENT'
        with patch('core.push_notifications.push_config',return_value=self.config),patch('core.push_notifications.deliver_one',side_effect=send):
            self.assertEqual(process_batch(),2)
        self.assertEqual(len(calls),2);self.assertEqual(PushDelivery.objects.get(ticket=first).state,'PENDING');self.assertEqual(PushDelivery.objects.get(ticket=second).state,'SENT')
        row=PushDelivery.objects.get(ticket=first);row.state='PROCESSING';row.next_attempt_at=timezone.now()-timedelta(seconds=1);row.save()
        with patch('core.push_notifications.push_config',return_value=self.config),patch('core.push_notifications.deliver_one',return_value='SENT'):
            process_batch()
        row.refresh_from_db();self.assertEqual(row.state,'SENT')
    def test_worker_isolates_queues(self):
        module='core.management.commands.run_push_worker.'
        with patch(module+'push_config',return_value={'enabled':True}),patch(module+'enabled',return_value=False),patch(module+'process_batch',side_effect=RuntimeError('secret')),patch(module+'process_planning_batch') as planning,patch(module+'process_native_batch'),patch(module+'process_task_batch') as tasks,patch(module+'process_commissioning_batch'),patch(module+'process_update_batch'):
            output=io.StringIO();errors=io.StringIO();call_command('run_push_worker',once=True,stdout=output,stderr=errors);planning.assert_called_once();tasks.assert_called_once();self.assertIn('channel=tickets',errors.getvalue());self.assertNotIn('secret',errors.getvalue())
    def test_general_chat_has_web_outbox_and_cross_employer_adjuster_receives(self):
        from .notification_inbox import enqueue_team_chat,enqueue_commissioning_chat
        from .planning_push import deliver
        chat=ChatMessage.objects.create(organization=self.company,author=self.admin,body='Сообщение');enqueue_team_chat(chat)
        row=PlanningPushDelivery.objects.get(notification__target_type='chat');self.assertEqual(row.subscription,self.sub)
        with patch('pywebpush.webpush') as send:self.assertEqual(deliver(row,self.config),'SENT')
        self.assertEqual(json.loads(send.call_args.kwargs['data'])['target'],'inbox')
        other=Organization.objects.create(name='Второй работодатель');Membership.objects.create(organization=other,user=self.worker,role='ADJUSTER',can_commissioning=True)
        message=CommissioningMessage.objects.create(organization=other,author=self.admin,text='Сообщение наладки');enqueue_commissioning_chat(message)
        row=PlanningPushDelivery.objects.get(notification__target_type='commissioning_chat');self.assertEqual(row.subscription.organization_id,self.company.pk)
        with patch('pywebpush.webpush'):self.assertEqual(deliver(row,self.config),'SENT')
        Membership.objects.filter(organization=other,user=self.worker).update(active=False)
        with patch('pywebpush.webpush') as send:self.assertEqual(deliver(row,self.config),'DISABLED');send.assert_not_called()
    def test_display_receipt_is_signed_does_not_accept_or_mark_read(self):
        ticket=self.ticket();row=PushDelivery.objects.get(ticket=ticket);token=receipt_token('ticket',row)
        self.client.force_authenticate(None);response=self.client.post('/api/push/received/',{'token':token},format='json');self.assertEqual(response.status_code,200,response.data)
        row.refresh_from_db();ticket.refresh_from_db();self.assertEqual(row.state,'DISPLAYED');self.assertEqual(ticket.status,'NEW')
        receipt=TicketDeliveryReceipt.objects.get(ticket=ticket,recipient=self.worker);self.assertIsNotNone(receipt.received_at);self.assertIsNone(receipt.read_at)
        self.assertEqual(self.client.post('/api/push/received/',{'token':token+'tampered'},format='json').status_code,400)
    def test_stale_account_cannot_test_or_unlink_current_account_push(self):
        self.client.force_authenticate(self.worker)
        endpoint = self.sub.endpoint
        data = {'endpoint': endpoint, 'expected_user': self.admin.pk}
        self.assertEqual(self.client.post('/api/push/test/', data, format='json').status_code, 403)
        self.assertEqual(self.client.delete('/api/push/subscription/', data, format='json').status_code, 403)
        self.assertTrue(PushSubscription.objects.filter(pk=self.sub.pk).exists())
        self.assertFalse(NotificationInbox.objects.filter(event_type='push_test', user=self.worker).exists())
        data['expected_user'] = self.worker.pk
        self.assertEqual(self.client.delete('/api/push/subscription/', data, format='json').status_code, 204)
        self.assertFalse(PushSubscription.objects.filter(pk=self.sub.pk).exists())
        self.assertEqual(self.client.post('/api/push/test/', data, format='json').status_code, 400)

    def test_test_push_traverses_outbox_and_status_hides_capabilities(self):
        self.client.force_authenticate(self.worker)
        PushSubscription.objects.create(organization=self.company,user=self.worker,endpoint='https://fcm.googleapis.com/fcm/send/other-phone',p256dh='key',auth='key')
        result=self.client.post('/api/push/test/',{'endpoint':self.sub.endpoint},format='json');self.assertEqual(result.status_code,202,result.data)
        row=PlanningPushDelivery.objects.get(notification_id=result.data['id']);self.assertEqual(row.state,'PENDING')
        response=self.client.get('/api/push/status/');serialized=json.dumps(response.data);self.assertNotIn('private-endpoint',serialized);self.assertNotIn('test-auth',serialized)
        self.client.force_authenticate(self.admin);self.assertEqual(self.client.get('/api/push/test/'+str(row.notification_id)+'/').status_code,404)
    def test_provider_acceptance_is_not_confirmation_and_sends_are_bounded(self):
        self.ticket();row=PushDelivery.objects.get();row.state='SENT';row.attempts=1;row.next_attempt_at=timezone.now()-timedelta(seconds=1);row.save()
        with patch('core.push_notifications.push_config',return_value=self.config),patch('core.push_notifications.deliver_one',return_value='SENT') as send:
            self.assertEqual(process_batch(),1);send.assert_called_once()
        row.refresh_from_db();self.assertEqual(row.attempts,2);self.assertEqual(row.state,'SENT')
        row.state='DISPLAYED';row.next_attempt_at=timezone.now()-timedelta(seconds=1);row.save()
        with patch('core.push_notifications.push_config',return_value=self.config),patch('core.push_notifications.deliver_one') as send:
            self.assertEqual(process_batch(),0);send.assert_not_called()
    def test_show_receipt_race_cannot_be_overwritten_by_provider_acceptance(self):
        self.ticket();row=PushDelivery.objects.get()
        def send(item,config):PushDelivery.objects.filter(pk=item.pk).update(state='DISPLAYED');return 'SENT'
        with patch('core.push_notifications.push_config',return_value=self.config),patch('core.push_notifications.deliver_one',side_effect=send):process_batch()
        row.refresh_from_db();self.assertEqual(row.state,'DISPLAYED')

    def test_real_browser_session_can_register_and_create_push_event(self):
        self.client.force_authenticate(None)
        self.assertTrue(self.client.login(username='admin',password='long-test-password'))
        with patch('core.push_notifications.push_config',return_value=self.config):
            response=self.client.post('/api/push/subscription/',{'expected_user':self.admin.pk,'endpoint':'https://fcm.googleapis.com/fcm/send/session-device','keys':{'p256dh':'abcdefghijklmnop','auth':'abcdefghijklmnop'}},format='json')
        self.assertEqual(response.status_code,201,response.data)
        import uuid
        response=self.client.post('/api/mobile/sync/',{'id':str(uuid.uuid4()),'type':'create','occurred_at':timezone.now().isoformat(),'body':{'elevator':self.lift.pk,'title':'Browser session event'}},format='json')
        self.assertEqual(response.status_code,201,response.data)
        self.assertTrue(PushDelivery.objects.filter(ticket_id=response.data['ticket']['id']).exists())

    def test_live_revision_is_scoped_content_free_and_requires_membership(self):
        self.client.force_authenticate(self.worker)
        initial=self.client.get('/api/notifications/revision/')
        self.assertEqual(initial.status_code,200)
        mine=NotificationInbox.objects.create(organization=self.company,user=self.worker,event_type='test',event_id=201,kind='created',title='Private text',target_type='chat',target_id=201)
        NotificationInbox.objects.create(organization=self.company,user=self.admin,event_type='test',event_id=202,kind='created',title='Other user',target_type='chat',target_id=202)
        response=self.client.get('/api/notifications/revision/')
        self.assertEqual(response.data,{'revision':str(mine.pk)})
        self.assertIn('no-store',response['Cache-Control'])
        Membership.objects.filter(user=self.worker).update(active=False)
        self.assertEqual(self.client.get('/api/notifications/revision/').status_code,403)

    def test_short_retries_and_display_confirmation_remain_bounded(self):
        from .webpush_transport import retry_delay,confirmation_delay
        self.assertEqual(retry_delay(1).total_seconds(),5)
        self.assertEqual(retry_delay(8).total_seconds(),600)
        self.ticket()
        with patch('core.push_notifications.push_config',return_value=self.config),patch('core.push_notifications.deliver_one',return_value='SENT'):
            process_batch()
        row=PushDelivery.objects.get()
        self.assertLessEqual((row.next_attempt_at-timezone.now()).total_seconds(),30)
        row.state='SENT';row.attempts=3;row.next_attempt_at=timezone.now()-timedelta(seconds=1);row.save()
        with patch('core.push_notifications.push_config',return_value=self.config),patch('core.push_notifications.deliver_one') as send:
            process_batch();send.assert_not_called()

    def test_ordinary_delivery_warning_rechecks_dispatch_and_receipt_before_display(self):
        from .commissioning_push import inbox_push_allowed
        from .models import MobileSession
        from .notification_content import content_token
        from .planning_push import deliver
        from .ticket_delivery import enqueue_due_receipt_warnings
        from .ticket_flow import add_event

        sub = PushSubscription.objects.create(
            organization=self.company, user=self.admin,
            endpoint='https://fcm.googleapis.com/fcm/send/ordinary-warning',
            p256dh='test-key', auth='test-auth',
        )
        now = timezone.now()
        session = MobileSession.objects.create(
            user=self.admin, token_hash='qa-ordinary-warning',
            password_stamp=self.admin.get_session_auth_hash(),
            expires_at=now+timedelta(hours=1),
        )
        for outcome in ('valid', 'reassigned', 'received', 'closed'):
            with self.subTest(outcome=outcome):
                ticket = self.ticket()
                event = ticket.events.get(action='created')
                receipt = TicketDeliveryReceipt.objects.get(event=event)
                TicketDeliveryReceipt.objects.filter(pk=receipt.pk).update(warn_after=now-timedelta(seconds=1))
                self.assertEqual(enqueue_due_receipt_warnings(), 1)
                item = NotificationInbox.objects.get(event_type='ticket_delivery', event_id=event.pk)
                delivery = PlanningPushDelivery.objects.get(notification=item, subscription=sub)
                if outcome == 'reassigned':
                    add_event(ticket, self.admin, 'reassigned')
                elif outcome == 'received':
                    TicketDeliveryReceipt.objects.filter(pk=receipt.pk).update(received_at=timezone.now())
                elif outcome == 'closed':
                    Ticket.objects.filter(pk=ticket.pk).update(status=Ticket.Status.DONE)
                active = outcome == 'valid'
                with self.subTest(path='web send'), patch('core.planning_push.send', return_value='SENT') as send:
                    self.assertEqual(deliver(delivery, self.config), 'SENT' if active else 'DISABLED')
                    self.assertEqual(send.call_count, int(active))
                with self.subTest(path='web hydration'):
                    response = self.client.get(f'/api/push/inbox/{item.pk}/?organization={self.company.pk}')
                    self.assertEqual(response.status_code, 200 if active else 404)
                with self.subTest(path='native send predicate'):
                    self.assertEqual(inbox_push_allowed(item, timezone.now()), active)
                with self.subTest(path='native content endpoint'):
                    token = content_token(session, self.company.pk, 'inbox', item.pk)
                    response = APIClient().post('/api/mobile/push/content/', {'token': token}, format='json')
                    self.assertEqual(response.status_code, 200 if active else 403)
                with self.subTest(path='inbox history retained'):
                    history = self.client.get('/api/notifications/').data['results']
                    self.assertIn(item.pk, [row['id'] for row in history])

    def test_sole_duty_actor_entrapment_has_privileged_warning(self):
        from datetime import time
        from .commissioning_push import inbox_push_allowed
        from .models import DutyShift
        from .ticket_delivery import enqueue_due_receipt_warnings
        from .ticket_flow import add_event
        ticket = self.ticket()
        now = timezone.now()
        DutyShift.objects.create(organization=self.company, technician=self.tech,
                                 start=now-timedelta(hours=1), end=now+timedelta(hours=1))
        dispatcher = self.user('dispatcher', 'DISPATCHER')
        NotificationPreference.objects.create(
            organization=self.company, user=dispatcher, updates=False,
            quiet_enabled=True, quiet_start=time(0), quiet_end=time(23, 59),
        )
        ticket.priority = Ticket.Priority.ENTRAPMENT
        ticket.save(update_fields=['priority'])
        escalation = add_event(ticket, self.worker, 'escalated')
        receipt = TicketDeliveryReceipt.objects.get(event=escalation)
        self.assertIsNone(receipt.recipient_id, 'do not turn self-notification into a receipt')
        self.assertIsNotNone(receipt.warn_after)
        TicketDeliveryReceipt.objects.filter(pk=receipt.pk).update(warn_after=now-timedelta(seconds=1))
        enqueue_due_receipt_warnings()
        enqueue_due_receipt_warnings()
        warnings = NotificationInbox.objects.filter(event_type='ticket_delivery', event_id=escalation.pk)
        self.assertCountEqual(warnings.values_list('user_id', flat=True), [self.admin.pk, dispatcher.pk])
        row = warnings.get(user=dispatcher)
        self.assertTrue(row.is_entrapment)
        self.assertTrue(inbox_push_allowed(row, now))
        self.client.force_authenticate(dispatcher)
        content_url = f'/api/push/inbox/{row.pk}/?organization={self.company.pk}'
        response = self.client.get(content_url)
        from .notification_inbox import with_category
        self.assertTrue(with_category(NotificationInbox.objects.filter(pk=row.pk)).get().important)
        ordinary = NotificationInbox.objects.create(
            organization=self.company, user=dispatcher, event_type='ticket_delivery',
            event_id=escalation.pk + 10000, target_id=ticket.pk, target_type='ticket_delivery',
            kind='unconfirmed', title='Обычное предупреждение', is_entrapment=False,
        )
        self.assertFalse(with_category(NotificationInbox.objects.filter(pk=ordinary.pk)).get().important)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data['urgent'])
        from .planning_push import deliver
        sub = PushSubscription.objects.create(
            organization=self.company, user=dispatcher,
            endpoint='https://fcm.googleapis.com/fcm/send/dispatcher-fixture',
            p256dh='test-key', auth='test-auth',
        )
        delivery = PlanningPushDelivery.objects.create(notification=row, subscription=sub)
        with patch('core.planning_push.send', return_value='SENT') as send:
            self.assertEqual(deliver(delivery, self.config), 'SENT')
        payload = send.call_args.args[1]
        self.assertIs(payload['urgent'], True)
        self.assertEqual(set(payload), {'target', 'organization_id', 'inbox_id', 'event_id', 'urgent', 'receipt_token'})
        self.client.force_authenticate(None)
        first = self.client.post('/api/push/received/', {'token': payload['receipt_token']}, format='json')
        self.assertEqual(first.status_code, 200)
        row.refresh_from_db()
        delivered_at = row.delivered_at
        self.assertIsNotNone(delivered_at)
        retry = self.client.post('/api/push/received/', {'token': payload['receipt_token']}, format='json')
        self.assertEqual(retry.status_code, 200)
        row.refresh_from_db()
        self.assertEqual(row.delivered_at, delivered_at)
        self.client.force_authenticate(dispatcher)
        add_event(ticket, self.admin, 'reassigned')
        self.assertFalse(inbox_push_allowed(row, now), 'never send the old dispatch warning')
        self.assertEqual(self.client.get(content_url).status_code, 404)

    def test_reassigned_alarm_reaches_sole_off_duty_confirmer_without_overriding_category(self):
        from datetime import datetime, time, timezone as utc
        from .notification_preferences import is_duty_alarm, is_reassigned_alarm, preferences_allow
        from .models import MobileSession, NativePushDevice, NativePushDelivery
        from .native_push import valid_recipient
        from .ticket_flow import add_event, can_acknowledge_entrapment
        ticket = self.ticket()
        ticket.priority = Ticket.Priority.ENTRAPMENT
        ticket.assigned_to = self.tech
        ticket.save(update_fields=['priority', 'assigned_to'])
        observer = self.user('alarm-observer', 'MECHANIC', Technician.objects.create(full_name='Наблюдатель'))
        self.worker._organization_id = observer._organization_id = self.company.pk
        session = MobileSession.objects.create(user=self.worker, token_hash='d'*64,
            password_stamp=self.worker.get_session_auth_hash(), device_name='Android',
            expires_at=timezone.now()+timedelta(days=1))
        NativePushDevice.objects.create(session=session,token='reassigned-test-token-123456789')
        stale = add_event(ticket, self.admin, 'reassigned')
        event = add_event(ticket, self.admin, 'reassigned')
        self.assertTrue(can_acknowledge_entrapment(self.worker, ticket))
        self.assertFalse(can_acknowledge_entrapment(observer, ticket))
        self.company.timezone = 'Asia/Yakutsk'
        self.company.save(update_fields=['timezone'])
        pref = NotificationPreference.objects.create(
            user=self.worker, organization=self.company, quiet_enabled=True,
            quiet_start=time(22), quiet_end=time(8))
        now = datetime(2026, 12, 22, 16, tzinfo=utc.utc)  # 01:00 local, overnight quiet hours
        def permits(kind, group, event_id):
            return preferences_allow(pref, group, now=now, personal=False,
                duty_alarm=is_duty_alarm(ticket, kind, self.worker.pk, now),
                reassigned_alarm=is_reassigned_alarm(ticket, kind, self.worker.pk, event_id))
        self.assertFalse(permits('created', 'entrapment', event.pk))
        self.assertFalse(permits('accepted', 'updates', event.pk))
        self.assertFalse(is_reassigned_alarm(ticket, 'reassigned', observer.pk, event.pk))
        self.assertFalse(is_reassigned_alarm(ticket, 'reassigned', self.worker.pk, stale.pk))
        for only_mine in (False, True):
            pref.only_mine = only_mine
            self.assertTrue(permits('reassigned', 'entrapment', event.pk))
            self.assertFalse(permits('reassigned', 'entrapment', stale.pk))
        pref.quiet_enabled = False
        self.assertFalse(permits('accepted', 'updates', event.pk), 'only_mine still excludes unowned ordinary events outside quiet hours')
        pref.only_mine = False
        self.assertTrue(permits('accepted', 'updates', event.pk))
        pref.only_mine = True
        pref.muted_weekdays = list(range(7))
        pref.save()
        row = PushDelivery.objects.filter(ticket=ticket, subscription=self.sub, kind='reassigned').latest('pk')
        native = NativePushDelivery.objects.get(event=event, device__session=session)
        self.assertTrue(valid_recipient(native))
        inbox = NotificationInbox.objects.get(user=self.worker,event_type='ticket',event_id=event.pk)
        old_inbox = NotificationInbox.objects.get(user=self.worker,event_type='ticket',event_id=stale.pk)
        self.client.force_authenticate(self.worker)
        result = self.client.get('/api/notifications/sounds/', {'after':old_inbox.pk})
        self.assertEqual(result.status_code,200)
        self.assertEqual([entry['id'] for entry in result.data['events']],[inbox.pk])
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(row, self.config), 'SENT')
            transport.assert_called_once()
        pref.entrapment = False
        pref.save()
        self.assertFalse(valid_recipient(native))
        result = self.client.get('/api/notifications/sounds/', {'after':old_inbox.pk})
        self.assertEqual(result.data['events'],[])
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(row, self.config), 'DISABLED')
            transport.assert_not_called()
        pref.entrapment = True
        add_event(ticket, self.worker, 'entrapment_acknowledged')
        self.assertFalse(permits('reassigned', 'entrapment', event.pk))

    def test_reassignment_requires_fresh_entrapment_acknowledgment(self):
        from .models import DutyShift
        from .ticket_delivery import enqueue_due_receipt_warnings
        from .ticket_flow import acknowledge_entrapment, add_event, entrapment_acknowledged
        ticket = self.ticket()
        ticket.priority = Ticket.Priority.ENTRAPMENT
        ticket.save(update_fields=['priority'])
        now = timezone.now()
        DutyShift.objects.create(organization=self.company, technician=self.tech,
                                 start=now-timedelta(hours=1), end=now+timedelta(hours=1))
        self.worker._organization_id = self.company.pk
        acknowledge_entrapment(self.worker, ticket.pk, expected_updated_at=ticket.updated_at.isoformat())
        self.assertTrue(entrapment_acknowledged(ticket))
        from rest_framework.exceptions import PermissionDenied
        new_tech = Technician.objects.create(full_name='Назначенный механик')
        new_worker = self.user('new-worker', 'MECHANIC', new_tech)
        new_worker._organization_id = self.company.pk
        ticket.assigned_to = new_tech
        ticket.save(update_fields=['assigned_to'])
        reassigned = add_event(ticket, self.admin, 'reassigned')
        self.assertFalse(entrapment_acknowledged(ticket))
        with self.assertRaises(PermissionDenied):
            acknowledge_entrapment(self.worker, ticket.pk, expected_updated_at=ticket.updated_at.isoformat())
        self.assertFalse(entrapment_acknowledged(ticket))
        for _ in range(2):
            acknowledge_entrapment(new_worker, ticket.pk, expected_updated_at=ticket.updated_at.isoformat())
        self.assertTrue(entrapment_acknowledged(ticket))
        self.assertEqual(ticket.events.filter(action='entrapment_acknowledged', pk__gt=reassigned.pk).count(), 1)
        receipt = TicketDeliveryReceipt.objects.get(event=reassigned)
        TicketDeliveryReceipt.objects.filter(pk=receipt.pk).update(warn_after=now-timedelta(seconds=1))
        enqueue_due_receipt_warnings()
        receipt.refresh_from_db()
        self.assertIsNone(receipt.warn_after)
        self.assertIsNone(receipt.received_at)
        self.assertFalse(NotificationInbox.objects.filter(event_type='ticket_delivery', event_id=reassigned.pk).exists())

    def test_escalation_without_duty_can_be_acknowledged_by_receipt_recipient(self):
        ticket = self.ticket()
        NotificationPreference.objects.create(user=self.worker, organization=self.company,
            muted_weekdays=list(range(7)), only_mine=True)
        self.assertEqual(ticket.responsible_id, self.tech.pk)
        changed = self.client.post(f'/api/tickets/{ticket.pk}/change-type/', {
            'priority':'ENTRAPMENT','reason':'Поступило сообщение о людях в кабине',
        },format='json')
        self.assertEqual(changed.status_code,200,changed.data)
        event = ticket.events.get(action='escalated')
        receipt = TicketDeliveryReceipt.objects.get(event=event)
        self.assertEqual(receipt.recipient_id,self.worker.pk)
        delivery = PushDelivery.objects.get(ticket=ticket,kind='escalated',subscription=self.sub)
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(delivery,self.config),'SENT')
            payload=json.loads(transport.call_args.kwargs['data'])
        self.assertEqual(payload['event_id'],event.pk)
        self.assertEqual(payload['priority'],'ENTRAPMENT')

        assigned = APIClient()
        self.assertTrue(assigned.login(username='worker',password='long-test-password'))
        url = f'/api/push/ticket/{ticket.pk}/'
        shown = assigned.get(url,{'organization':self.company.pk,'event':event.pk,'recipient':self.worker.pk})
        self.assertEqual(shown.status_code,200,shown.data)
        self.assertTrue(shown.data['can_acknowledge_entrapment'],'the actual assigned fallback recipient needs the Confirm action')
        other = self.user('off-duty-not-assigned','MECHANIC',Technician.objects.create(full_name='Другой механик'))
        observed = APIClient(); observed.force_authenticate(other)
        self.assertEqual(observed.post(f'/api/tickets/{ticket.pk}/acknowledge-entrapment/',{},format='json').status_code,403)
        first = assigned.post(f'/api/tickets/{ticket.pk}/acknowledge-entrapment/',{
            'push_context':{'recipient':self.worker.pk,'updated_at':shown.data['updated_at']},
        },format='json',HTTP_X_ORGANIZATION_ID=self.company.pk)
        self.assertEqual(first.status_code,200,first.data)
        self.assertEqual(ticket.events.filter(action='entrapment_acknowledged',pk__gt=event.pk).count(),1)
        incomplete=self.client.post(f'/api/tickets/{ticket.pk}/complete/',{'work_description':'Освободили людей'},format='json')
        self.assertEqual(incomplete.status_code,400,incomplete.data)
        completed=self.client.post(f'/api/tickets/{ticket.pk}/complete/',{'work_description':'Освободили людей','people_released':True,'expected_updated_at':shown.data['updated_at']},format='json')
        self.assertEqual(completed.status_code,200,completed.data)
        self.assertEqual(completed.data['status'],'DONE')

    def test_escalation_with_current_duty_keeps_existing_confirmation_role(self):
        from .models import DutyShift
        ticket = self.ticket()
        self.assertEqual(ticket.responsible_id,self.tech.pk)
        shift_tech = Technician.objects.create(full_name='Сменщик')
        shift_user = self.user('active-duty','MECHANIC',shift_tech)
        now = timezone.now()
        DutyShift.objects.create(organization=self.company,technician=shift_tech,
                                 start=now-timedelta(hours=1),end=now+timedelta(hours=1))
        changed = self.client.post(f'/api/tickets/{ticket.pk}/change-type/',{
            'priority':'ENTRAPMENT','reason':'Поступило сообщение о людях в кабине',
        },format='json')
        self.assertEqual(changed.status_code,200,changed.data)
        event = ticket.events.get(action='escalated')
        self.assertEqual(TicketDeliveryReceipt.objects.get(event=event).recipient_id,shift_user.pk)
        url=f'/api/tickets/{ticket.pk}/acknowledge-entrapment/'
        assigned=APIClient();assigned.force_authenticate(self.worker)
        self.assertEqual(assigned.post(url,{},format='json').status_code,403)
        duty=APIClient();duty.force_authenticate(shift_user)
        self.assertEqual(duty.post(url,{'expected_updated_at':changed.data['updated_at']},format='json').status_code,200)
        self.assertEqual(ticket.events.filter(action='entrapment_acknowledged',pk__gt=event.pk).count(),1)

    def test_escalation_fallback_yields_to_duty_when_the_existing_shift_starts(self):
        from .models import DutyShift
        ticket = self.ticket()
        now = timezone.now()
        shift_tech = Technician.objects.create(full_name='Сменщик по графику')
        shift_user = self.user('scheduled-duty','MECHANIC',shift_tech)
        DutyShift.objects.create(organization=self.company,technician=shift_tech,
                                 start=now+timedelta(minutes=1),end=now+timedelta(hours=1))
        changed = self.client.post(f'/api/tickets/{ticket.pk}/change-type/',{
            'priority':'ENTRAPMENT','reason':'Поступило сообщение о людях в кабине',
        },format='json')
        self.assertEqual(changed.status_code,200,changed.data)
        event = ticket.events.get(action='escalated')
        self.assertEqual(TicketDeliveryReceipt.objects.get(event=event).recipient_id,self.worker.pk)
        assigned=APIClient();assigned.force_authenticate(self.worker)
        scheduled=APIClient();scheduled.force_authenticate(shift_user)
        url=f'/api/tickets/{ticket.pk}/'
        self.assertTrue(assigned.get(url).data['can_acknowledge_entrapment'])
        self.assertFalse(scheduled.get(url).data['can_acknowledge_entrapment'])

        # The real shift already existed; only the clock advances. Starting
        # a shift is not itself a new notification dispatch for this ticket.
        with patch('django.utils.timezone.now',return_value=now+timedelta(minutes=2)):
            self.assertFalse(assigned.get(url).data['can_acknowledge_entrapment'])
            self.assertTrue(scheduled.get(url).data['can_acknowledge_entrapment'])
            self.assertEqual(assigned.post(url+'acknowledge-entrapment/',{},format='json').status_code,403)
            self.assertEqual(scheduled.post(url+'acknowledge-entrapment/',{'expected_updated_at':changed.data['updated_at']},format='json').status_code,200)
        self.assertEqual(ticket.events.filter(action='entrapment_acknowledged',pk__gt=event.pk).count(),1)
        self.assertEqual(ticket.events.filter(action='escalated').count(),1)
        self.assertEqual(TicketDeliveryReceipt.objects.get(event=event).recipient_id,self.worker.pk)


    def test_accept_before_delivery_keeps_unacknowledged_entrapment_alarm(self):
        from .models import DutyShift
        from .self_push import _current_ticket
        from .native_push import stale as native_stale
        from .models import MobileSession, NativePushDelivery, NativePushDevice

        duty_tech = Technician.objects.create(full_name='Дежурный')
        duty = self.user('real-duty', 'MECHANIC', duty_tech)
        session = MobileSession.objects.create(
            user=duty, token_hash='d'*64, password_stamp=duty.get_session_auth_hash(),
            device_name='Тест', expires_at=timezone.now()+timedelta(days=1),
        )
        device = NativePushDevice.objects.create(session=session, token='entrapment-duty-test-device')
        sub = PushSubscription.objects.create(
            organization=self.company, user=duty,
            endpoint='https://fcm.googleapis.com/fcm/send/real-duty',
            p256dh='test-key', auth='test-auth',
        )
        NotificationPreference.objects.create(
            organization=self.company, user=duty, entrapment=True, updates=True,
        )
        observed = APIClient()
        observed.force_authenticate(duty)
        sound_url = '/api/notifications/sounds/'
        start = observed.get(sound_url)
        self.assertEqual(start.status_code, 200, start.data)
        cursor = start.data['after']
        created = self.client.post('/api/tickets/', {
            'elevator': self.lift.pk, 'title': 'Люди в кабине', 'priority': 'ENTRAPMENT',
            'assigned_to': self.tech.pk,
        }, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        ticket = Ticket.objects.get(pk=created.data['id'])
        event = ticket.events.get(action='created')
        now = timezone.now()
        DutyShift.objects.create(
            organization=self.company, technician=duty_tech,
            start=now-timedelta(seconds=1), end=now+timedelta(hours=1),
        )
        assigned = APIClient()
        assigned.force_authenticate(self.worker)
        url = f'/api/tickets/{ticket.pk}/'
        worker_card = assigned.get(url).data
        self.assertTrue(worker_card['can_accept'])
        self.assertFalse(worker_card['can_acknowledge_entrapment'])
        self.assertTrue(observed.get(url).data['can_acknowledge_entrapment'])
        accepted = assigned.post(url+'accept/', {}, format='json')
        self.assertEqual(accepted.status_code, 200, accepted.data)
        self.assertFalse(ticket.events.filter(action='entrapment_acknowledged').exists())
        self.assertEqual(observed.get(url).data['status'], 'IN_PROGRESS')

        original = PushDelivery.objects.get(ticket=ticket, subscription=sub, kind='created')
        replacement = PushDelivery.objects.get(ticket=ticket, subscription=sub, kind='accepted')
        native = NativePushDelivery.objects.get(ticket=ticket, device=device, kind='created')
        self.assertEqual(native.event.ticket.status, 'IN_PROGRESS')
        self.assertFalse(native_stale(native))
        native_update = NativePushDelivery.objects.get(ticket=ticket, device=device, kind='accepted')
        self.assertTrue(native_stale(native_update))
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(original, self.config), 'SENT')
            self.assertEqual(deliver_one(replacement, self.config), 'DISABLED')
            transport.assert_called_once()
            payload = json.loads(transport.call_args.kwargs['data'])
        self.assertEqual((payload['event_id'], payload['priority'], payload['status']),
                         (event.pk, 'ENTRAPMENT', 'IN_PROGRESS'))
        content_url = f'/api/push/ticket/{ticket.pk}/'
        alarm_content = observed.get(content_url, {
            'organization': self.company.pk, 'event': event.pk, 'recipient': duty.pk,
        })
        self.assertEqual(alarm_content.status_code, 200, alarm_content.data)
        self.assertTrue(alarm_content.data['active_entrapment_alarm'])
        self.assertEqual(alarm_content.data['status'], 'IN_PROGRESS')
        self.assertFalse(alarm_content.data['can_accept'])
        self.assertTrue(alarm_content.data['can_acknowledge_entrapment'])
        accept_content = observed.get(content_url, {
            'organization': self.company.pk, 'event': ticket.events.get(action='accepted').pk,
            'recipient': duty.pk,
        })
        self.assertEqual(accept_content.status_code, 404, accept_content.data)
        signal = observed.get(sound_url, {'after': cursor})
        self.assertEqual(signal.status_code, 200, signal.data)
        notice = NotificationInbox.objects.get(user=duty, event_type='ticket', event_id=event.pk)
        self.assertIn({'id': notice.pk, 'important': True}, signal.data['events'])
        self.assertEqual(observed.get(sound_url, {'after': signal.data['after']}).data['events'], [])

        acknowledged = observed.post(url+'acknowledge-entrapment/', {'expected_updated_at':alarm_content.data['updated_at']}, format='json')
        self.assertEqual(acknowledged.status_code, 200, acknowledged.data)
        event.refresh_from_db()
        original.refresh_from_db()
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(original, self.config), 'SUPERSEDED')
            transport.assert_not_called()
        self.assertFalse(_current_ticket(event, timezone.now()))
        self.assertTrue(native_stale(NativePushDelivery.objects.get(pk=native.pk)))
        closed_alarm = observed.get(content_url, {
            'organization': self.company.pk, 'event': event.pk, 'recipient': duty.pk,
        })
        self.assertEqual(closed_alarm.status_code, 404, closed_alarm.data)

    def test_acknowledgement_while_new_supersedes_queued_entrapment(self):
        from .self_push import _current_ticket

        created = self.client.post('/api/tickets/', {
            'elevator': self.lift.pk, 'title': 'Люди в кабине', 'priority': 'ENTRAPMENT',
            'assigned_to': self.tech.pk,
        }, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        ticket = Ticket.objects.get(pk=created.data['id'])
        event = ticket.events.get(action='created')
        worker = APIClient()
        worker.force_authenticate(self.worker)
        result = worker.post(f'/api/tickets/{ticket.pk}/acknowledge-entrapment/', {'expected_updated_at':ticket.updated_at.isoformat()}, format='json')
        self.assertEqual(result.status_code, 200, result.data)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, 'NEW')
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(PushDelivery.objects.get(ticket=ticket), self.config), 'SUPERSEDED')
            transport.assert_not_called()
        self.assertFalse(_current_ticket(event, timezone.now()))

    def test_created_assigned_entrapment_can_be_acknowledged_during_duty_gap(self):
        ticket_data = self.client.post('/api/tickets/', {
            'elevator': self.lift.pk, 'title': 'Люди в кабине', 'priority': 'ENTRAPMENT',
            'assigned_to': self.tech.pk,
        }, format='json')
        self.assertEqual(ticket_data.status_code, 201, ticket_data.data)
        ticket = Ticket.objects.get(pk=ticket_data.data['id'])
        event = ticket.events.get(action='created')
        receipt = TicketDeliveryReceipt.objects.get(event=event)
        self.assertEqual(receipt.recipient_id, self.worker.pk)
        assigned = APIClient()
        self.assertTrue(assigned.login(username='worker', password='long-test-password'))
        url = f'/api/tickets/{ticket.pk}/'
        worker_card = assigned.get(url)
        self.assertTrue(worker_card.data['can_accept'])
        self.assertTrue(worker_card.data['can_acknowledge_entrapment'])
        pushed = assigned.get(f'/api/push/ticket/{ticket.pk}/', {
            'organization': self.company.pk, 'event': event.pk, 'recipient': self.worker.pk,
        })
        self.assertEqual(pushed.status_code, 200, pushed.data)
        self.assertTrue(pushed.data['can_acknowledge_entrapment'])
        observer = self.user('created-alarm-observer', 'MECHANIC',
                             Technician.objects.create(full_name='Другой механик'))
        observed = APIClient()
        observed.force_authenticate(observer)
        self.assertEqual(observed.post(url+'acknowledge-entrapment/', {}, format='json').status_code, 403)

        from .models import DutyShift
        now = timezone.now()
        shift = DutyShift.objects.create(organization=self.company, technician=Membership.objects.get(user=observer, organization=self.company).technician,
                                         start=now, end=now+timedelta(hours=1))
        self.assertEqual(assigned.post(url+'acknowledge-entrapment/', {}, format='json').status_code, 403)
        self.assertTrue(observed.get(url).data['can_acknowledge_entrapment'])
        shift.delete()
        result = assigned.post(url+'acknowledge-entrapment/', {
            'push_context': {'recipient': self.worker.pk, 'updated_at': pushed.data['updated_at']},
        }, format='json')
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(ticket.events.filter(action='entrapment_acknowledged').count(), 1)
        receipt.refresh_from_db()
        self.assertIsNone(receipt.received_at)
        self.assertIsNone(receipt.read_at)
        unassigned = self.client.post('/api/tickets/', {
            'elevator': self.lift.pk, 'title': 'Люди в кабине', 'priority': 'ENTRAPMENT',
        }, format='json')
        self.assertEqual(unassigned.status_code, 201, unassigned.data)
        self.assertFalse(unassigned.data['assigned_to'])
        self.assertEqual(assigned.post(f"/api/tickets/{unassigned.data['id']}/acknowledge-entrapment/",
                                       {}, format='json').status_code, 403)

    def test_created_alarm_reaches_only_fallback_assignee_during_duty_gap(self):
        from .models import DutyShift, MobileSession, NativePushDevice, NativePushDelivery
        from .native_push import valid_recipient
        from .notification_preferences import is_reassigned_alarm
        from .ticket_flow import add_event, can_acknowledge_entrapment
        observer_tech = Technician.objects.create(full_name='Наблюдатель')
        observer = self.user('created-quiet-observer', 'MECHANIC', observer_tech)
        self.worker._organization_id = observer._organization_id = self.company.pk
        now = timezone.now()
        session = MobileSession.objects.create(user=self.worker, token_hash='e'*64,
            password_stamp=self.worker.get_session_auth_hash(), device_name='Android',
            expires_at=now+timedelta(days=1))
        NativePushDevice.objects.create(session=session,token='created-gap-test-token-123456789')
        pref = NotificationPreference.objects.create(user=self.worker, organization=self.company,
            muted_weekdays=list(range(7)), only_mine=True)
        NotificationPreference.objects.create(user=observer, organization=self.company,
            muted_weekdays=list(range(7)), only_mine=True)
        previous = NotificationInbox.objects.filter(user=self.worker).order_by('-pk').values_list('pk',flat=True).first() or 0
        created = self.client.post('/api/tickets/', {
            'elevator': self.lift.pk, 'title': 'Люди в кабине', 'priority': 'ENTRAPMENT',
            'assigned_to': self.tech.pk,
        }, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        ticket = Ticket.objects.get(pk=created.data['id'])
        event = ticket.events.get(action='created')
        row = PushDelivery.objects.get(ticket=ticket, subscription=self.sub, kind='created')
        native = NativePushDelivery.objects.get(event=event, device__session=session)
        self.assertTrue(can_acknowledge_entrapment(self.worker, ticket))
        self.assertFalse(can_acknowledge_entrapment(observer, ticket))
        self.assertFalse(is_reassigned_alarm(ticket, 'created', observer.pk, event.pk))
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(row, self.config), 'SENT')
            payload = json.loads(transport.call_args.kwargs['data'])
            self.assertEqual(payload['priority'], 'ENTRAPMENT')
            self.assertEqual(payload['recipient_id'], self.worker.pk)
            self.assertEqual(payload['event_id'], event.pk)
        self.assertTrue(valid_recipient(native))
        self.client.force_authenticate(self.worker)
        inbox = NotificationInbox.objects.get(user=self.worker,event_type='ticket',event_id=event.pk)
        sounds = self.client.get('/api/notifications/sounds/', {'after':previous})
        self.assertEqual(sounds.status_code,200)
        self.assertIn(inbox.pk,[entry['id'] for entry in sounds.data['events']])
        # Duty becomes available: the fallback override must cease.
        shift = DutyShift.objects.create(organization=self.company, technician=observer_tech,
            start=now-timedelta(minutes=1), end=now+timedelta(hours=1))
        self.assertFalse(is_reassigned_alarm(ticket,'created',self.worker.pk,event.pk))
        self.assertFalse(valid_recipient(native))
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(row,self.config),'DISABLED')
            transport.assert_not_called()
        shift.delete()
        # Explicit category opt-out remains authoritative on every channel.
        pref.entrapment = False
        pref.save(update_fields=['entrapment'])
        self.assertFalse(valid_recipient(native))
        self.assertNotIn(inbox.pk,[entry['id'] for entry in self.client.get('/api/notifications/sounds/',{'after':previous}).data['events']])
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(row,self.config),'DISABLED')
            transport.assert_not_called()
        pref.entrapment = True
        pref.save(update_fields=['entrapment'])
        self.assertEqual(self.client.post(f'/api/tickets/{ticket.pk}/acknowledge-entrapment/',{'expected_updated_at':ticket.updated_at.isoformat()},format='json').status_code,200)
        self.assertFalse(is_reassigned_alarm(ticket,'created',self.worker.pk,event.pk))
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(row,self.config),'SUPERSEDED')
            transport.assert_not_called()

    def test_accept_after_reassignment_keeps_pending_entrapment_alarm(self):
        from .notification_preferences import is_reassigned_alarm
        from .self_push import _current_ticket
        new_tech = Technician.objects.create(full_name='Новый механик')
        new_worker = self.user('reassigned-accept', 'MECHANIC', new_tech)
        sub = PushSubscription.objects.create(organization=self.company, user=new_worker,
            endpoint='https://fcm.googleapis.com/fcm/send/reassigned-accept',
            p256dh='test-key', auth='test-auth')
        for user in (self.worker, new_worker):
            NotificationPreference.objects.create(organization=self.company, user=user,
                entrapment=True, updates=True, only_mine=True, muted_weekdays=list(range(7)))
        created = self.client.post('/api/tickets/', {
            'elevator':self.lift.pk,'title':'Люди в кабине','priority':'ENTRAPMENT',
            'assigned_to':self.tech.pk}, format='json')
        self.assertEqual(created.status_code,201,created.data)
        ticket = Ticket.objects.get(pk=created.data['id'])
        url = f'/api/tickets/{ticket.pk}/'
        observed = APIClient(); observed.force_authenticate(new_worker)
        old = APIClient(); old.force_authenticate(self.worker)
        cursor = observed.get('/api/notifications/sounds/').data['after']
        assigned = self.client.post(url+'assign/',{'assigned_to':new_tech.pk,'reason':'Передать новому механику'},format='json')
        self.assertEqual(assigned.status_code,200,assigned.data)
        self.assertTrue(observed.get(url).data['can_accept'])
        accepted = observed.post(url+'accept/',{},format='json')
        self.assertEqual(accepted.status_code,200,accepted.data)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status,'IN_PROGRESS')
        self.assertFalse(ticket.events.filter(action='entrapment_acknowledged').exists())
        event = ticket.events.get(action='reassigned')
        self.assertTrue(is_reassigned_alarm(ticket,'reassigned',new_worker.pk,event.pk))
        self.assertFalse(is_reassigned_alarm(ticket,'reassigned',self.worker.pk,event.pk))
        self.assertTrue(_current_ticket(event,timezone.now()))
        row = PushDelivery.objects.get(ticket=ticket,subscription=sub,kind='reassigned')
        old_row = PushDelivery.objects.get(ticket=ticket,subscription=self.sub,kind='reassigned')
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(row,self.config),'SENT')
            self.assertEqual(deliver_one(old_row,self.config),'DISABLED')
            transport.assert_called_once()
            payload = json.loads(transport.call_args.kwargs['data'])
        self.assertEqual((payload['event_id'],payload['priority'],payload['status']), (event.pk,'ENTRAPMENT','IN_PROGRESS'))
        content_url=f'/api/push/ticket/{ticket.pk}/'
        params={'organization':self.company.pk,'event':event.pk,'recipient':new_worker.pk}
        content=observed.get(content_url,params)
        self.assertEqual(content.status_code,200,content.data)
        self.assertTrue(content.data['active_entrapment_alarm'])
        self.assertFalse(content.data['can_accept'])
        self.assertTrue(content.data['can_acknowledge_entrapment'])
        self.assertEqual(old.get(content_url,params).status_code,403)
        notice=NotificationInbox.objects.get(user=new_worker,event_type='ticket',event_id=event.pk)
        signals=observed.get('/api/notifications/sounds/',{'after':cursor})
        self.assertIn({'id':notice.pk,'important':True},signals.data['events'])
        reassigned=self.client.post(url+'assign/',{'assigned_to':self.tech.pk,'reason':'Передать другому механику'},format='json')
        self.assertEqual(reassigned.status_code,200,reassigned.data)
        ticket.refresh_from_db(); row.refresh_from_db(); event.refresh_from_db()
        self.assertFalse(_current_ticket(event,timezone.now()))
        self.assertFalse(is_reassigned_alarm(ticket,'reassigned',new_worker.pk,event.pk))
        with patch('pywebpush.webpush') as transport:
            self.assertIn(deliver_one(row,self.config),('SUPERSEDED','DISABLED'))
            transport.assert_not_called()
        self.assertEqual(observed.get(content_url,params).status_code,404)
        latest=ticket.events.filter(action='reassigned').latest('pk')
        latest_params={**params,'event':latest.pk,'recipient':self.worker.pk}
        current=old.get(content_url,latest_params)
        self.assertEqual(current.status_code,200,current.data)
        self.assertTrue(current.data['can_acknowledge_entrapment'])
        acknowledged=old.post(url+'acknowledge-entrapment/',{'expected_updated_at':current.data['updated_at']},format='json')
        self.assertEqual(acknowledged.status_code,200,acknowledged.data)
        self.assertEqual(old.get(content_url,latest_params).status_code,404)
        latest_row=PushDelivery.objects.filter(ticket=ticket,subscription=self.sub,kind='reassigned').latest('pk')
        latest_row.refresh_from_db()
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(latest_row,self.config),'SUPERSEDED')
            transport.assert_not_called()

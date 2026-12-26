from django.test import TestCase
from django.utils import timezone
from datetime import timedelta
from . import tests_push_reliability as fixture
from .models import TicketDeliveryReceipt,DutyShift,Ticket,NotificationInbox,PushDelivery,TicketEvent,ChatMessage


class TicketNotificationRulesTests(TestCase):
    setUp=fixture.PushReliabilityTests.setUp
    user=fixture.PushReliabilityTests.user
    ticket=fixture.PushReliabilityTests.ticket

    def test_creator_does_not_receive_own_ticket_but_other_user_does(self):
        DutyShift.objects.create(organization=self.company,technician=self.tech,start=timezone.now()-timedelta(hours=1),end=timezone.now()+timedelta(hours=1))
        self.client.force_authenticate(self.worker)
        result=self.client.post('/api/tickets/',{'elevator':self.lift.pk,'title':'Своя заявка','priority':'ENTRAPMENT'},format='json')
        self.assertEqual(result.status_code,201,result.data)
        ticket=Ticket.objects.get(pk=result.data['id'])
        self.assertFalse(NotificationInbox.objects.filter(user=self.worker,target_type='ticket',target_id=ticket.pk).exists())
        self.assertFalse(PushDelivery.objects.filter(ticket=ticket,subscription=self.sub).exists())
        self.assertTrue(NotificationInbox.objects.filter(user=self.admin,target_type='ticket',target_id=ticket.pk).exists())
        self.assertEqual(self.client.get('/api/notifications/counts/').data['unread'],0)
        self.assertFalse(TicketDeliveryReceipt.objects.filter(ticket=ticket).exists())

    def test_chat_stays_in_history_without_becoming_own_incoming(self):
        message=ChatMessage.objects.create(organization=self.company,author=self.worker,body='Моё сообщение')
        from .notification_inbox import enqueue_team_chat,_visible_inbox
        enqueue_team_chat(message)
        self.assertFalse(NotificationInbox.objects.filter(user=self.worker,target_type='chat').exists())
        self.assertTrue(NotificationInbox.objects.filter(user=self.admin,target_type='chat').exists())
        own=NotificationInbox.objects.create(organization=self.company,user=self.worker,event_type='team_chat',event_id=message.pk,kind='message',target_type='chat',target_id=message.pk,title='Старая собственная запись')
        self.assertFalse(_visible_inbox(self.worker,self.company).filter(pk=own.pk).exists())

    def test_cancel_keeps_history_without_new_notifications_or_queued_push(self):
        ticket=self.ticket();before=NotificationInbox.objects.count()
        response=self.client.post(f'/api/tickets/{ticket.pk}/cancel/',{'reason':'Ошибочная заявка, дубликат'},format='json')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(NotificationInbox.objects.count(),before)
        self.assertFalse(PushDelivery.objects.filter(ticket=ticket,kind='canceled').exists())
        self.assertTrue(ticket.events.filter(action='canceled',reason='Ошибочная заявка, дубликат').exists())
        from .push_notifications import deliver_one
        self.assertEqual(deliver_one(PushDelivery.objects.get(ticket=ticket),self.config),'SUPERSEDED')

    def test_release_to_repair_requires_confirmation_and_keeps_workflow(self):
        ticket=self.ticket();ticket.priority='ENTRAPMENT';ticket.status='IN_PROGRESS';ticket.assigned_to=self.tech;ticket.accepted_at=timezone.now();ticket.save()
        self.client.force_authenticate(self.worker)
        path=f'/api/tickets/{ticket.pk}/change-type/'
        body={'priority':'NORMAL','reason':'Люди освобождены, ремонт дверей'}
        self.assertEqual(self.client.post(path,body,format='json').status_code,400)
        body['people_released']=True
        body['expected_updated_at']=ticket.updated_at.isoformat()
        response=self.client.post(path,body,format='json');self.assertEqual(response.status_code,200,response.data)
        ticket.refresh_from_db();self.assertEqual((ticket.priority,ticket.status,ticket.assigned_to_id),('NORMAL','IN_PROGRESS',self.tech.pk))
        event=ticket.events.get(action='type_changed');self.assertEqual((event.before,event.after,event.actor_id),('ENTRAPMENT','NORMAL',self.worker.pk))
        ticket.status='DONE';ticket.save()
        self.assertEqual(self.client.post(path,{'priority':'HIGH','reason':'Изменение после закрытия'},format='json').status_code,403)

    def test_unassigned_mechanic_cannot_change_type(self):
        ticket=self.ticket();other=self.user('other-worker','MECHANIC',None);self.client.force_authenticate(other)
        response=self.client.post(f'/api/tickets/{ticket.pk}/change-type/',{'priority':'HIGH','reason':'Изменение чужой заявки'},format='json')
        self.assertIn(response.status_code,(403,404))

    def test_team_notifications_respect_preferences_on_web_and_native(self):
        from unittest.mock import patch
        from .models import Technician,PushSubscription,NotificationPreference,MobileSession,NativePushDevice,NativePushDelivery
        from .native_push import valid_recipient
        from .push_notifications import deliver_one
        peer=self.user('peer','MECHANIC',Technician.objects.create(full_name='Коллега'))
        subscription=PushSubscription.objects.create(organization=self.company,user=peer,
            endpoint='https://fcm.googleapis.com/fcm/send/peer',p256dh='key',auth='auth')
        session=MobileSession.objects.create(user=peer,token_hash='b'*64,
            password_stamp=peer.get_session_auth_hash(),device_name='Android',
            expires_at=timezone.now()+timedelta(days=1))
        NativePushDevice.objects.create(session=session,token='peer-device-token-123456789')
        ticket=self.ticket()
        row=PushDelivery.objects.get(ticket=ticket,subscription=subscription)
        native=NativePushDelivery.objects.get(ticket=ticket,device__session=session)
        self.assertTrue(NotificationInbox.objects.filter(user=peer,target_type='ticket',target_id=ticket.pk).exists())
        self.assertFalse(TicketDeliveryReceipt.objects.filter(ticket=ticket,recipient=peer).exists())
        with patch('pywebpush.webpush') as send:
            self.assertEqual(deliver_one(row,self.config),'SENT');send.assert_called_once()
        self.assertTrue(valid_recipient(native))
        preference=NotificationPreference.objects.create(organization=self.company,user=peer,ordinary=False)
        with patch('pywebpush.webpush') as send:
            self.assertEqual(deliver_one(row,self.config),'DISABLED');send.assert_not_called()
        self.assertFalse(valid_recipient(native))
        preference.ordinary=True;preference.only_mine=True;preference.save()
        self.assertFalse(valid_recipient(native))
        preference.only_mine=False;preference.muted_weekdays=list(range(7));preference.save()
        self.assertFalse(valid_recipient(native))
        preference.muted_weekdays=[];preference.save()
        self.assertTrue(valid_recipient(native))
        from .models import Membership
        Membership.objects.filter(user=peer).update(active=False)
        with patch('pywebpush.webpush') as send:
            self.assertEqual(deliver_one(row,self.config),'DISABLED');send.assert_not_called()
        self.assertFalse(valid_recipient(native))

    def test_team_recipient_scope_excludes_foreign_inactive_and_adjusters(self):
        from .models import Membership,Technician,Organization
        from .notification_preferences import ticket_recipients
        good=self.user('good','MECHANIC',Technician.objects.create(full_name='Активный'))
        inactive=self.user('inactive','MECHANIC',Technician.objects.create(full_name='Уволенный',active=False))
        adjuster=self.user('adjuster','ADJUSTER')
        other=Organization.objects.create(name='Чужая организация')
        corrupt=self.user('bad-link','MECHANIC',Technician.objects.create(organization=other,full_name='Чужой'))
        foreign=self.user('foreign','MECHANIC',Technician.objects.create(organization=other,full_name='Чужой коллега'))
        Membership.objects.filter(user=foreign).update(organization=other)
        ticket=self.ticket()
        for kind in ('created','accepted','completed','commented'):
            users=set(ticket_recipients(ticket,kind).values_list('user_id',flat=True))
            self.assertTrue({self.admin.pk,self.worker.pk,good.pk}<=users)
            self.assertTrue(users.isdisjoint({inactive.pk,adjuster.pk,corrupt.pk,foreign.pk}))

    def test_unassigned_team_alert_does_not_expect_receipts_from_observers(self):
        from .models import Technician
        peer=self.user('observer','MECHANIC',Technician.objects.create(full_name='Наблюдатель'))
        result=self.client.post('/api/tickets/',{'title':'Общая заявка без адреса'},format='json')
        self.assertEqual(result.status_code,201,result.data)
        ticket=Ticket.objects.get(pk=result.data['id'])
        self.assertTrue(NotificationInbox.objects.filter(user=peer,target_id=ticket.pk,target_type='ticket').exists())
        self.assertIsNone(TicketDeliveryReceipt.objects.get(ticket=ticket).recipient_id)


    def test_comment_inbox_shows_address_and_lifts_for_existing_notifications(self):
        from .models import Elevator
        self.lift.entrance = '2'
        self.lift.save(update_fields=['entrance'])
        ticket = self.ticket()
        ticket.second_elevator = Elevator.objects.create(
            organization=self.company, building=self.lift.building,
            entrance_kind='LIFT', entrance='правый', inventory_number='right-lift',
        )
        ticket.save(update_fields=['second_elevator'])
        self.client.force_authenticate(self.admin)
        response = self.client.post(f'/api/tickets/{ticket.pk}/comment/', {'body': 'Проверили привод'}, format='json')
        self.assertLess(response.status_code, 300, response.data)
        inbox = NotificationInbox.objects.get(user=self.worker, event_type='ticket_comment', target_id=ticket.pk)
        self.assertIn(ticket.location_address, inbox.title)
        self.assertIn('Правый лифт', inbox.title)
        inbox.title = f'Комментарий к заявке №{ticket.pk}'
        inbox.save(update_fields=['title'])

        self.client.force_authenticate(self.worker)
        result = self.client.get('/api/notifications/?category=ordinary')
        item = next(row for row in result.data['results'] if row['id'] == inbox.pk)
        self.assertEqual(item['comment_location']['address'], ticket.location_address)
        self.assertIn('Подъезд 2', item['comment_location']['lifts'])
        self.assertIn('Правый лифт', item['comment_location']['lifts'])
        self.assertNotEqual(item['title'], inbox.title)
        self.assertEqual((item['target_id'], item['body']), (ticket.pk, 'Проверили привод'))

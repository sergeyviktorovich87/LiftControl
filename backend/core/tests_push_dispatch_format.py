"""Rendered dispatch notices use actual delivery and authenticated hydration paths."""
import json
from unittest.mock import patch
from django.test import TestCase
from . import tests_push_reliability as fixture
from .models import Ticket,TicketEvent,PushDelivery,Elevator,Technician,Organization,Membership,DutyShift
from django.utils import timezone
from datetime import timedelta
from .push_notifications import deliver_one


class DispatchFormatTests(TestCase):
    setUp=fixture.PushReliabilityTests.setUp
    user=fixture.PushReliabilityTests.user

    def create(self, **kwargs):
        data={'elevator':self.lift.pk,'title':'Неисправность: Не работает','description':'Не работает','assigned_to':self.tech.pk}
        data.update(kwargs)
        r=self.client.post('/api/tickets/',data,format='json')
        self.assertEqual(r.status_code,201,r.data)
        return Ticket.objects.get(pk=r.data['id'])

    def delivered(self,ticket,kind='created'):
        row=PushDelivery.objects.get(ticket=ticket,subscription=self.sub,kind=kind)
        with patch('pywebpush.webpush') as transport:
            self.assertEqual(deliver_one(row,self.config),'SENT')
        p=json.loads(transport.call_args.kwargs['data'])
        self.assertEqual(p['ticket_id'],ticket.pk)
        self.assertEqual(p['recipient_id'],self.worker.pk)
        self.assertEqual(p['organization_id'],self.company.pk)
        self.assertIn('receipt_token',p)
        self.assertIn(f'ticket={ticket.pk}',p['url'])
        return p

    def hydrated(self,ticket,p):
        self.client.force_authenticate(self.worker)
        r=self.client.get(f'/api/push/ticket/{ticket.pk}/',{'organization':self.company.pk,'event':p['event_id'],'recipient':self.worker.pk})
        self.assertEqual(r.status_code,200,r.data)
        self.assertEqual(r.data['notification_title'],p['title'])
        self.assertEqual(r.data['notification_body'],p['body'])
        return r.data

    def test_fault_title_duplicate_and_lift_card_designation(self):
        self.lift.entrance='1';self.lift.entrance_kind='LIFT';self.lift.save()
        t=self.create(entrance_hint='2',floor_hint='3')
        p=self.delivered(t)
        self.assertEqual(p['title'],'🔵 Не работает')
        self.assertEqual(p['body'],'Тестовый адрес\nПодъезд 2 · Лифт №1\nИсполнитель: Механик\nЭтаж: 3')
        self.assertEqual(p['kind'],'created')
        self.assertTrue(self.hydrated(t,p)['can_accept'])
        self.assertNotIn('Не работает',p['body'])

    def test_entrapment_preserves_details_and_alarm_semantics(self):
        self.lift.entrance='Правый';self.lift.save()
        DutyShift.objects.create(organization=self.company,technician=self.tech,start=timezone.now()-timedelta(hours=1),end=timezone.now()+timedelta(hours=1))
        t=self.create(priority='ENTRAPMENT',title='Застревание: В кабине 2 человека',description='В кабине 2 человека\nНе открываются двери',entrance_hint='4',floor_hint='5')
        p=self.delivered(t)
        self.assertEqual(p['title'],'🔴 Застряли люди')
        self.assertIn('Подъезд 4 · Правый лифт',p['body'])
        self.assertEqual(p['body'].count('В кабине 2 человека'),1)
        self.assertIn('Не открываются двери',p['body'])
        self.assertIn('Этаж: 5',p['body'])
        self.assertTrue(self.hydrated(t,p)['active_entrapment_alarm'])

    def test_unknown_location_and_relevant_subject(self):
        t=self.create(elevator=None,building=self.lift.building_id,title='Обращение: Свет в кабине',description='Свет в кабине',entrance_hint='7',floor_hint='',assigned_to=None)
        p=self.delivered(t)
        self.assertEqual(p['title'],'🔵 Свет в кабине')
        self.assertEqual(p['body'],'Тестовый адрес\nПодъезд 7 · Лифт не уточнён')
        self.assertNotIn('Этаж',p['body']);self.assertNotIn('Исполнитель',p['body'])

    def test_progress_preserves_fault_not_false_new_alarm(self):
        from .notification_content import dispatch_content
        t=self.create(title='Неисправность: Не закрываются двери',description='Не закрываются двери')
        event=TicketEvent.objects.create(ticket=t,organization=self.company,action='accepted',before='NEW',after='IN_PROGRESS')
        t.status='IN_PROGRESS';t.save()
        event.refresh_from_db()
        content=dispatch_content(event)
        self.assertEqual(content['title'],'🟢 В работе')
        self.assertEqual(content['body'].count('Не закрываются двери'),1)

    def test_foreign_corrupt_assignee_not_disclosed(self):
        from .notification_content import dispatch_content
        t=self.create()
        other=Organization.objects.create(name='Чужая организация')
        t.assigned_to=Technician.objects.create(organization=other,full_name='Чужой сотрудник')
        t.save()
        self.assertNotIn('Чужой сотрудник',dispatch_content(t.events.get(action='created'))['body'])


    def test_multiple_lifts_keep_actual_labels_no_internal_id(self):
        from .notification_content import dispatch_content
        self.lift.entrance='1';self.lift.save()
        another=Elevator.objects.create(organization=self.company,building=self.lift.building,entrance='2',factory_number='PUSH-2')
        unknown=Elevator.objects.create(organization=self.company,building=self.lift.building,entrance='',factory_number=None)
        t=self.create(title='Неисправность',description='Не работает свет',assigned_to=self.tech.pk)
        t.second_elevator=another;t.save();t.extra_elevators.add(unknown)
        c=dispatch_content(t.events.get(action='created'))
        self.assertIn('Подъезд 1 · Зав. №PUSH-1 / Подъезд 2 · Зав. №PUSH-2 / Номер лифта не указан',c['body'])
        self.assertNotIn('Запись',c['body'])
        self.assertIn('Не работает свет',c['body'])

    def test_auto_accepted_ordinary_uses_work_title_and_alarm_metadata_unchanged(self):
        from .notification_content import dispatch_content
        from .notification_preferences import AUTO_DUTY_ACCEPT_REASON
        t=self.create()
        t.status='IN_PROGRESS';t.assigned_to=self.tech;t.accepted_at=timezone.now();t.save()
        event=t.events.get(action='created')
        event.after='IN_PROGRESS';event.reason=AUTO_DUTY_ACCEPT_REASON;event.save()
        self.assertEqual(dispatch_content(event)['title'],'🟢 В работе')
        # A pending alarm remains red even when mechanics have accepted repairs.
        t.priority='ENTRAPMENT';t.save();event.refresh_from_db()
        self.assertEqual(dispatch_content(event)['title'],'🔴 Застряли люди')

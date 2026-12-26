from datetime import timedelta
from django.utils import timezone
from . import tests_field_ops as fixture
from .models import Ticket, DutyShift, Building, Membership
from .media_vault import may_link


class DutyCompletionTests(fixture.TestCase):
    setUp=fixture.FieldOperationsTests.setUp
    login=fixture.FieldOperationsTests.login

    def duty(self):
        now=timezone.now()
        self.shift=DutyShift.objects.create(organization=self.org,technician=self.second,start=now-timedelta(hours=1),end=now+timedelta(hours=1))
        self.login(self.colleague)

    def ticket(self, **values):
        return Ticket.objects.create(organization=self.org,building=self.lift.building,elevator=self.lift,
            assigned_to=self.tech,created_by=self.owner,title='Застревание',**values)

    def post(self,ticket,action,body):
        # Simulate the version read from the confirmation card.
        if ticket.priority == 'ENTRAPMENT' and action in ('complete','transfer-to-repair','change-type','cancel'):
            body={**body,'expected_updated_at':ticket.updated_at.isoformat()}
        return self.client.post(f'/api/tickets/{ticket.pk}/{action}/',body,format='json',HTTP_X_ORGANIZATION_ID=str(self.org.pk))

    def test_duty_can_finish_new_other_assignment_with_true_release_and_own_result(self):
        ticket=self.ticket(priority='ENTRAPMENT')
        self.duty();body={'work_description':'Освободил людей, очистил контакты и проверил двери','people_released':True}
        self.assertEqual(self.post(ticket,'complete',{**body,'people_released':False}).status_code,400)
        self.assertEqual(self.post(ticket,'complete',{**body,'people_released':'true'}).status_code,400)
        self.assertEqual(self.post(ticket,'complete',{**body,'work_description':' '}).status_code,400)
        result=self.post(ticket,'complete',body);self.assertEqual(result.status_code,200,result.data)
        ticket.refresh_from_db();self.assertEqual((ticket.status,ticket.assigned_to_id,ticket.accepted_at),('DONE',self.tech.pk,None))
        self.assertIsNotNone(ticket.completed_at)
        comment=ticket.comments.get(kind='RESULT');self.assertEqual((comment.author_id,comment.body),(self.colleague.pk,body['work_description']))
        event=ticket.events.get(action='completed');self.assertEqual((event.actor_id,event.before,event.after),(self.colleague.pk,'NEW','DONE'))
        self.assertFalse(ticket.events.filter(action='accepted').exists())
        self.assertEqual(self.post(ticket,'complete',body).status_code,200)
        self.assertEqual(ticket.comments.filter(kind='RESULT').count(),1)
        self.assertEqual(ticket.events.filter(action='completed').count(),1)
        self.assertEqual(self.post(ticket,'complete',{**body,'work_description':'Другой результат'}).status_code,403)

    def test_admin_can_complete_without_taking_assignment(self):
        Membership.objects.filter(user=self.owner, organization=self.org).update(role='ADMIN')
        self.login(self.owner)
        for status in ('NEW','IN_PROGRESS','STOPPED','LONG_REPAIR'):
            with self.subTest(status=status):
                ticket=self.ticket(status=status,priority='ENTRAPMENT')
                self.assertTrue(self.client.get(f'/api/tickets/{ticket.pk}/').data['can_complete'])
                body={'work_description':'Люди освобождены, двери проверены'}
                self.assertEqual(self.post(ticket,'complete',body).status_code,400)
                result=self.post(ticket,'complete',{**body,'people_released':True})
                self.assertEqual(result.status_code,200,result.data)
                ticket.refresh_from_db()
                self.assertEqual((ticket.status,ticket.assigned_to_id),('DONE',self.tech.pk))
                self.assertEqual(ticket.events.get(action='completed').actor_id,self.owner.pk)
                self.assertEqual(ticket.comments.get(kind='RESULT').author_id,self.owner.pk)
                self.assertFalse(ticket.events.filter(action='accepted').exists())
        canceled=self.ticket(status='CANCELED')
        self.assertEqual(self.post(canceled,'complete',{'work_description':'Проверка прав'}).status_code,403)
        foreign_home=Building.objects.create(organization=self.other,address='Другой дом')
        foreign=Ticket.objects.create(organization=self.other,building=foreign_home,title='Чужая заявка')
        self.assertEqual(self.post(foreign,'complete',{'work_description':'Проверка границы организации'}).status_code,404)

    def test_completion_right_does_not_grant_stop_defer_resume_and_allows_photos(self):
        ticket=self.ticket(status='IN_PROGRESS',priority='NORMAL',accepted_at=timezone.now())
        self.duty();data=self.client.get(f'/api/tickets/{ticket.pk}/').data
        self.assertTrue(data['can_complete']);self.assertFalse(data['can_record_work']);self.assertFalse(data['can_stop']);self.assertFalse(data['can_resume'])
        may_link(self.colleague,'ticket',ticket)
        self.assertEqual(self.post(ticket,'stop',{'reason':'Остановить чужую заявку'}).status_code,403)
        self.assertEqual(self.post(ticket,'long-repair',{'reason':'Отложить чужую заявку'}).status_code,403)
        self.assertEqual(self.post(ticket,'complete',{'work_description':'Заменил контакт и проверил лифт'}).status_code,200)

    def test_end_of_shift_revocation_and_tenant_are_rechecked(self):
        ticket=self.ticket(status='IN_PROGRESS')
        self.duty();DutyShift.objects.filter(pk=self.shift.pk).update(end=timezone.now()-timedelta(seconds=1))
        self.assertEqual(self.post(ticket,'complete',{'work_description':'Нет действующей смены'}).status_code,403)
        Membership.objects.filter(user=self.owner,organization=self.org).update(role='DIRECTOR')
        self.login(self.owner)
        self.assertFalse(self.client.get(f'/api/tickets/{ticket.pk}/').data['can_complete'])
        self.assertEqual(self.post(ticket,'complete',{'work_description':'Руководитель не исполнитель'}).status_code,403)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status,'IN_PROGRESS')
        self.assertFalse(ticket.events.filter(action='completed').exists())
        self.login(self.worker);self.assertEqual(self.post(ticket,'complete',{'work_description':'Исполнитель закончил ремонт'}).status_code,200)
        foreign_home=Building.objects.create(organization=self.other,address='Чужой дом')
        other=Ticket.objects.create(organization=self.other,building=foreign_home,title='Чужая заявка')
        self.login(self.colleague)
        self.assertEqual(self.post(other,'complete',{'work_description':'Другая организация'}).status_code,404)
        Membership.objects.filter(user=self.colleague,organization=self.org).update(active=False)
        self.assertEqual(self.post(self.ticket(),'complete',{'work_description':'Доступ отозван'}).status_code,403)

    def test_transfer_optional_description_preserves_assignment_and_state(self):
        ticket=self.ticket(priority='ENTRAPMENT',status='IN_PROGRESS',accepted_at=timezone.now())
        accepted=ticket.accepted_at;self.duty()
        self.assertEqual(self.post(ticket,'transfer-to-repair',{}).status_code,400)
        body={'people_released':True,'description':''}
        result=self.post(ticket,'transfer-to-repair',body);self.assertEqual(result.status_code,200,result.data)
        ticket.refresh_from_db();self.assertEqual((ticket.priority,ticket.status,ticket.assigned_to_id,ticket.accepted_at),('NORMAL','IN_PROGRESS',self.tech.pk,accepted))
        self.assertIsNone(ticket.completed_at);self.assertEqual(ticket.comments.filter(kind='RESULT').count(),0)
        event=ticket.events.get(action='type_changed');self.assertEqual(event.actor_id,self.colleague.pk);self.assertIn('Люди освобождены',event.reason)
        self.assertEqual(self.post(ticket,'transfer-to-repair',body).status_code,200)
        self.assertEqual(ticket.events.filter(action='type_changed').count(),1)

    def test_transfer_description_and_closed_guard(self):
        ticket=self.ticket(priority='ENTRAPMENT')
        self.duty();body={'people_released':True,'description':'Не закрываются двери'}
        self.assertEqual(self.post(ticket,'transfer-to-repair',{**body,'description':'x'*901}).status_code,400)
        result=self.post(ticket,'transfer-to-repair',body);self.assertEqual(result.status_code,200,result.data)
        self.assertEqual((result.data['title'],result.data['status']),('Не закрываются двери','NEW'))
        self.assertIn(body['description'],ticket.events.get(action='type_changed').reason)
        Ticket.objects.filter(pk=ticket.pk).update(status='CANCELED',priority='ENTRAPMENT')
        self.assertEqual(self.post(ticket,'transfer-to-repair',body).status_code,403)


    def test_repair_assignment_is_atomic_and_retry_safe_for_both_actions(self):
        self.duty()
        cases = [
            ('mark-repair', 'NORMAL', {'reason': 'Требуется ремонт дверей'}),
            ('transfer-to-repair', 'ENTRAPMENT', {'people_released': True, 'description': 'Ремонт дверей'}),
        ]
        for action, priority, body in cases:
            with self.subTest(action=action):
                ticket = self.ticket(priority=priority)
                body = {**body, 'assigned_to': self.second.pk}
                invalid = self.post(ticket, action, {**body, 'assigned_to': 999999})
                self.assertEqual(invalid.status_code, 400, invalid.data)
                ticket.refresh_from_db()
                self.assertEqual((ticket.priority, ticket.assigned_to_id), (priority, self.tech.pk))
                self.assertFalse(ticket.events.exists())
                saved = self.post(ticket, action, body)
                self.assertEqual(saved.status_code, 200, saved.data)
                self.assertTrue(saved.data['in_repair'])
                self.assertEqual((saved.data['assigned_to'], saved.data['status']), (self.second.pk, 'NEW'))
                self.assertEqual(self.post(ticket, action, body).status_code, 200)
                self.assertEqual(self.post(ticket, action, {**body, 'assigned_to': self.tech.pk}).status_code, 400)
                self.assertEqual(ticket.events.filter(action='reassigned').count(), 1)
                self.assertEqual(ticket.events.filter(action='repair_requested').count(), 1)

    def test_repair_does_not_grant_the_assignee_reassignment_rights(self):
        self.login(self.worker)
        ticket = self.ticket(priority='ENTRAPMENT', status='IN_PROGRESS')
        response = self.post(ticket, 'transfer-to-repair', {
            'people_released': True, 'assigned_to': self.second.pk,
        })
        self.assertEqual(response.status_code, 403)
        ticket.refresh_from_db()
        self.assertEqual((ticket.priority, ticket.assigned_to_id), ('ENTRAPMENT', self.tech.pk))
        self.assertFalse(ticket.events.exists())

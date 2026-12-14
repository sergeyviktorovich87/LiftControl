from datetime import timedelta
from django.utils import timezone
from . import tests_field_ops as fixture
from .models import Building, Elevator, Ticket, DutyShift, Membership, TicketEvent


class TicketCorrectionTests(fixture.TestCase):
    setUp = fixture.FieldOperationsTests.setUp
    login = fixture.FieldOperationsTests.login

    def ticket(self, **values):
        return Ticket.objects.create(organization=self.org, building=self.lift.building,
            elevator=self.lift, assigned_to=self.tech, created_by=self.owner,
            title='Ошибка в описании', **values)

    def correct(self, ticket, **values):
        return self.client.post(f'/api/tickets/{ticket.pk}/correct/', {
            'title':'Исправленное название', 'reason':'Ошибся при вводе',
            'expected_updated_at':ticket.updated_at.isoformat(), **values}, format='json')

    def test_manager_corrects_all_states_without_changing_work_and_preserves_history(self):
        for state in ('NEW','IN_PROGRESS','STOPPED','LONG_REPAIR','DONE','CANCELED'):
            ticket=self.ticket(status=state, priority='ENTRAPMENT', repair='Результат сохранён')
            old=TicketEvent.objects.create(organization=self.org,ticket=ticket,action='created',reason='Исходная запись')
            result=self.correct(ticket, description='Уточнение', contact_phone='+79990000000')
            self.assertEqual(result.status_code,200,result.data)
            ticket.refresh_from_db()
            self.assertEqual((ticket.status,ticket.priority,ticket.assigned_to_id,ticket.repair), (state,'ENTRAPMENT',self.tech.pk,'Результат сохранён'))
            self.assertTrue(result.data['can_correct'])
            event=ticket.events.get(action='corrected')
            self.assertEqual(event.actor_id,self.owner.pk)
            self.assertIn('Ошибся при вводе',event.reason)
            old.refresh_from_db();self.assertEqual(old.reason,'Исходная запись')

    def test_rights_owner_duty_assignee_and_shift_expiry(self):
        ticket=self.ticket(status='IN_PROGRESS')
        self.login(self.colleague)
        self.assertEqual(self.correct(ticket).status_code,403)
        now=timezone.now()
        shift=DutyShift.objects.create(organization=self.org,technician=self.second,start=now-timedelta(hours=1),end=now+timedelta(hours=1))
        self.assertEqual(self.correct(ticket).status_code,200)
        ticket.refresh_from_db()
        DutyShift.objects.filter(pk=shift.pk).update(end=now-timedelta(seconds=1))
        self.assertEqual(self.correct(ticket).status_code,403)
        self.login(self.worker)
        self.assertEqual(self.correct(ticket,description='Уточнил исполнитель').status_code,200)
        Ticket.objects.filter(pk=ticket.pk).update(status='DONE')
        self.assertEqual(self.correct(ticket).status_code,403)

    def test_stale_form_cannot_overwrite_and_invalid_fields_are_atomic(self):
        ticket=self.ticket()
        self.assertEqual(self.correct(ticket).status_code,200)
        self.assertEqual(self.correct(ticket,description='Устаревшая форма').status_code,409)
        ticket.refresh_from_db()
        for fields in ({'status':'DONE'},{'priority':'INVALID'},{'assigned_to':self.foreign.pk},{'elevator':self.lift.pk+999},{'repair':'Подменённый результат'},{'reason':' '},{'title':''},{'contact_phone':'x'*100},{'expected_updated_at':'invalid'}):
            result=self.correct(ticket, **fields)
            self.assertIn(result.status_code,(400,409),result.data)
        self.assertEqual(ticket.events.filter(action='corrected').count(),1)
        self.assertEqual(ticket.comments.count(),0)
        self.assertEqual(ticket.description,'')

    def test_tenant_and_revoked_membership(self):
        ticket=self.ticket()
        self.login(self.owner,self.other)
        self.assertEqual(self.correct(ticket).status_code,404)
        self.login(self.owner)
        Membership.objects.filter(user=self.owner,organization=self.org).update(active=False)
        self.assertEqual(self.correct(ticket).status_code,403)

    def test_move_to_another_building_and_replace_all_lifts(self):
        ticket = self.ticket(status='IN_PROGRESS', repair='Старый результат')
        second = Elevator.objects.create(organization=self.org, building=self.lift.building, factory_number='OLD2')
        third = Elevator.objects.create(organization=self.org, building=self.lift.building, factory_number='OLD3')
        ticket.second_elevator = second
        ticket.save()
        ticket.extra_elevators.add(third)
        home = Building.objects.create(organization=self.org, address='Новый адрес')
        lifts = [Elevator.objects.create(organization=self.org, building=home, factory_number=f'NEW{i}') for i in range(3)]
        response = self.correct(ticket, building=home.pk, elevator=lifts[0].pk, second_elevator=lifts[1].pk,
                                extra_elevators=[lifts[2].pk], assigned_to=self.second.pk, priority='HIGH')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['address'], home.address)
        ticket.refresh_from_db()
        self.assertEqual((ticket.building_id, ticket.elevator_id, ticket.second_elevator_id), (home.pk, lifts[0].pk, lifts[1].pk))
        self.assertEqual(list(ticket.extra_elevators.all()), [lifts[2]])
        self.assertEqual((ticket.status, ticket.priority, ticket.assigned_to_id, ticket.repair),
                         ('IN_PROGRESS', 'HIGH', self.second.pk, 'Старый результат'))
        self.assertIn(self.lift.building.address, ticket.events.get(action='corrected').reason)
        self.assertTrue(ticket.events.filter(action='reassigned').exists())
        self.assertTrue(ticket.events.filter(action='type_changed', after='HIGH').exists())

        response = self.correct(ticket, building=self.lift.building_id)
        self.assertEqual(response.status_code, 200, response.data)
        ticket.refresh_from_db()
        self.assertEqual(ticket.building_id, self.lift.building_id)
        self.assertIsNone(ticket.elevator_id)
        self.assertIsNone(ticket.second_elevator_id)
        self.assertFalse(ticket.extra_elevators.exists())
        response = self.correct(ticket, building=None)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNone(response.data['building'])

    def test_location_security_and_active_stop(self):
        ticket = self.ticket(status='IN_PROGRESS', stopped_at=timezone.now(), stop_reason='Остановка')
        Elevator.objects.filter(pk=self.lift.pk).update(stopped_at=ticket.stopped_at)
        home = Building.objects.create(organization=self.org, address='Другой дом')
        foreign = Building.objects.create(organization=self.other, address='Чужой адрес')
        inactive = Elevator.objects.create(organization=self.org, building=home, active=False)
        self.assertEqual(self.correct(ticket, building=foreign.pk).status_code, 400)
        self.assertEqual(self.correct(ticket, building=home.pk).status_code, 400)
        self.lift.refresh_from_db()
        self.assertEqual(self.lift.stopped_at, ticket.stopped_at)
        ticket.status = 'DONE'
        ticket.save()
        self.assertEqual(self.correct(ticket, building=home.pk, elevator=inactive.pk).status_code, 400)
        self.assertEqual(self.correct(ticket, building=home.pk, elevator=self.lift.pk).status_code, 400)
        self.assertEqual(self.correct(ticket, building=home.pk).status_code, 200)

    def test_permissions_and_entrapment_confirmation_apply_to_correction(self):
        ticket = self.ticket(status='IN_PROGRESS', priority='ENTRAPMENT')
        self.login(self.worker)
        self.assertEqual(self.correct(ticket, assigned_to=self.second.pk).status_code, 403)
        self.assertEqual(self.correct(ticket, priority='NORMAL').status_code, 400)
        self.assertEqual(self.correct(ticket, floor_hint='5').status_code, 200)
        ticket.refresh_from_db()
        self.assertTrue(ticket.events.filter(action='escalated').exists())
        self.assertEqual(self.correct(ticket, priority='NORMAL', people_released=True).status_code, 200)
        ticket.refresh_from_db()
        self.assertEqual(ticket.priority, 'NORMAL')
        self.assertEqual(ticket.status, 'IN_PROGRESS')

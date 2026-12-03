from datetime import datetime, timedelta, timezone as utc
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from .models import Building, Elevator, Membership, Organization, Technician, Ticket, TicketEvent


class HomeInterventionsTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Тест', timezone='Asia/Yakutsk')
        self.other = Organization.objects.create(name='Другая')
        self.user = get_user_model().objects.create_user('dispatcher')
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.team = Membership.objects.create(user=self.user, organization=self.org, role='DISPATCHER')
        self.person = Technician.objects.create(organization=self.org, full_name='Тестовый механик')
        self.building = Building.objects.create(organization=self.org, address='Учебная, 11')
        self.lift = Elevator.objects.create(organization=self.org, building=self.building,
                                            assigned_technician=self.person)
        self.now = datetime(2026, 12, 3, 18, tzinfo=utc.utc)  # 4 December in the organization.

    def ticket(self, **fields):
        data = {'organization':self.org, 'building':self.building, 'elevator':self.lift, 'title':'Обращение'}
        return Ticket.objects.create(**(data | fields))

    def get(self, company=None):
        with patch('core.home_condition.timezone.now', return_value=self.now):
            return self.client.get('/api/home/condition/', HTTP_X_ORGANIZATION_ID=str((company or self.org).pk))

    def test_assignment_fallback_acceptance_and_priority(self):
        pending = self.ticket(status='ASSIGNED')
        unstaffed = self.ticket(elevator=None)
        emergency = self.ticket(priority='ENTRAPMENT')
        self.ticket(status='NEW', accepted_at=self.now)
        self.ticket(status='IN_PROGRESS')
        self.ticket(status='DONE')
        self.ticket(status='CANCELED')
        self.ticket(organization=self.other, building=None, elevator=None)
        response = self.get()
        self.assertEqual(response.status_code, 200)
        rows = response.data['interventions']
        self.assertEqual([(row['ticket_id'], row['kind'], row['responsible']) for row in rows], [
            (emergency.pk, 'unassigned', ''),
            (unstaffed.pk, 'unassigned', ''),
            (pending.pk, 'unaccepted', self.person.full_name),
        ])

    def test_actual_stop_time_and_overdue_use_organization_calendar(self):
        date = self.now.date()
        overdue = self.ticket(status='LONG_REPAIR', expected_repair_date=date)
        self.ticket(status='LONG_REPAIR', expected_repair_date=date+timedelta(days=1))  # due today
        self.ticket(status='LONG_REPAIR')  # no date, not overdue
        self.ticket(status='DONE', expected_repair_date=date)
        event = TicketEvent.objects.create(organization=self.org, ticket=overdue, action='long_repair')
        TicketEvent.objects.filter(pk=event.pk).update(created_at=self.now-timedelta(hours=1))
        stopped = Elevator.objects.create(organization=self.org, building=self.building,
                                         stopped_at=self.now-timedelta(hours=2), stop_reason='Учебный простой')
        self.lift.stopped_at = self.now-timedelta(hours=3)
        self.lift.save()
        rows = self.get().data['interventions']
        self.assertEqual([(row['ticket_id'], row['lift_id'], row['kind']) for row in rows], [
            (overdue.pk, self.lift.pk, 'overdue'), (None, stopped.pk, 'stopped'),
        ])
        self.assertEqual(rows[0]['since'], self.lift.stopped_at)
        self.assertEqual(rows[0]['due'], date)
        self.assertEqual(rows[1]['since'], stopped.stopped_at)
        self.lift.stopped_at = None
        self.lift.save()
        self.assertEqual(self.get().data['interventions'][0]['since'], self.now-timedelta(hours=1))

    def test_scope_and_inactive_assignee(self):
        pending = self.ticket(assigned_to=self.person)
        self.person.active = False
        self.person.save()
        self.assertEqual(self.get().data['interventions'][0]['ticket_id'], pending.pk)
        self.assertEqual(self.get().data['interventions'][0]['kind'], 'unassigned')
        self.assertEqual(self.get(self.other).status_code, 403)
        self.person.active = True
        self.person.save()
        self.team.role = 'MECHANIC'
        self.team.technician = self.person
        self.team.save()
        response = self.get()
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('interventions', response.data)
        self.assertIn('repairs', response.data)

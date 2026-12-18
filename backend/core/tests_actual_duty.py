from datetime import datetime, timedelta, timezone as utc
from unittest.mock import patch

from . import tests_field_ops as fixture
from .models import AuditEvent, DutyShift, Ticket


class ActualDutyTests(fixture.TestCase):
    setUp = fixture.FieldOperationsTests.setUp
    login = fixture.FieldOperationsTests.login
    planned_start = datetime(2026, 12, 17, tzinfo=utc.utc)

    def plan(self):
        start = self.planned_start
        previous = DutyShift.objects.create(
            organization=self.org, technician=self.tech, start=start-timedelta(days=1), end=start,
            assignment_mode='DUTY')
        incoming = DutyShift.objects.create(
            organization=self.org, technician=self.second, start=start, end=start+timedelta(days=1),
            assignment_mode='DUTY')
        return previous, incoming

    def accept(self, shift, **body):
        return self.client.post(f'/api/duty/{shift.pk}/acknowledge/', body, format='json')

    def make_ticket(self, when, **kwargs):
        ticket = Ticket.objects.create(organization=self.org, elevator=self.lift, created_by=self.owner,
                                       title='Заявка на лифт', **kwargs)
        Ticket.objects.filter(pk=ticket.pk).update(created_at=when)
        return ticket

    def test_adjacent_early_acceptance_switches_the_active_mechanic_once(self):
        previous, incoming = self.plan()
        now = self.planned_start - timedelta(minutes=25)
        with patch('core.duty_flow.timezone.now', return_value=now):
            self.login(self.worker)
            self.assertEqual(self.accept(incoming, early=True).status_code, 403)
            self.login(self.colleague)
            self.assertEqual(self.client.get('/api/me/').data['early_duty_shift']['id'], incoming.pk)
            self.assertEqual(self.accept(incoming).status_code, 400)
            result = self.accept(incoming, early=True)
            self.assertEqual(result.status_code, 200, result.data)
            self.assertEqual(self.client.get('/api/me/').data['duty_shift']['id'], incoming.pk)
            self.assertEqual(self.accept(incoming, early=True).status_code, 200)
        previous.refresh_from_db()
        incoming.refresh_from_db()
        self.assertEqual((previous.end, incoming.start, incoming.acknowledged_at), (now, now, now))
        self.assertEqual(AuditEvent.objects.filter(action='duty.shift_taken', organization=self.org).count(), 1)

    def test_early_acceptance_keeps_previous_coverage_during_an_open_alarm(self):
        previous, incoming = self.plan()
        now = self.planned_start - timedelta(minutes=20)
        self.make_ticket(now-timedelta(minutes=2), priority='ENTRAPMENT')
        self.login(self.colleague)
        with patch('core.duty_flow.timezone.now', return_value=now):
            self.assertEqual(self.accept(incoming, early=True).status_code, 400)
        previous.refresh_from_db()
        incoming.refresh_from_db()
        self.assertEqual(previous.end, self.planned_start)
        self.assertEqual(incoming.start, self.planned_start)
        self.assertIsNone(incoming.acknowledged_at)

    def test_late_acceptance_does_not_reset_workday_counter(self):
        self.org.timezone = 'Asia/Yakutsk'
        self.org.save(update_fields=['timezone'])
        _, incoming = self.plan()
        takeover = self.planned_start + timedelta(minutes=20)
        before = self.make_ticket(takeover-timedelta(minutes=1))
        first = self.make_ticket(takeover)
        midnight = self.planned_start + timedelta(hours=15)
        second = self.make_ticket(midnight+timedelta(seconds=1))
        # A foreign organization taking a shift later cannot reset this list.
        foreign = AuditEvent.objects.create(organization=self.other, action='duty.shift_taken')
        AuditEvent.objects.filter(pk=foreign.pk).update(created_at=midnight)
        self.login(self.colleague)
        with patch('core.duty_flow.timezone.now', return_value=takeover):
            self.assertEqual(self.client.get('/api/me/').data['duty_shift']['id'], incoming.pk)
            before_version = incoming.updated_at
            response = self.accept(incoming)
            self.assertEqual(response.status_code, 200, response.data)
        incoming.refresh_from_db()
        self.assertEqual((incoming.start, incoming.updated_at), (self.planned_start, before_version))
        with patch('core.home_feed.timezone.now', return_value=midnight+timedelta(minutes=1)):
            data = self.client.get('/api/home/feed/').data
            self.assertEqual(data['since'], self.planned_start)
            self.assertEqual(data['until'], self.planned_start+timedelta(days=1))
            self.assertEqual([(t['id'], t['day_number']) for t in data['results']],
                             [(second.pk, 3), (first.pk, 2), (before.pk, 1)])
            old = self.client.get('/api/home/feed/', {'view': 'older'}).data
            self.assertEqual(old['results'], [])

    def test_early_acceptance_precedes_the_policy_boundary(self):
        _, incoming = self.plan()
        accepted = self.planned_start-timedelta(minutes=20)
        early = self.make_ticket(accepted+timedelta(minutes=1))
        boundary = self.make_ticket(self.planned_start)
        self.login(self.colleague)
        with patch('core.duty_flow.timezone.now',return_value=accepted):
            self.assertEqual(self.accept(incoming,early=True).status_code,200)
        with patch('core.home_feed.timezone.now',return_value=accepted+timedelta(minutes=2)):
            data=self.client.get('/api/home/feed/').data
            self.assertEqual(data['until'],self.planned_start)
            self.assertEqual([(t['id'],t['day_number']) for t in data['results']],[(early.pk,1)])
        with patch('core.home_feed.timezone.now',return_value=self.planned_start):
            data=self.client.get('/api/home/feed/').data
            self.assertEqual(data['since'],self.planned_start)
            self.assertEqual([(t['id'],t['day_number']) for t in data['results']],[(boundary.pk,1)])
            older=self.client.get('/api/home/feed/',{'view':'older'}).data
            self.assertEqual([t['id'] for t in older['results']],[early.pk])

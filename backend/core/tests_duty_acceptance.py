from datetime import timedelta
from unittest.mock import patch
from django.test import TestCase
from django.utils import timezone
from . import tests_duty_routing as fixture
from .duty_handover import handover_due_tickets
from .models import AuditEvent, DutyShift, Ticket


class DutyAcceptanceTests(TestCase):
    login = fixture.DutyRoutingTests.login
    create = fixture.DutyRoutingTests.create

    def setUp(self):
        fixture.DutyRoutingTests.setUp(self)
        self.at = timezone.now().replace(microsecond=0)
        self.boundary = self.at + timedelta(minutes=25)
        self.old = DutyShift.objects.create(
            organization=self.org, technician=self.tech, assignment_mode='DUTY',
            start=self.boundary - timedelta(days=1), end=self.boundary)
        self.new = DutyShift.objects.create(
            organization=self.org, technician=self.second, assignment_mode='DUTY',
            start=self.boundary, end=self.boundary + timedelta(days=1))

    def ack(self, shift, at, **body):
        with patch('core.duty_flow.timezone.now', return_value=at):
            return self.client.post(f'/api/duty/{shift.pk}/acknowledge/', body, format='json')

    def events(self):
        return AuditEvent.objects.filter(organization=self.org, action='duty.shift_taken',
                                         object_id=str(self.new.pk))

    def unchanged(self):
        self.old.refresh_from_db()
        self.new.refresh_from_db()
        self.assertEqual((self.old.end, self.new.start), (self.boundary, self.boundary))
        self.assertIsNone(self.new.acknowledged_at)
        self.assertFalse(self.events().exists())

    def test_explicit_early_take_and_retry(self):
        self.login(self.colleague)
        self.assertEqual(self.client.get('/api/me/').data['early_duty_shift']['id'], self.new.pk)
        self.assertIn(self.ack(self.new, self.at).status_code, (400, 403, 409))
        self.unchanged()
        for when in (self.at, self.at + timedelta(minutes=1)):
            res = self.ack(self.new, when, early=True)
            self.assertEqual(res.status_code, 200, res.data)
        self.old.refresh_from_db()
        self.new.refresh_from_db()
        self.assertEqual((self.old.end, self.new.start, self.new.acknowledged_at),
                         (self.at, self.at, self.at))
        self.assertEqual(self.new.acknowledged_by, self.colleague)
        self.assertEqual(self.events().get().created_at, self.at)
        self.assertEqual(self.client.get('/api/me/').data['duty_shift']['id'], self.new.pk)

    def test_late_acceptance_does_not_rewrite_schedule(self):
        self.login(self.colleague)
        late = self.boundary + timedelta(minutes=39)
        for when in (late, late + timedelta(minutes=1)):
            res = self.ack(self.new, when)
            self.assertEqual(res.status_code, 200, res.data)
        self.new.refresh_from_db()
        self.old.refresh_from_db()
        self.assertEqual((self.old.end, self.new.start), (self.boundary, self.boundary))
        self.assertEqual(self.new.acknowledged_at, late)
        self.assertEqual(self.events().get().created_at, late)

    def test_no_wrong_technician_or_skipping_a_shift(self):
        self.login(self.worker)
        self.assertEqual(self.ack(self.new, self.at, early=True).status_code, 403)
        self.login(self.colleague)
        later = DutyShift.objects.create(organization=self.org, technician=self.second,
            start=self.new.end, end=self.new.end + timedelta(days=1))
        self.assertIn(self.ack(later, self.at, early=True).status_code, (400, 403, 409))
        later.refresh_from_db()
        self.assertIsNone(later.acknowledged_at)
        self.unchanged()

    def test_entrapment_blocks_early_transition(self):
        result = self.create(priority=Ticket.Priority.ENTRAPMENT)
        self.assertEqual(result.status_code, 201, result.data)
        self.login(self.colleague)
        self.assertIn(self.ack(self.new, self.at, early=True).status_code, (400, 403, 409))
        self.unchanged()

    def test_early_handover_worker_and_new_routing(self):
        self.lift.assigned_technician = self.second
        self.lift.save(update_fields=['assigned_technician'])
        with patch('core.duty_flow.timezone.now', return_value=self.at - timedelta(seconds=1)):
            before = self.create()
        self.assertEqual(before.status_code, 201, before.data)
        self.assertEqual(before.data['assigned_to'], self.tech.pk)
        self.login(self.colleague)
        self.assertEqual(self.ack(self.new, self.at, early=True).status_code, 200)
        self.login(self.owner)
        with patch('core.duty_flow.timezone.now', return_value=self.at):
            after = self.create()
            self.assertEqual(after.status_code, 201, after.data)
            self.assertEqual(Ticket.objects.get(pk=after.data['id']).duty_shift_id, self.new.pk)
            handover_due_tickets()
            self.assertEqual(handover_due_tickets(), 0)
        ticket = Ticket.objects.get(pk=before.data['id'])
        self.assertEqual(ticket.assigned_to_id, self.second.pk)
        self.assertNotEqual(ticket.duty_shift_id, self.old.pk)

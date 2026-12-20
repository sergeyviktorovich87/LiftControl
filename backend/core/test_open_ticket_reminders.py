from datetime import datetime, timedelta, timezone

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from .models import (Membership, NotificationInbox, NotificationPreference, Organization,
                     PlanningPushDelivery, PushSubscription, Technician, Ticket)
from .planning_push import deliver, target
from .open_ticket_reminders import TARGET, allowed, process_reminders


class OpenTicketRemindersTests(TestCase):
    def setUp(self):
        self.company = Organization.objects.get(pk=1)
        self.company.timezone = 'Asia/Yakutsk'
        self.company.save(update_fields=['timezone'])
        self.mechanic = get_user_model().objects.create_user(username='reminder-receiver')
        self.technician = Technician.objects.create(organization=self.company, full_name='Механик')
        self.membership = Membership.objects.create(
            organization=self.company, user=self.mechanic, technician=self.technician,
            role='MECHANIC',
        )
        self.sub = PushSubscription.objects.create(
            organization=self.company, user=self.mechanic,
            endpoint='https://fcm.googleapis.com/fcm/send/summary-receiver',
            p256dh='test-key', auth='test-auth',
        )
        self.start = datetime(2026, 12, 21, 0, 0, tzinfo=timezone.utc)

    def ticket(self, status=Ticket.Status.NEW, assigned=True):
        return Ticket.objects.create(
            organization=self.company, created_by=self.mechanic, title='Проверка',
            status=status, assigned_to=self.technician if assigned else None,
        )

    def test_only_morning_and_durable_dedup(self):
        self.ticket()
        self.assertEqual(process_reminders(self.start - timedelta(minutes=1)), 0)
        self.assertEqual(process_reminders(self.start - timedelta(days=1)), 0)
        self.assertEqual(process_reminders(self.start + timedelta(minutes=16)), 0)
        self.assertEqual(process_reminders(self.start), 1)
        self.assertEqual(process_reminders(self.start + timedelta(minutes=2)), 0)
        item = NotificationInbox.objects.get(event_type=TARGET)
        self.assertEqual(item.user_id, self.mechanic.pk)
        self.assertFalse(item.is_entrapment)
        self.assertEqual(target(item), f'/?organization={self.company.pk}#tickets/open-mine')
        self.assertEqual(PlanningPushDelivery.objects.filter(notification=item).count(), 1)
        self.assertTrue(allowed(item, self.start + timedelta(minutes=1)))

    def test_assigned_open_only_and_current_permission_rechecked(self):
        self.ticket(Ticket.Status.DONE)
        self.ticket(Ticket.Status.CANCELED)
        self.ticket(assigned=False)
        self.assertEqual(process_reminders(self.start), 0)
        open_ticket = self.ticket()
        pref = NotificationPreference.objects.create(
            organization=self.company, user=self.mechanic, updates=False,
        )
        self.assertEqual(process_reminders(self.start), 0)
        pref.updates = True
        pref.save(update_fields=['updates'])
        self.assertEqual(process_reminders(self.start), 1)
        item = NotificationInbox.objects.get(event_type=TARGET)
        open_ticket.status = Ticket.Status.DONE
        open_ticket.save(update_fields=['status'])
        self.assertFalse(allowed(item, self.start))
        open_ticket.status = Ticket.Status.NEW
        open_ticket.save(update_fields=['status'])
        self.assertTrue(allowed(item, self.start))
        self.membership.active = False
        self.membership.save(update_fields=['active'])
        self.assertFalse(allowed(item, self.start))

    def test_same_user_reminders_are_distinct_per_organization(self):
        another = Organization.objects.create(name='Другая организация', timezone='Asia/Yakutsk')
        tech = Technician.objects.create(organization=another, full_name='Механик 2')
        Membership.objects.create(
            organization=another, user=self.mechanic, technician=tech, role='MECHANIC',
        )
        self.ticket()
        Ticket.objects.create(
            organization=another, created_by=self.mechanic, title='Другая заявка', assigned_to=tech,
        )
        self.assertEqual(process_reminders(self.start), 2)
        self.assertEqual(process_reminders(self.start), 0)
        rows = NotificationInbox.objects.filter(user=self.mechanic, event_type=TARGET)
        self.assertEqual(set(rows.values_list('organization_id', flat=True)), {self.company.pk, another.pk})
        self.assertEqual(rows.values('event_id').distinct().count(), 2)

    def test_provider_ttl_ends_at_wall_clock_boundary_without_sixty_second_floor(self):
        self.ticket()
        self.assertEqual(process_reminders(self.start),1)
        row=PlanningPushDelivery.objects.get(notification__event_type=TARGET)
        # Keep the actual inbox visibility/assignment logic; freeze only clock and provider send.
        NotificationInbox.objects.filter(pk=row.notification_id).update(created_at=self.start)
        row.refresh_from_db()
        with patch('core.planning_push.timezone.now',return_value=self.start+timedelta(minutes=14,seconds=57,microseconds=100000)), patch('core.planning_push.send',return_value='SENT') as send:
            self.assertEqual(deliver(row,{}),'SENT')
            self.assertEqual(send.call_args.kwargs,{'ttl':2,'urgent':False,'minimum_ttl':1})
            payload=send.call_args.args[1]
            self.assertEqual(payload['target'],'open-ticket-reminder')
            self.assertEqual(payload['reminder_until'],int((self.start+timedelta(minutes=15)).timestamp()))
        with patch('core.planning_push.timezone.now',return_value=self.start+timedelta(minutes=15)), patch('core.planning_push.send') as send:
            self.assertEqual(deliver(row,{}),'DISABLED')
            send.assert_not_called()

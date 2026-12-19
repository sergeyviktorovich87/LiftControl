"""Read-only, same-response membership snapshot regression."""
from contextlib import nullcontext
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.utils import timezone
from datetime import timedelta

from .models import Building, DutyShift, Elevator, Membership, Organization, Technician, Ticket, TicketEvent


class TicketListMembershipSnapshotTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Синтетическое обслуживание')
        self.user = get_user_model().objects.create_user('snapshot-mechanic')
        self.mechanic = Technician.objects.create(organization=self.org, full_name='Синтетический механик')
        self.member = Membership.objects.create(organization=self.org, user=self.user, technician=self.mechanic, role='MECHANIC')
        now = timezone.now()
        DutyShift.objects.create(organization=self.org, technician=self.mechanic, start=now-timedelta(hours=1),
                                 end=now+timedelta(hours=1), acknowledged_at=now)
        building = Building.objects.create(organization=self.org,address='Учебная улица, 41')
        lift = Elevator.objects.create(organization=self.org,building=building,entrance='1',inventory_number='PERF-1')
        tickets = Ticket.objects.bulk_create([Ticket(organization=self.org,building=building,elevator=lift,title=f'Синтетическая заявка {n}',
            status='NEW' if n % 3 == 0 else 'DONE',priority='ENTRAPMENT' if n % 2 == 0 else 'NORMAL') for n in range(80)])
        TicketEvent.objects.bulk_create([TicketEvent(organization=self.org,ticket=ticket,action='entrapment_acknowledged')
                                         for ticket in tickets if ticket.priority=='ENTRAPMENT'])
        self.client.force_login(self.user)

    def test_exact_response_and_less_work(self):
        def measured():
            count=0
            def record(execute,sql,params,many,context):
                nonlocal count
                count+=1
                return execute(sql,params,many,context)
            with connection.execute_wrapper(record):
                response=self.client.get('/api/tickets/',HTTP_X_ORGANIZATION_ID=str(self.org.pk))
            self.assertEqual(response.status_code,200)
            return response.content,count
        with patch('core.access.ticket_list_membership_snapshot',lambda user:nullcontext()):
            original,original_queries=measured()
        optimized,optimized_queries=measured()
        self.assertEqual(optimized,original)
        self.assertLess(optimized_queries,original_queries//2)
        print(f'LC_LIST_SNAPSHOT rows=80 bytes={len(optimized)} original_queries={original_queries} optimized_queries={optimized_queries}')

    def test_next_request_rereads_membership_after_revocation(self):
        self.assertEqual(self.client.get('/api/tickets/',HTTP_X_ORGANIZATION_ID=str(self.org.pk)).status_code,200)
        Membership.objects.filter(pk=self.member.pk).update(active=False)
        self.assertEqual(self.client.get('/api/tickets/',HTTP_X_ORGANIZATION_ID=str(self.org.pk)).status_code,403)

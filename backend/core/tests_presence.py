from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import MemberPresence, Membership, Organization, Technician


class PresenceTests(TestCase):
    def setUp(self):
        self.org=Organization.objects.create(name='Синтетическое присутствие')
        self.other=Organization.objects.create(name='Другая организация')
        users=get_user_model()
        self.a=users.objects.create_user('presence-admin')
        self.b=users.objects.create_user('presence-mechanic')
        self.adjuster=users.objects.create_user('presence-adjuster')
        technician=Technician.objects.create(organization=self.org,full_name='Механик')
        self.ma=Membership.objects.create(organization=self.org,user=self.a,role='ADMIN')
        self.mb=Membership.objects.create(organization=self.org,user=self.b,role='MECHANIC',technician=technician)
        self.mc=Membership.objects.create(organization=self.org,user=self.adjuster,role='ADJUSTER',can_commissioning=True)
        self.other_b=Membership.objects.create(organization=self.other,user=self.b,role='DISPATCHER')

    def request(self,user,scope,company=None,client=None):
        client=client or APIClient()
        client.force_authenticate(user)
        return client.post('/api/presence/',{'scope':scope},format='json',
            HTTP_X_ORGANIZATION_ID=str((company or self.org).pk))

    def test_scopes_and_fresh_membership(self):
        self.assertEqual(self.request(self.b,'self').status_code,200)
        self.assertEqual(self.request(self.adjuster,'self').status_code,200)
        staff=self.request(self.a,'staff')
        self.assertEqual(staff.status_code,200)
        self.assertEqual(staff['Cache-Control'],'private, no-store')
        self.assertEqual({row['id'] for row in staff.data['rows']},{self.mb.pk,self.mc.pk})
        operations=self.request(self.a,'operations')
        self.assertEqual([row['id'] for row in operations.data['rows']],[self.b.pk])
        commissioning=self.request(self.a,'commissioning')
        self.assertEqual([row['id'] for row in commissioning.data['rows']],[self.adjuster.pk])
        self.assertEqual(self.request(self.b,'staff').status_code,403)
        self.assertEqual(self.request(self.adjuster,'operations').status_code,403)
        self.assertEqual(self.request(self.a,'operations',self.other).status_code,403)
        self.assertEqual(self.request(self.b,'operations',self.other).data['rows'],[])
        Membership.objects.filter(pk=self.mb.pk).update(active=False)
        self.assertEqual(self.request(self.b,'self').status_code,403)
        self.assertEqual(self.request(self.a,'operations').data['rows'],[])

    def test_two_clients_write_cadence_and_server_clock(self):
        now=timezone.now()
        first,second=APIClient(),APIClient()
        for delta,expected,client in [(0,0,first),(15,0,second),(30,30,second),(20,30,first)]:
            with patch('django.utils.timezone.now',return_value=now+timedelta(seconds=delta)):
                response=self.request(self.b,'self',client=client)
            self.assertEqual(response.status_code,200)
            self.assertEqual(MemberPresence.objects.get(member=self.mb).last_seen,now+timedelta(seconds=expected))
        with patch('django.utils.timezone.now',return_value=now+timedelta(seconds=125)):
            response=self.request(self.a,'operations')
        self.assertEqual(response.data['online_for'],90)
        self.assertEqual(response.data['rows'][0]['last_seen'],(now+timedelta(seconds=30)).isoformat())

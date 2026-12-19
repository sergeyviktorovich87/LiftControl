"""Read-only NEW ticket pulse tests; alarm feed and push stay independent."""
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client, TestCase

from .models import Building, Membership, Organization, Ticket


class TicketPulseTests(TestCase):
    def setUp(self):
        self.org=Organization.objects.create(name='Синтетическая организация')
        self.other=Organization.objects.create(name='Другая организация')
        self.reader=get_user_model().objects.create_user('pulse-reader')
        self.writer=get_user_model().objects.create_user('pulse-writer')
        self.adjuster=get_user_model().objects.create_user('pulse-adjuster')
        self.reader_member=Membership.objects.create(organization=self.org,user=self.reader,role='DISPATCHER')
        Membership.objects.create(organization=self.org,user=self.writer,role='DISPATCHER')
        Membership.objects.create(organization=self.org,user=self.adjuster,role='ADJUSTER')
        self.building=Building.objects.create(organization=self.org,address='Учебная улица, 18')
        self.client.force_login(self.reader)
        self.writer_client=Client();self.writer_client.force_login(self.writer)
        self.path='/api/home/ticket-pulse/'

    def get(self,after=None,org=None,client=None):
        return (client or self.client).get(self.path, {'after':after} if after is not None else {},
            HTTP_X_ORGANIZATION_ID=str((org or self.org).pk))

    def test_two_clients_pulse_and_authoritative_alarm_feed(self):
        initial=self.get()
        self.assertEqual(initial.status_code,200)
        self.assertEqual(initial['Cache-Control'],'private, no-store')
        self.assertEqual(initial.json(),{'cursor':0,'items':[],'has_more':False})
        actual=self.writer_client.post('/api/tickets/',{'title':'Синтетическое застревание','building':self.building.pk,'priority':'ENTRAPMENT'},
            content_type='application/json',HTTP_X_ORGANIZATION_ID=str(self.org.pk))
        self.assertEqual(actual.status_code,201,actual.content)
        ident=actual.json()['id']
        first=self.get(0).json()
        self.assertEqual(first,{'cursor':ident,'items':[{'id':ident,'address':self.building.address}],'has_more':False})
        self.assertEqual(self.get(0).json(),first) # retries return same window without side effects
        self.assertEqual(self.get(first['cursor']).json()['items'],[])
        self.assertEqual(self.get(0,client=self.writer_client).json()['items'],[]) # no toast about one's own ticket
        alarm=self.client.get('/api/home/feed/',{'view':'alarms'},HTTP_X_ORGANIZATION_ID=str(self.org.pk))
        self.assertEqual(alarm.status_code,200)
        self.assertEqual(alarm.json()['counts']['alarms'],1)

    def test_bounded_order_scope_closed_and_revocation(self):
        Ticket.objects.create(organization=self.other,title='Вне организации')
        old=Ticket.objects.create(organization=self.org,title='Закрыто',status='DONE')
        baseline=self.get().json()['cursor']
        self.assertEqual(baseline,old.pk)
        Ticket.objects.bulk_create([Ticket(organization=self.org,created_by=self.writer,title=f'Тест №{i}') for i in range(40)])
        first=self.get(baseline).json()
        second=self.get(first['cursor']).json()
        self.assertEqual(len(first['items']),32)
        self.assertTrue(first['has_more'])
        self.assertEqual(len(second['items']),8)
        self.assertFalse(second['has_more'])
        ids=[item['id'] for item in first['items']+second['items']]
        self.assertEqual(ids,sorted(set(ids)))
        self.assertEqual(self.get(second['cursor']).json()['items'],[])
        self.assertEqual(self.get(org=self.other).status_code,403)
        self.assertEqual(self.get('-1').status_code,400)
        restricted=Client();restricted.force_login(self.adjuster)
        self.assertEqual(self.get(client=restricted).status_code,403)
        Membership.objects.filter(pk=self.reader_member.pk).update(active=False)
        self.assertEqual(self.get(baseline).status_code,403)

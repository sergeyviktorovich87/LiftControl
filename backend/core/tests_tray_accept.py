"""Tray HTTP authorization and committed concurrent acceptance regression."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest import skipUnless

from django.contrib.sessions.models import Session
from django.db import close_old_connections, connection, connections
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from . import tests_push_reliability as base
from .models import DutyShift, Membership, Organization, Technician, Ticket, TicketEvent


class TrayAcceptTests(TestCase):
    setUp = base.PushReliabilityTests.setUp
    user = base.PushReliabilityTests.user
    ticket = base.PushReliabilityTests.ticket

    def browser(self, user):
        c=APIClient(enforce_csrf_checks=True)
        self.assertTrue(c.login(username=user.username,password='long-test-password'))
        return c

    def hydrate(self,c,ticket,user):
        q={'organization':self.company.pk,'event':ticket.events.get(action='created').pk,'recipient':user.pk}
        return c.get(f'/api/push/ticket/{ticket.pk}/',q,secure=True)

    def auth(self,c):
        r=c.get('/api/push/action-session/',{'organization':self.company.pk},secure=True)
        self.assertEqual(r.status_code,200,r.data)
        return {'HTTP_X_ORGANIZATION_ID':str(self.company.pk),'HTTP_ORIGIN':'https://testserver','HTTP_X_CSRFTOKEN':r.data['csrf']}

    def post(self,c,ticket,context,headers):
        return c.post(f'/api/tickets/{ticket.pk}/accept/',{'push_context':context},format='json',secure=True,**headers)

    def test_expired_session_wrong_recipient_and_membership(self):
        ticket=self.ticket();c=self.browser(self.worker);h=self.auth(c);shown=self.hydrate(c,ticket,self.worker)
        self.assertTrue(shown.data['can_accept']);context={'recipient':self.worker.pk,'ticket_context':shown.data['accept_context']}
        other=self.user('other','MECHANIC',Technician.objects.create(full_name='Другой механик'))
        c2=self.browser(other);h2=self.auth(c2)
        self.assertEqual(self.hydrate(c2,ticket,self.worker).status_code,403)
        self.assertEqual(self.post(c2,ticket,context,h2).status_code,403)
        self.assertEqual(self.post(c2,ticket,{**context,'recipient':other.pk},h2).status_code,403)
        org=Organization.objects.create(name='Другая организация');Membership.objects.create(organization=org,user=self.worker,role='DISPATCHER')
        self.assertEqual(self.post(c,ticket,context,{**h,'HTTP_X_ORGANIZATION_ID':str(org.pk)}).status_code,404)
        Session.objects.filter(session_key=c.session.session_key).update(expire_date=timezone.now()-timedelta(seconds=1))
        self.assertIn(c.get('/api/push/action-session/',{'organization':self.company.pk},secure=True).status_code,(401,403))
        self.assertIn(self.post(c,ticket,context,h).status_code,(401,403))
        c=self.browser(self.worker);h=self.auth(c);Membership.objects.filter(user=self.worker,organization=self.company).update(active=False)
        self.assertEqual(self.post(c,ticket,context,h).status_code,403)
        ticket.refresh_from_db();self.assertEqual(ticket.status,'NEW');self.assertFalse(ticket.events.filter(action='accepted').exists())

    def test_real_browser_second_request_no_second_accept_and_alarm_stays_unacknowledged(self):
        response=self.client.post('/api/tickets/',{'elevator':self.lift.pk,'title':'Застревание','description':'Тест','priority':'ENTRAPMENT','assigned_to':self.tech.pk},format='json');self.assertEqual(response.status_code,201,response.data)
        ticket=Ticket.objects.get(pk=response.data['id']);c=self.browser(self.worker);h=self.auth(c)
        shown=self.hydrate(c,ticket,self.worker);self.assertEqual(shown.status_code,200,shown.data)
        self.assertTrue(shown.data['can_accept']);ctx={'recipient':self.worker.pk,'ticket_context':shown.data['accept_context']}
        first=self.post(c,ticket,ctx,h);self.assertEqual(first.status_code,200,first.data)
        self.assertEqual(first.data['status'],'IN_PROGRESS');self.assertEqual(first.data['priority'],'ENTRAPMENT')
        self.assertFalse(first.data['entrapment_acknowledged'])
        self.assertTrue(first.data['can_acknowledge_entrapment'])
        self.assertIn(self.post(c,ticket,ctx,h).status_code,(400,403))
        self.assertEqual(ticket.events.filter(action='accepted').count(),1)
        self.assertFalse(ticket.events.filter(action='entrapment_acknowledged').exists())

    def test_call_capability_synthetic_contact(self):
        response=self.client.post('/api/tickets/',{'elevator':self.lift.pk,'title':'Застревание','description':'Тест','priority':'ENTRAPMENT','assigned_to':self.tech.pk},format='json');self.assertEqual(response.status_code,201,response.data)
        t=Ticket.objects.get(pk=response.data['id']);c=self.browser(self.worker)
        for number,allowed in (('+7 (900) 000-00-00',True),('1234567',True),('',False),('123456',False),('^+79000000000',False),('tel:+79000000000',False),('+79000000000#123',False),('１２３４５６７',False),('1234567890123456',False)):
            Ticket.objects.filter(pk=t.pk).update(contact_phone=number)
            r=self.hydrate(c,t,self.worker);self.assertEqual(r.status_code,200,r.data);self.assertIs(r.data['can_call'],allowed,number)
            self.assertNotIn('contact_phone',r.data)
        ordinary=self.ticket();Ticket.objects.filter(pk=ordinary.pk).update(contact_phone='+79000000000')
        self.assertIs(self.hydrate(c,ordinary,self.worker).data['can_call'],False)


@skipUnless(connection.vendor=='postgresql','Committed tray acceptance race requires PostgreSQL')
class PostgreSQLTrayAcceptRace(TransactionTestCase):
    def setUp(self):
        Organization.objects.get_or_create(pk=1,defaults={'name':'Тестовая организация'})
        base.PushReliabilityTests.setUp(self)
    user=base.PushReliabilityTests.user
    ticket=base.PushReliabilityTests.ticket
    browser=TrayAcceptTests.browser
    hydrate=TrayAcceptTests.hydrate
    auth=TrayAcceptTests.auth
    post=TrayAcceptTests.post

    def test_two_current_duty_mechanics_only_one_commits(self):
        # Synthetic overlapping duty shifts exercise the two-authorized-actors
        # race, regardless of the normal scheduling UI's overlap prevention.
        t=self.ticket();t.elevator=None;t.building=None;t.assigned_to=None;t.save()
        other_tech=Technician.objects.create(full_name='Второй механик')
        other=self.user('race-other','MECHANIC',other_tech)
        now=timezone.now()
        for person in (self.tech,other_tech):
            DutyShift.objects.create(organization=self.company,technician=person,start=now-timedelta(hours=1),end=now+timedelta(hours=1))
        barrier=Barrier(2,timeout=10)
        def accept(user):
            close_old_connections()
            try:
                c=self.browser(user);h=self.auth(c);shown=self.hydrate(c,t,user)
                self.assertEqual(shown.status_code,200,shown.data);self.assertTrue(shown.data['can_accept'])
                ctx={'recipient':user.pk,'ticket_context':shown.data['accept_context']}
                barrier.wait()
                return (user.pk,self.post(c,t,ctx,h).status_code)
            finally:
                # Thread-local PostgreSQL connections survive close_old_connections()
                # until CONN_MAX_AGE elapses; close them before test DB teardown.
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(accept,(self.worker,other)))
        self.assertEqual([status for _,status in results].count(200),1,results)
        self.assertTrue(all(status in (200,400,403) for _,status in results),results)
        winner=next(actor for actor,status in results if status==200)
        t.refresh_from_db();self.assertEqual(t.status,'IN_PROGRESS');self.assertEqual(t.events.filter(action='accepted').count(),1)
        self.assertEqual(t.events.get(action='accepted').actor_id,winner)
        self.assertEqual(t.assigned_to_id,Membership.objects.get(user_id=winner,organization=self.company).technician_id)

import re
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature
from rest_framework.test import APIClient

from .models import (
    AuditEvent, Building, Elevator, Membership, Organization, PartRequest, Technician, Ticket,
    WarehouseHolding, WarehouseItem, WarehouseMovement,
)


class Fixtures:
    def setUp(self):
        super().setUp()
        self.org = Organization.objects.create(name='Мегаполис')
        self.other = Organization.objects.create(name='Эверест')
        self.owner, _ = self.person('owner', 'ADMIN')
        self.first, self.tech = self.person('first', 'MECHANIC')
        self.second, _ = self.person('second', 'MECHANIC')
        self.dispatcher, _ = self.person('dispatcher', 'DISPATCHER')
        self.director, _ = self.person('director', 'DIRECTOR')
        self.outsider, self.outside_tech = self.person('outsider', 'MECHANIC', self.other)
        self.item = WarehouseItem.objects.create(organization=self.org, name='Конечник', article='KN-1', on_hand=7)
        self.url = f'/api/warehouse/items/{self.item.code}/'

    def person(self, name, role, organization=None):
        organization = organization or self.org
        user = get_user_model().objects.create_user(name)
        tech = Technician.objects.create(organization=organization, full_name=name) if role == 'MECHANIC' else None
        Membership.objects.create(user=user, organization=organization, role=role, technician=tech)
        return user, tech

    def request(self, user, method, url, data=None, organization=None):
        client = APIClient()
        client.force_authenticate(user)
        return getattr(client, method)(url, data=data, format='json',
                                       HTTP_X_ORGANIZATION_ID=str((organization or self.org).pk))

    def move(self, user, kind, expected=200, **details):
        details.setdefault('token', str(uuid4()))
        response = self.request(user, 'post', self.url+'operations/', {'kind':kind, **details})
        self.assertEqual(response.status_code,expected,response.content)
        return response.json()


class WarehouseTests(Fixtures, TestCase):
    def test_chat_share_keeps_original_snapshot_and_checks_organization(self):
        chat = '/api/chat/'
        code = str(self.item.code)
        payload = {'warehouse_item': code, 'client_id': str(uuid4())}
        response = self.request(self.first, 'post', chat, payload)
        self.assertEqual(response.status_code, 201, response.content)
        original = response.json()
        self.assertEqual(original['reference'], {
            'kind': 'warehouse', 'code': code, 'title': 'Конечник', 'article': 'KN-1', 'available': 7,
        })
        other = self.request(self.outsider, 'post', chat, payload, organization=self.other)
        self.assertEqual(other.status_code, 400, other.content)
        detail = f"{chat}{original['id']}/"
        self.assertEqual(self.request(self.outsider, 'get', detail, organization=self.other).status_code, 404)
        self.assertEqual(self.request(self.second, 'get', detail).json()['reference'], original['reference'])

        WarehouseItem.objects.filter(pk=self.item.pk).update(on_hand=0)
        self.assertEqual(self.request(self.owner, 'delete', self.url).status_code, 204)
        self.assertEqual(self.request(self.second, 'get', self.url).status_code, 404)
        retry = self.request(self.first, 'post', chat, payload)
        self.assertEqual(retry.status_code, 201, retry.content)
        self.assertEqual(retry.json()['id'], original['id'])
        self.assertEqual(retry.json()['reference'], original['reference'])
        archived = self.request(self.first, 'post', chat, {'warehouse_item': code})
        self.assertEqual(archived.status_code, 400)


    def test_staff_archive_requires_cleared_holdings(self):
        self.move(self.first, 'take', quantity=3)
        archive = f'/api/technicians/{self.tech.pk}/archive/'
        payload = {'reason': 'Сотрудник увольняется'}
        response = self.request(self.owner, 'post', archive, payload)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('числятся запчасти', str(response.json()))
        self.tech.refresh_from_db()
        self.item.refresh_from_db()
        self.assertTrue(self.tech.active)
        self.assertTrue(Membership.objects.get(technician=self.tech).active)
        self.assertEqual(WarehouseHolding.objects.get(item=self.item, technician=self.tech).quantity, 3)
        self.assertEqual(self.item.on_hand, 4)
        self.assertEqual(WarehouseMovement.objects.filter(item=self.item).count(), 1)
        self.assertFalse(AuditEvent.objects.filter(organization=self.org, action='technician.archived', object_id=str(self.tech.pk)).exists())
        self.move(self.first, 'return', quantity=3)
        response = self.request(self.owner, 'post', archive, payload)
        self.assertEqual(response.status_code, 200, response.content)
        self.tech.refresh_from_db()
        self.assertFalse(self.tech.active)
        self.assertFalse(Membership.objects.get(technician=self.tech).active)
        self.assertTrue(AuditEvent.objects.filter(organization=self.org, action='technician.archived', object_id=str(self.tech.pk)).exists())

    def test_urgent_account_deactivation_is_independent_of_holdings(self):
        self.move(self.first, 'take', quantity=3)
        member = Membership.objects.get(technician=self.tech)
        response = self.request(self.owner, 'patch', f'/api/organizations/members/{member.pk}/', {'active': False})
        self.assertEqual(response.status_code, 200, response.content)
        member.refresh_from_db()
        self.tech.refresh_from_db()
        self.assertFalse(member.active)
        self.assertTrue(self.tech.active)
        self.assertEqual(WarehouseHolding.objects.get(item=self.item, technician=self.tech).quantity, 3)
        self.move(self.first, 'return', expected=403, quantity=3)

    def test_self_issue_and_return_with_idempotency(self):
        token = str(uuid4())
        original = self.move(self.first,'take',quantity=3,token=token)
        duplicate = self.move(self.first,'take',quantity=3,token=token)
        self.assertEqual(original['movement']['id'],duplicate['movement']['id'])
        self.assertEqual(original['item']['mine'],3)
        self.move(self.first,'take',409,quantity=2,token=token)
        second = self.move(self.second,'take',quantity=4)
        self.assertEqual(second['item']['available'],0)
        self.move(self.second,'take',409,quantity=1)
        self.move(self.first,'return',409,quantity=4)
        returned = self.move(self.first,'return',quantity=1)
        self.assertEqual((returned['item']['mine'],returned['item']['available']),(2,1))
        rows = self.request(self.first,'get','/api/warehouse/movements/').json()['results']
        self.assertEqual([row['kind'] for row in rows],['return','take'])

    def test_permissions_and_organization_qr(self):
        self.assertEqual(self.request(self.outsider,'get',self.url,organization=self.other).status_code,404)
        self.assertEqual(self.request(self.outsider,'get',self.url).status_code,403)
        self.assertEqual(self.request(self.outsider,'post',self.url+'operations/',
                         {'token':str(uuid4()),'kind':'take','quantity':1},organization=self.other).status_code,404)
        self.move(self.dispatcher,'take',403,quantity=1)
        self.move(self.first,'receive',403,quantity=2)
        self.assertEqual(self.request(self.first,'patch',self.url,{'name':'Другое'}).status_code,403)
        self.assertEqual(self.request(self.owner,'post','/api/warehouse/',{'name':'Дубль','article':'kn-1'}).status_code,400)

    def test_forward_schema_accepts_legacy_membership_insert_without_permission_column(self):
        # Emulate old code writing after an app rollback (no reverse migration).
        from django.db import connection
        user = get_user_model().objects.create_user('legacy-membership')
        table = connection.ops.quote_name(Membership._meta.db_table)
        with connection.cursor() as cursor:
            cursor.execute(f'INSERT INTO {table} (user_id, organization_id, role, active, can_commissioning) '
                           'VALUES (%s, %s, %s, %s, %s)',
                           [user.pk,self.org.pk,Membership.Role.DISPATCHER,True,False])
        self.assertFalse(Membership.objects.get(user=user,organization=self.org).can_warehouse_receive)

    def test_receipt_authority_never_falls_back_to_another_organization(self):
        from .warehouse import can_receive
        # The same mechanic has a warehouse right only in the second company.
        foreign_tech = Technician.objects.create(organization=self.other, full_name='Персонал другой компании')
        Membership.objects.create(user=self.first, organization=self.other, technician=foreign_tech,
                                  role=Membership.Role.MECHANIC, can_warehouse_receive=True)
        self.first._organization_id = self.other.pk
        self.assertTrue(can_receive(self.first,self.other.pk))
        self.assertFalse(can_receive(self.first,self.org.pk))

        # Likewise, being an administrator elsewhere does not authorize receipt.
        Membership.objects.create(user=self.director, organization=self.other, role=Membership.Role.ADMIN)
        self.director._organization_id = self.other.pk
        self.assertTrue(can_receive(self.director,self.other.pk))
        self.assertFalse(can_receive(self.director,self.org.pk))
        self.assertTrue(can_receive(self.owner,self.org.pk))
        self.assertFalse(can_receive(self.owner,self.other.pk))
        self.owner.is_superuser = True
        self.assertTrue(can_receive(self.owner,self.other.pk))

    def test_admin_can_grant_and_revoke_only_scoped_warehouse_receipt(self):
        member = Membership.objects.get(user=self.first,organization=self.org)
        access = f'/api/organizations/members/{member.pk}/'
        receipt = {'kind':'receive','quantity':3,'token':str(uuid4())}
        self.assertEqual(self.request(self.first,'post',self.url+'operations/',receipt).status_code,403)
        self.assertEqual(self.request(self.director,'patch',access,{'can_warehouse_receive':True}).status_code,403)
        granted = self.request(self.owner,'patch',access,{'can_warehouse_receive':True,'expected_can_warehouse_receive':False})
        self.assertEqual(granted.status_code,200,granted.content)
        self.assertEqual(granted.json()['role'],'MECHANIC')
        self.assertTrue(granted.json()['can_warehouse_receive'])
        catalog = self.request(self.first,'get','/api/warehouse/').json()
        self.assertTrue(catalog['can_receive'])
        self.assertFalse(catalog['can_manage'])
        self.assertEqual(self.request(self.outsider,'post',self.url+'operations/',receipt,organization=self.other).status_code,404)
        foreign = WarehouseItem.objects.create(organization=self.other,name='Чужой',article='OTHER-1')
        self.assertEqual(self.request(self.first,'post',f'/api/warehouse/items/{foreign.code}/operations/',receipt).status_code,404)
        self.assertEqual(self.request(self.first,'post','/api/warehouse/',{'name':'Новая','article':'NEW-1'}).status_code,403)
        self.assertEqual(self.request(self.first,'patch',self.url,{'name':'Изменение'}).status_code,403)
        self.move(self.first,'count',403,quantity=8,revision=0,note='Пересчёт')
        result = self.request(self.first,'post',self.url+'operations/',receipt)
        self.assertEqual(result.status_code,200,result.content)
        self.assertEqual(result.json()['item']['on_hand'],10)
        replay = self.request(self.first,'post',self.url+'operations/',receipt)
        self.assertEqual(replay.json()['movement']['id'],result.json()['movement']['id'])
        movement = self.request(self.first,'get','/api/warehouse/movements/').json()['results'][0]
        self.assertEqual((movement['actor'],movement['quantity'],movement['kind']),('first',3,'receive'))
        self.assertTrue(movement['created_at'])
        self.assertEqual(self.request(self.owner,'patch',access,{'can_warehouse_receive':False,'expected_can_warehouse_receive':True}).status_code,200)
        self.assertEqual(self.request(self.first,'post',self.url+'operations/',receipt).status_code,403)
        self.move(self.first,'receive',403,quantity=1)
        self.assertFalse(self.request(self.first,'get','/api/warehouse/').json()['can_receive'])
        self.assertEqual(WarehouseMovement.objects.filter(item=self.item).count(),1)
        self.item.refresh_from_db()
        self.assertEqual(self.item.on_hand,10)

    def test_routine_member_edit_never_reissues_revoked_warehouse_right(self):
        second_admin, _ = self.person('second-admin','ADMIN')
        member = Membership.objects.get(user=self.first,organization=self.org)
        access = f'/api/organizations/members/{member.pk}/'
        Membership.objects.filter(pk=member.pk).update(can_warehouse_receive=True)
        self.assertEqual(self.request(self.owner,'patch',access,{
            'can_warehouse_receive':False,'expected_can_warehouse_receive':True,
        }).status_code,200)
        # A second admin's form was open with the old checked value, but
        # only another field was changed and is sent.
        changed = self.request(second_admin,'patch',access,{'can_commissioning':True})
        self.assertEqual(changed.status_code,200,changed.content)
        self.assertTrue(changed.json()['can_commissioning'])
        self.assertFalse(changed.json()['can_warehouse_receive'])
        stale = self.request(second_admin,'patch',access,{
            'can_warehouse_receive':True,'expected_can_warehouse_receive':True,
        })
        self.assertEqual(stale.status_code,409,stale.content)
        member.refresh_from_db()
        self.assertTrue(member.can_commissioning)
        self.assertFalse(member.can_warehouse_receive)

    def test_label_is_one_a4_page_available_only_to_warehouse_admin(self):
        path = self.url+'label.pdf'
        self.assertEqual(self.request(self.first,'get',path).status_code,403)
        self.assertEqual(self.request(self.director,'get',path).status_code,403)
        self.assertEqual(self.request(self.owner,'get',path).status_code,404)
        self.assertEqual(self.request(self.owner,'post',self.url+'qr/').status_code,200)
        response = self.request(self.owner,'get',path)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response['Content-Type'],'application/pdf')
        self.assertTrue(response['Content-Disposition'].startswith('inline'))
        document = b''.join(response.streaming_content)
        self.assertEqual(len(re.findall(rb'/Type\s*/Page\b',document)),1)
        self.assertIn(b'/MediaBox [ 0 0 595.2756 841.8898 ]',document)

    def test_qr_is_created_once_and_its_code_survives_card_edits(self):
        path = self.url+'qr/'
        self.assertFalse(self.request(self.owner,'get',self.url).json()['qr_created'])
        self.assertEqual(self.request(self.first,'post',path).status_code,403)
        self.assertEqual(self.request(self.owner,'post',path,organization=self.other).status_code,403)
        for _ in range(2):
            response = self.request(self.owner,'post',path)
            self.assertEqual(response.status_code,200,response.content)
            self.assertTrue(response.json()['qr_created'])
            self.assertEqual(response.json()['code'],str(self.item.code))
        updated = self.request(self.owner,'patch',self.url,{'name':'Конечник исправленный'})
        self.assertTrue(updated.json()['qr_created'])
        self.assertEqual(updated.json()['code'],str(self.item.code))
        self.assertEqual(AuditEvent.objects.filter(action='warehouse.item.qr.create',
                                                  object_id=str(self.item.pk)).count(),1)

    def test_delete_requires_admin_and_zero_balance_and_preserves_history(self):
        self.assertEqual(self.request(self.first,'delete',self.url).status_code,403)
        self.assertEqual(self.request(self.director,'delete',self.url).status_code,403)
        self.assertEqual(self.request(self.owner,'delete',self.url).status_code,409)
        self.move(self.first,'take',quantity=7)
        self.assertEqual(self.request(self.owner,'delete',self.url).status_code,409)
        self.move(self.first,'return',quantity=7)
        reserve = PartRequest.objects.create(organization=self.org,part='Конечник',requested_by=self.first,quantity=1)
        self.move(self.owner,'reserve',request=reserve.pk)
        self.assertEqual(self.request(self.owner,'delete',self.url).status_code,409)
        self.move(self.owner,'release',request=reserve.pk)
        self.item.refresh_from_db()
        self.move(self.owner,'count',quantity=0,revision=self.item.revision,note='Нулевой фактический остаток')
        self.assertEqual(self.request(self.owner,'post',self.url+'qr/').status_code,200)
        for _ in range(2):
            self.assertEqual(self.request(self.owner,'delete',self.url).status_code,204)
        self.item.refresh_from_db()
        self.assertIsNotNone(self.item.deleted_at)
        self.assertEqual(AuditEvent.objects.filter(action='warehouse.item.delete',
                                                  object_id=str(self.item.pk)).count(),1)
        self.assertFalse(self.request(self.owner,'get','/api/warehouse/').json()['items'])
        self.assertEqual(self.request(self.first,'get',self.url).status_code,404)
        self.assertEqual(self.request(self.owner,'get',self.url+'label.pdf').status_code,404)
        self.move(self.owner,'receive',404,quantity=1)
        history = self.request(self.owner,'get','/api/warehouse/movements/').json()['results']
        self.assertEqual([row['kind'] for row in history],['count','release','reserve','return','take'])
        self.assertTrue(all(row['item']==self.item.pk for row in history))
        replacement = self.request(self.owner,'post','/api/warehouse/',{'name':'Другой конечник','article':'KN-1'})
        self.assertEqual(replacement.status_code,201,replacement.content)
        self.assertNotEqual(replacement.json()['code'],str(self.item.code))

    def test_only_admin_changes_catalog_counts_and_request_statuses(self):
        for staff in (self.first, self.director):
            stock = self.request(staff,'get','/api/warehouse/').json()
            self.assertFalse(stock['can_manage'])
            self.assertFalse(self.request(staff,'get','/api/me/').json()['can_manage_part_requests'])
            self.assertEqual(self.request(staff,'post','/api/warehouse/',{'name':'Деталь','article':'NEW'}).status_code,403)
            self.move(staff,'receive',403,quantity=2)
            self.move(staff,'count',403,quantity=6,revision=0,note='Сверка')
            submitted = self.request(staff,'post','/api/parts/',{'part':'Новый запрос','quantity':1})
            self.assertEqual(submitted.status_code,201,submitted.content)
            url = f"/api/parts/{submitted.json()['id']}/"
            self.assertEqual(self.request(staff,'patch',url,{'status':'APPROVED'}).status_code,400)
            self.assertEqual(self.request(self.owner,'patch',url,{'status':'APPROVED'}).status_code,200)
            self.assertEqual(self.request(staff,'patch',url,{'status':'NEW'}).status_code,400)
        self.assertTrue(self.request(self.owner,'get','/api/me/').json()['can_manage_part_requests'])

    def test_transfer_changes_only_personal_balances_and_is_visible_to_both_mechanics(self):
        recipient = self.second.memberships.get(organization=self.org).technician
        self.move(self.first,'take',quantity=3)
        token = str(uuid4())
        moved = self.move(self.first,'transfer',quantity=2,technician=recipient.pk,token=token)
        duplicate = self.move(self.first,'transfer',quantity=2,technician=recipient.pk,token=token)
        self.assertEqual(moved['movement']['id'],duplicate['movement']['id'])
        self.assertEqual((moved['item']['on_hand'],moved['item']['held'],moved['item']['mine']),(4,3,1))
        self.assertEqual(moved['movement']['source_technician'],self.tech.full_name)
        self.assertEqual(moved['movement']['technician'],recipient.full_name)
        self.move(self.first,'transfer',409,quantity=2,technician=recipient.pk)
        self.move(self.first,'transfer',404,quantity=1,technician=self.tech.pk)
        self.move(self.first,'transfer',404,quantity=1,technician=self.outside_tech.pk)
        self.move(self.director,'transfer',403,quantity=1,technician=recipient.pk)
        for staff in (self.first,self.second):
            personal = self.request(staff,'get','/api/warehouse/movements/').json()['results']
            self.assertEqual(personal[0]['id'],moved['movement']['id'])
        self.assertEqual(self.request(self.second,'get',self.url).json()['mine'],2)
        targets = self.request(self.first,'get','/api/warehouse/').json()['transfer_targets']
        self.assertEqual([row['id'] for row in targets],[recipient.pk])

    def test_reservation_claim_and_cancel_in_old_requests(self):
        part = PartRequest.objects.create(organization=self.org,part='Конечник',requested_by=self.first,quantity=2)
        held = self.move(self.owner,'reserve',request=part.pk)
        self.assertEqual((held['item']['reserved'],held['item']['available']),(2,5))
        self.move(self.second,'take',409,quantity=6)
        self.move(self.second,'claim',403,request=part.pk)
        self.assertEqual(self.request(self.owner,'patch',f'/api/parts/{part.pk}/',{'status':'ISSUED'}).status_code,400)
        self.move(self.first,'claim',403,request=part.pk)
        self.move(self.owner,'claim',request=part.pk)
        part.refresh_from_db()
        self.assertEqual(part.status,'ISSUED')
        other = PartRequest.objects.create(organization=self.org,part='Конечник',requested_by=self.first,quantity=3)
        self.move(self.owner,'reserve',request=other.pk)
        self.assertEqual(self.request(self.owner,'patch',f'/api/parts/{other.pk}/',{'status':'CANCELED'}).status_code,200)
        self.item.refresh_from_db()
        self.assertEqual(self.item.reserved,0)
        self.assertEqual(WarehouseMovement.objects.first().kind,'release')

    def test_count_and_installation_on_a_specific_lift(self):
        building = Building.objects.create(organization=self.org,name='Дом',address='Амурская, 1')
        primary,second,extra,other = [Elevator.objects.create(organization=self.org,building=building,
                                      factory_number=str(i)) for i in range(1,5)]
        ticket = Ticket.objects.create(organization=self.org,elevator=primary,second_elevator=second,
                                       title='Ремонт',assigned_to=self.tech,status=Ticket.Status.IN_PROGRESS)
        ticket.extra_elevators.add(extra)
        self.move(self.first,'take',quantity=3)
        self.move(self.owner,'count',409,quantity=5,revision=0,note='Сверка')
        self.item.refresh_from_db()
        corrected = self.move(self.owner,'count',quantity=5,revision=self.item.revision,note='Сверка')
        self.assertEqual(corrected['movement']['quantity'],1)
        self.move(self.second,'install',403,ticket=ticket.pk,elevator=extra.pk,quantity=1)
        self.move(self.first,'install',400,ticket=ticket.pk,elevator=other.pk,quantity=1)
        installed = self.move(self.first,'install',ticket=ticket.pk,elevator=extra.pk,quantity=1)
        self.assertEqual(installed['item']['mine'],2)
        for key,value in [('ticket',ticket.pk),('elevator',extra.pk)]:
            response = self.request(self.first,'get',f'/api/warehouse/movements/?{key}={value}')
            self.assertEqual(response.status_code,200,response.content)
            self.assertEqual([row['id'] for row in response.json()['results']],[installed['movement']['id']])


class WarehouseConcurrencyTests(Fixtures, TransactionTestCase):

    @skipUnlessDBFeature('has_select_for_update')
    def test_staff_archive_and_take_serialize(self):
        start = Barrier(2)
        archive = f'/api/technicians/{self.tech.pk}/archive/'
        def send(user, url, data):
            try:
                start.wait(timeout=10)
                return self.request(user, 'post', url, data).status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            archive_result = pool.submit(send, self.owner, archive, {'reason':'Сотрудник увольняется'})
            take_result = pool.submit(send, self.first, self.url+'operations/', {'token':str(uuid4()),'kind':'take','quantity':3})
            archive_status, take_status = archive_result.result(), take_result.result()
        self.assertIn((archive_status,take_status), [(200,403),(400,200)])
        self.tech.refresh_from_db()
        self.item.refresh_from_db()
        member = Membership.objects.get(technician=self.tech)
        if archive_status == 200:
            self.assertFalse(self.tech.active)
            self.assertFalse(member.active)
            self.assertEqual(self.item.on_hand,7)
            self.assertFalse(WarehouseHolding.objects.filter(technician=self.tech,quantity__gt=0).exists())
            self.assertFalse(WarehouseMovement.objects.filter(item=self.item).exists())
        else:
            self.assertTrue(self.tech.active)
            self.assertTrue(member.active)
            self.assertEqual(self.item.on_hand,4)
            self.assertEqual(WarehouseHolding.objects.get(item=self.item,technician=self.tech).quantity,3)
            self.assertEqual(WarehouseMovement.objects.filter(item=self.item).count(),1)

    @skipUnlessDBFeature('has_select_for_update')
    def test_last_part_cannot_be_taken_twice(self):
        self.item.on_hand = 1
        self.item.save(update_fields=['on_hand'])
        start = Barrier(2)

        def take(user):
            try:
                start.wait(timeout=10)
                return self.request(user,'post',self.url+'operations/',
                                    {'token':str(uuid4()),'kind':'take','quantity':1}).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(take,(self.first,self.second)))
        self.assertEqual(sorted(result),[200,409])
        self.assertEqual(WarehouseHolding.objects.filter(quantity=1).count(),1)
        self.assertEqual(WarehouseMovement.objects.count(),1)

    @skipUnlessDBFeature('has_select_for_update')
    def test_receive_and_delete_serialize_for_an_empty_card(self):
        self.item.on_hand = 0
        self.item.save(update_fields=['on_hand'])
        start = Barrier(2)

        def send(method, url, data=None):
            try:
                start.wait(timeout=10)
                return self.request(self.owner, method, url, data).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            delete = pool.submit(send, 'delete', self.url)
            receive = pool.submit(send, 'post', self.url+'operations/',
                                  {'token':str(uuid4()),'kind':'receive','quantity':1})
            outcome = (delete.result(), receive.result())
        self.item.refresh_from_db()
        self.assertIn(outcome, [(204,404), (409,200)])
        if self.item.deleted_at:
            self.assertEqual(self.item.on_hand,0)
            self.assertFalse(WarehouseMovement.objects.exists())
        else:
            self.assertEqual(self.item.on_hand,1)
            self.assertEqual(WarehouseMovement.objects.count(),1)

from tempfile import TemporaryDirectory
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import (
    Building, ChatMessage, Document, Elevator, LiftDocument, LiftDocumentFolder, Membership,
    MediaAsset, MediaLink, NotificationInbox, Organization, PartPhoto, PartRequest, Technician,
    Ticket, TicketPhoto, WarehouseItem,
)


class DispatcherScopeTests(TestCase):
    def setUp(self):
        self.company = Organization.objects.create(name='Dispatcher fixture')
        self.other = Organization.objects.create(name='Different fixture')
        self.dispatcher = get_user_model().objects.create_user('restricted-dispatcher')
        self.admin = get_user_model().objects.create_user('dispatcher-fixture-admin')
        self.mechanic = get_user_model().objects.create_user('dispatcher-fixture-mechanic')
        self.tech = Technician.objects.create(organization=self.company, full_name='Fixture mechanic')
        for user, company, role, tech in (
            (self.dispatcher, self.company, 'DISPATCHER', None),
            (self.admin, self.company, 'ADMIN', None),
            (self.mechanic, self.company, 'MECHANIC', self.tech),
            (self.dispatcher, self.other, 'ADMIN', None),
        ):
            Membership.objects.create(user=user, organization=company, role=role, technician=tech)
        self.building = Building.objects.create(organization=self.company, address='Synthetic address')
        self.lift = Elevator.objects.create(organization=self.company, building=self.building,
                                             next_inspection_on=timezone.localdate())
        self.stock = WarehouseItem.objects.create(organization=self.company, name='Synthetic hidden stock', article='HIDDEN1')
        self.part = PartRequest.objects.create(organization=self.company, part='Synthetic hidden part',
                                               quantity=1, requested_by=self.admin)
        self.doc = Document.objects.create(organization=self.company, title='Synthetic hidden instructions', file='manual.pdf')
        folder = LiftDocumentFolder.objects.create(organization=self.company, name='Synthetic linked folder')
        folder.elevators.add(self.lift)
        self.lift_doc = LiftDocument.objects.create(organization=self.company, elevator=self.lift, folder=folder,
            category='INSPECTION', title='Synthetic hidden inspection', file='inspection.pdf')

    def request(self, method, path, body=None, *, user=None, company=None):
        client = APIClient()
        client.force_authenticate(user or self.dispatcher)
        return getattr(client, method)('/api/'+path, body, format='json',
                                       HTTP_X_ORGANIZATION_ID=str((company or self.company).pk))

    def test_denies_warehouse_documents_and_direct_file_routes_without_hiding_ticket_lookups(self):
        item = f'warehouse/items/{self.stock.code}/'
        for path in ('warehouse/', 'warehouse/movements/', item, item+'photo/', item+'label.pdf',
                     'parts/', f'parts/{self.part.pk}/', 'documents/', 'documents.json',
                     f'documents/{self.doc.pk}/download/?preview=1', 'document-folders/',
                     f'elevators/{self.lift.pk}/documents/', f'elevators/{self.lift.pk}/documents.json',
                     f'lift-document-folders/?elevator={self.lift.pk}', 'lift-documents/',
                     f'lift-documents/{self.lift_doc.pk}/pdf/', f'maintenance/{self.lift.pk}/journal/',
                     f'maintenance/{self.lift.pk}/journal/pdf/'):
            with self.subTest(path=path):
                self.assertEqual(self.request('get',path).status_code,403)
        for path, body in (('warehouse/', {'name':'Another','article':'NEW'}),
                           (item+'operations/', {'kind':'receive','quantity':1,'token':str(uuid4())}),
                           ('parts/', {'part':'Another','quantity':1}),
                           ('document-folders/', {'action':'create','name':'Another'})):
            self.assertEqual(self.request('post',path,body).status_code,403)
        self.assertEqual(self.request('patch',f'documents/{self.doc.pk}/',{'title':'New'}).status_code,403)
        self.assertEqual(self.request('get','buildings/').status_code,200)
        self.assertEqual(self.request('get','elevators/').status_code,200)
        info = self.request('get',f'lift-inspections/{self.lift.pk}/')
        self.assertEqual(info.status_code,200,info.data)
        self.assertTrue(info.data['date'])
        self.assertEqual(info.data['acts'],[])
        self.assertFalse(self.request('get','me/').data['can_access_documentation'])
        self.assertFalse(self.request('get','me/').data['can_access_warehouse'])
        self.assertTrue(self.request('get','me/',company=self.other).data['can_access_warehouse'])
        self.assertEqual(self.request('get','warehouse/',company=self.other).status_code,200)
        self.assertEqual(self.request('get','warehouse/',user=self.mechanic).status_code,200)
        self.assertEqual(self.request('get','document-folders/',user=self.mechanic).status_code,200)
        self.assertTrue(self.request('get',f'lift-inspections/{self.lift.pk}/',user=self.admin).data['acts'])

    def test_dispatcher_can_create_and_reassign_tickets_and_read_ticket_photo(self):
        for priority in ('NORMAL','ENTRAPMENT'):
            result = self.request('post','tickets/',{
                'building':self.building.pk,'elevator':self.lift.pk,'title':'Synthetic call','priority':priority,
            })
            self.assertEqual(result.status_code,201,result.data)
            pk = result.data['id']
            result = self.request('post',f'tickets/{pk}/assign/',{
                'assigned_to':self.tech.pk,'reason':'Synthetic dispatcher assignment',
            })
            self.assertEqual(result.status_code,200,getattr(result,'data',None))
            self.assertEqual(result.data['assigned_to'],self.tech.pk)
            self.assertEqual(self.request('get',f'tickets/{pk}/history/').status_code,200)
            self.assertIsNotNone(result.data.get('delivery'))
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(self.settings(MEDIA_ROOT=folder.name))
        photo = TicketPhoto.objects.create(organization=self.company,ticket_id=pk,uploaded_by=self.admin,
            file=SimpleUploadedFile('sample.jpg', b'synthetic ticket attachment', content_type='image/jpeg'))
        detail = self.request('get',f'tickets/{pk}/')
        attachment = next(row for row in detail.data['photos'] if row['id'] == photo.pk)
        client = APIClient()
        client.force_authenticate(self.dispatcher)
        result = client.get(attachment['url'])
        self.assertEqual(result.status_code,200)
        self.assertEqual(b''.join(result.streaming_content),b'synthetic ticket attachment')

    def test_preserves_chat_text_and_reply_without_warehouse_or_part_metadata(self):
        hidden = ChatMessage.objects.create(organization=self.company,author=self.admin, body='',
            warehouse_snapshot={'title':'Synthetic hidden stock','code':str(self.stock.code)})
        linked = ChatMessage.objects.create(organization=self.company,author=self.admin,body='Keep text',
                                            linked_part=self.part,reply_to=hidden)
        notice = NotificationInbox.objects.create(organization=self.company,user=self.dispatcher,event_type='team_chat',
            event_id=hidden.pk,target_type='chat',target_id=hidden.pk,kind='message',title='Chat',body=hidden.text_summary)
        result = self.request('get',f'chat/{linked.pk}/')
        self.assertEqual(result.status_code,200,result.data)
        self.assertEqual(result.data['body'],'Keep text')
        self.assertIsNone(result.data['reference'])
        self.assertIsNone(result.data['linked_part'])
        self.assertNotIn('Synthetic hidden stock',result.data['reply']['body'])
        self.assertIsNone(self.request('get',f'chat/{hidden.pk}/').data['reference'])
        self.assertEqual(self.request('get',f'chat/{hidden.pk}/',user=self.admin).data['reference']['kind'],'warehouse')
        out = self.request('get',f'push/inbox/{notice.pk}/')
        self.assertEqual(out.status_code,200,out.data)
        self.assertNotIn('Synthetic hidden stock',out.data['body'])
        self.assertEqual(self.request('post','chat/',{'warehouse_item':str(self.stock.code)}).status_code,403)
        self.assertEqual(self.request('post','chat/',{'linked_part':self.part.pk}).status_code,403)
        self.assertEqual(self.request('post','chat/',{'body':'Synthetic ordinary text'}).status_code,201)

    def test_generic_media_route_does_not_expose_standalone_stock_photos(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(self.settings(MEDIA_ROOT=folder.name))
        asset = MediaAsset.objects.create(organization=self.company, uploaded_by=self.admin,
            original_name='stock.jpg', file=SimpleUploadedFile('stock.jpg',b'synthetic',content_type='image/jpeg'),
            content_type='image/jpeg', size=9, sha256='d'*64)
        PartPhoto.objects.create(organization=self.company,part=self.part,asset=asset,uploaded_by=self.admin)
        self.assertEqual(self.request('get',f'media/{asset.pk}/download/').status_code,404)
        self.assertEqual(self.request('get','media/').data['count'],0)
        self.assertEqual(self.request('get',f'media/{asset.pk}/download/',user=self.admin).status_code,200)
        result = self.request('post','media/uploads/',{
            'upload_id':str(uuid4()), 'kind':'chat', 'message_key':str(uuid4()), 'linked_part':self.part.pk,
        })
        self.assertEqual(result.status_code,403)
        ticket = Ticket.objects.create(organization=self.company,elevator=self.lift,title='Synthetic ticket')
        MediaLink.objects.create(asset=asset,ticket=ticket,created_by=self.admin)
        self.assertEqual(self.request('get',f'media/{asset.pk}/download/').status_code,200)

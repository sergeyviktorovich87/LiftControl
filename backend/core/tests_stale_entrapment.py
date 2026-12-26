from . import tests_ticket_corrections as fixture
from django.test import TestCase
from .models import Elevator, Ticket


class StaleEntrapmentTests(TestCase):
    setUp = fixture.TicketCorrectionTests.setUp
    login = fixture.TicketCorrectionTests.login
    ticket = fixture.TicketCorrectionTests.ticket
    correct = fixture.TicketCorrectionTests.correct
    def test_corrected_location_rejects_stale_release_and_false_alarm(self):
        cases = (
            ('complete', {'work_description':'Люди освобождены', 'people_released':True}),
            ('transfer-to-repair', {'description':'Нужен ремонт', 'people_released':True}),
            ('change-type', {'priority':'NORMAL','reason':'Требуется ремонт','people_released':True}),
            ('cancel', {'reason':'Ложная тревога','outcome':'false_alarm'}),
        )
        other_lift = Elevator.objects.create(organization=self.org, building=self.lift.building, factory_number='ACTUAL-B')
        for action, body in cases:
            with self.subTest(action=action):
                self.login(self.owner)
                ticket=self.ticket(status='IN_PROGRESS', priority='ENTRAPMENT')
                stamp=ticket.updated_at.isoformat()
                correction=self.correct(ticket,elevator=other_lift.pk)
                self.assertEqual(correction.status_code,200,correction.data)
                ticket.refresh_from_db()
                self.assertNotEqual(stamp,ticket.updated_at.isoformat())
                self.assertTrue(ticket.events.filter(action='escalated').exists())
                result=self.client.post(f'/api/tickets/{ticket.pk}/{action}/',
                    {**body,'expected_updated_at':stamp},format='json')
                self.assertEqual(result.status_code,409,result.data)
                ticket.refresh_from_db()
                self.assertEqual((ticket.status,ticket.priority,ticket.elevator_id),
                    ('IN_PROGRESS','ENTRAPMENT',other_lift.pk))
                self.assertFalse(ticket.events.filter(action__in=['completed','canceled','type_changed','repair_requested']).exists())
                result=self.client.post(f'/api/tickets/{ticket.pk}/{action}/',
                    {**body,'expected_updated_at':ticket.updated_at.isoformat()},format='json')
                self.assertEqual(result.status_code,200,result.data)

    def test_missing_stamp_and_offline_complete_cannot_resolve_entrapment(self):
        import uuid
        from django.utils import timezone
        from .models import MobileSyncReceipt
        ticket=self.ticket(status='IN_PROGRESS',priority='ENTRAPMENT')
        cases=[
            ('complete',{'work_description':'Люди освобождены','people_released':True}),
            ('transfer-to-repair',{'description':'Нужен ремонт','people_released':True}),
            ('change-type',{'priority':'NORMAL','reason':'Требуется ремонт','people_released':True}),
            ('cancel',{'reason':'Ложная тревога','outcome':'false_alarm'}),
        ]
        for action,body in cases:
            for stamp in ({},{'expected_updated_at':None},{'expected_updated_at':'bad'}):
                response=self.client.post(f'/api/tickets/{ticket.pk}/{action}/',{**body,**stamp},format='json')
                self.assertEqual(response.status_code,409,response.data)
        self.login(self.worker)
        op={'id':str(uuid.uuid4()),'type':'complete','ticket':ticket.pk,
            'occurred_at':timezone.now().isoformat(),
            'body':{'work_description':'Люди освобождены','people_released':True}}
        path='/api/mobile/sync/'
        self.assertEqual(self.client.post(path,op,format='json').status_code,409)
        op['body']['expected_updated_at']='2026-01-01T00:00:00Z'
        self.assertEqual(self.client.post(path,op,format='json').status_code,409)
        self.assertFalse(MobileSyncReceipt.objects.exists())
        ticket.refresh_from_db()
        self.assertEqual(ticket.status,'IN_PROGRESS')
        self.assertFalse(ticket.events.exists())
        op['body']['expected_updated_at']=ticket.updated_at.isoformat()
        result=self.client.post(path,op,format='json')
        self.assertEqual(result.status_code,201,result.data)
        self.assertEqual(self.client.post(path,op,format='json').status_code,200)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status,'DONE')
        self.assertEqual(ticket.events.filter(action='completed').count(),1)

    def test_stale_ack_does_not_silence_reissued_location(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import DutyShift
        ticket=self.ticket(status='IN_PROGRESS',priority='ENTRAPMENT')
        stamp=ticket.updated_at.isoformat()
        other_lift=Elevator.objects.create(organization=self.org,building=self.lift.building,factory_number='ACK-B')
        self.assertEqual(self.correct(ticket,elevator=other_lift.pk).status_code,200)
        ticket.refresh_from_db()
        now=timezone.now()
        DutyShift.objects.create(organization=self.org,technician=self.tech,start=now-timedelta(hours=1),end=now+timedelta(hours=1))
        self.login(self.worker)
        path=f'/api/tickets/{ticket.pk}/acknowledge-entrapment/'
        for body in ({},{'expected_updated_at':None},{'expected_updated_at':stamp}):
            self.assertEqual(self.client.post(path,body,format='json').status_code,409)
        self.assertEqual(self.client.post(path,{'push_context':{'recipient':self.worker.pk,'updated_at':stamp}},format='json').status_code,400)
        self.assertFalse(ticket.events.filter(action='entrapment_acknowledged').exists())
        self.assertEqual(self.client.post(path,{'expected_updated_at':ticket.updated_at.isoformat()},format='json').status_code,200)
        self.assertEqual(ticket.events.filter(action='entrapment_acknowledged').count(),1)

    def test_legacy_and_offline_result_photo_require_fresh_snapshot(self):
        import base64, io, uuid
        from django.utils import timezone
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        from .models import MediaAsset, MediaLink, MobileSyncReceipt
        ticket=self.ticket(status='IN_PROGRESS',priority='ENTRAPMENT')
        stamp=ticket.updated_at.isoformat()
        other_lift=Elevator.objects.create(organization=self.org,building=self.lift.building,factory_number='PHOTO-B')
        self.assertEqual(self.correct(ticket,elevator=other_lift.pk).status_code,200)
        ticket.refresh_from_db()
        image=io.BytesIO()
        Image.new('RGB',(16,16),'green').save(image,format='PNG')
        self.login(self.worker)
        path=f'/api/tickets/{ticket.pk}/photos/'
        for body in ({},{'expected_updated_at':stamp}):
            response=self.client.post(path,{**body,'file':SimpleUploadedFile('old.png',image.getvalue())},format='multipart')
            self.assertEqual(response.status_code,409,response.data)
        op={'id':str(uuid.uuid4()),'type':'photo','ticket':ticket.pk,
            'occurred_at':timezone.now().isoformat(),
            'body':{'file':base64.b64encode(image.getvalue()).decode()}}
        for body in ({},{'expected_updated_at':stamp}):
            response=self.client.post('/api/mobile/sync/',{**op,'body':{**op['body'],**body}},format='json')
            self.assertEqual(response.status_code,409,response.data)
        self.assertFalse(MediaAsset.objects.exists())
        self.assertFalse(MediaLink.objects.exists())
        self.assertFalse(MobileSyncReceipt.objects.exists())
        response=self.client.post('/api/mobile/sync/',{**op,'body':{**op['body'],'expected_updated_at':ticket.updated_at.isoformat()}},format='json')
        self.assertEqual(response.status_code,201,response.data)
        self.assertEqual(MediaLink.objects.count(),1)

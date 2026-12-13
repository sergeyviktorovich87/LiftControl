from datetime import timedelta
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from openpyxl import load_workbook

from .models import AuditEvent, Building, Elevator, Membership, Organization


class DataToolsTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.get(pk=1)
        self.other = Organization.objects.create(name='Другая организация')
        self.admin = get_user_model().objects.create_user('inspection-admin')
        Membership.objects.create(user=self.admin, organization=self.org, role='ADMIN')
        Membership.objects.create(user=self.admin, organization=self.other, role='ADMIN')
        self.client.force_login(self.admin)
        building = Building.objects.create(organization=self.org, name='Дом', address='=Оставить текст')
        self.lift = Elevator.objects.create(organization=self.org, building=building, factory_number='00122')
        self.second = Elevator.objects.create(organization=self.org, building=building, factory_number='00123')
        self.tomorrow = timezone.localdate() + timedelta(days=2)

    def exported(self):
        response = self.client.get('/api/data/inspections/export/', HTTP_X_ORGANIZATION_ID=str(self.org.pk))
        self.assertEqual(response.status_code, 200)
        return load_workbook(BytesIO(b''.join(response.streaming_content)))

    def preview(self, workbook, org=None):
        output = BytesIO()
        workbook.save(output)
        upload = SimpleUploadedFile('dates.xlsx', output.getvalue())
        return self.client.post('/api/data/inspections/preview/', {'file': upload},
                                HTTP_X_ORGANIZATION_ID=str((org or self.org).pk))

    def apply(self, token):
        return self.client.post('/api/data/inspections/apply/', {'token': token},
                                content_type='application/json', HTTP_X_ORGANIZATION_ID=str(self.org.pk))

    def test_round_trip_keeps_blank_and_replay_is_idempotent(self):
        original = self.tomorrow + timedelta(days=10)
        Elevator.objects.filter(pk=self.second.pk).update(next_inspection_on=original)
        workbook = self.exported()
        self.assertEqual(workbook.active['A2'].data_type, 's')
        self.assertEqual(workbook.active['C2'].value, '00122')
        workbook.active['E2'] = self.tomorrow
        workbook.active['E3'] = None
        response = self.preview(workbook)
        self.assertEqual(response.status_code, 200, response.content)
        plan = response.json()
        self.assertEqual(len(plan['changes']), 1)
        self.assertEqual(plan['errors'], [])
        self.lift.refresh_from_db()
        self.assertIsNone(self.lift.next_inspection_on)
        self.assertEqual(self.apply(plan['token']).json(), {'updated': 1})
        self.assertEqual(self.apply(plan['token']).json(), {'updated': 0})
        self.lift.refresh_from_db()
        self.second.refresh_from_db()
        self.assertEqual(self.lift.next_inspection_on, self.tomorrow)
        self.assertEqual(self.second.next_inspection_on, original)
        self.assertEqual(AuditEvent.objects.filter(action='lift_inspection.import').count(), 1)

    def test_conflict_after_preview_is_atomic(self):
        workbook = self.exported()
        workbook.active['E2'] = self.tomorrow
        workbook.active['E3'] = self.tomorrow
        plan = self.preview(workbook).json()
        current = self.tomorrow + timedelta(days=1)
        Elevator.objects.filter(pk=self.second.pk).update(next_inspection_on=current)
        self.assertEqual(self.apply(plan['token']).status_code, 400)
        self.lift.refresh_from_db()
        self.second.refresh_from_db()
        self.assertIsNone(self.lift.next_inspection_on)
        self.assertEqual(self.second.next_inspection_on, current)

    def test_cross_org_and_formula_have_no_apply_token(self):
        workbook = self.exported()
        workbook.active['E2'] = self.tomorrow
        self.assertIsNone(self.preview(workbook, self.other).json()['token'])
        workbook.active['E2'] = '=TODAY()'
        invalid = self.preview(workbook).json()
        self.assertIsNone(invalid['token'])
        self.assertEqual(invalid['errors'][0]['row'], 2)

    def test_only_server_owner_can_queue_full_backup(self):
        path = '/api/data/backups/'
        self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.client.post(path).status_code, 403)
        self.admin.is_superuser = True
        self.admin.save(update_fields=['is_superuser'])
        with patch('core.system_backups.host_status', return_value={'state': 'idle', 'request_id': 0}):
            self.assertEqual(self.client.post(path, {'path': '/tmp/file'}).status_code, 400)
            self.assertEqual(self.client.post(path).status_code, 202)
            self.assertEqual(self.client.get(path).json()['state'], 'queued')
            self.assertEqual(self.client.post(path).status_code, 400)

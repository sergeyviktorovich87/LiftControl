from datetime import timedelta
import hashlib
import time
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import AuditEvent
from .system_updates import ACTION, VERSION


class MigrationApprovalTests(TestCase):
    endpoint = '/api/updates/system/'
    token = 'a' * 64

    def setUp(self):
        self.owner = get_user_model().objects.create_superuser('migration-owner', password='synthetic-only')
        self.regular = get_user_model().objects.create_user('migration-nonowner')
        self.client = APIClient()
        self.client.force_login(self.owner)
        major, minor, patch_version = map(int, VERSION.split('.'))
        self.target = f'{major}.{minor}.{patch_version+1}'
        self.report = {'state':'migration_approval', 'target':self.target, 'request_id':0,
                       'updated':int(time.time()), 'migration_confirm_api':1,
                       'migration_challenge':{'token':self.token,'expires':int(time.time())+60}}
        mocked = patch('core.system_updates.read_host_report',
                       side_effect=lambda filename: self.report if filename=='host-update-status.json' else None)
        mocked.start()
        self.addCleanup(mocked.stop)

    def send(self, **overrides):
        return self.client.post(self.endpoint, {
            'action':'confirm_migration','target':self.target,'challenge':self.token,**overrides
        }, format='json')

    def test_owner_confirms_once_and_audit_contains_only_hash(self):
        visible=self.client.get(self.endpoint)
        self.assertEqual(visible.json()['host']['migration_challenge'],self.token)
        self.assertEqual(self.send().status_code,202)
        audit=AuditEvent.objects.get(action=ACTION)
        self.assertEqual(audit.details.get('challenge'),hashlib.sha256(self.token.encode()).hexdigest())
        self.assertEqual(self.send().status_code,400)
        self.report.update(state='changed',request_id=audit.pk)
        AuditEvent.objects.filter(pk=audit.pk).update(created_at=timezone.now()-timedelta(minutes=1))
        self.assertEqual(self.send().status_code,400)
        self.assertEqual(AuditEvent.objects.filter(action=ACTION).count(),1)

    def test_unavailable_stale_or_unmatched_challenge_creates_no_request(self):
        self.assertEqual(self.send(challenge='b'*64).status_code,400)
        self.assertEqual(self.send(target='0.0.0').status_code,400)
        self.assertEqual(self.send(action='install').status_code,400)
        self.report['migration_challenge']['expires']=int(time.time())-1
        self.assertEqual(self.send().status_code,400)
        self.report['migration_challenge']['expires']=int(time.time())+60
        self.report.pop('migration_confirm_api')
        self.assertEqual(self.client.get(self.endpoint).json()['host']['migration_challenge'],'')
        self.assertEqual(self.send().status_code,400)
        self.assertFalse(AuditEvent.objects.filter(action=ACTION).exists())

    def test_session_owner_gate_and_csrf(self):
        self.client.force_login(self.regular)
        self.assertEqual(self.send().status_code,403)
        self.client=APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.owner)
        self.assertEqual(self.send().status_code,403)
        self.assertFalse(AuditEvent.objects.filter(action=ACTION).exists())

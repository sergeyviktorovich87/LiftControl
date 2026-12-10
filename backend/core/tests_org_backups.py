import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from django.core.management import call_command
from django.core.management.base import CommandError
import sqlite3
import uuid
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase, override_settings
from .models import Organization, Membership, OrganizationBackup, Document, CommissioningMessage, CommissioningProject
from .management.commands.run_org_backups import tick
from .organization_archive import archive_path


class OrganizationBackups(TransactionTestCase):
    def setUp(self):
        self.a = Organization.objects.create(name='Команда А')
        self.b = Organization.objects.create(name='Команда Б')
        self.owner = get_user_model().objects.create_superuser('owner',password='private-secret')
        self.staff = get_user_model().objects.create_user('person',is_staff=True)
        for org in [self.a,self.b]:
            Membership.objects.create(user=self.staff,organization=org,role='ADMIN')
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        settings = override_settings(ORG_BACKUP_ROOT=Path(temp.name)/'archives', MEDIA_ROOT=Path(temp.name)/'media', ORG_BACKUP_RESERVE=0)
        settings.enable()
        self.addCleanup(settings.disable)
        self.media = Path(temp.name)/'media'
        self.client.force_login(self.owner)
        self.url = '/api/platform/backups/'

    def test_separate_files_and_shared_person(self):
        for org in (self.a,self.b):
            project = CommissioningProject.objects.create(organization=org,name=org.name)
            CommissioningMessage.objects.create(project=project,author=self.staff,text=org.name)
            filename = f'{org.pk}/original'
            path = self.media / filename
            path.parent.mkdir(parents=True)
            path.write_bytes(org.name.encode())
            Document.objects.create(organization=org,title=org.name,file=filename)
        response = self.client.post(self.url, {'organizations':[self.a.pk,self.b.pk]},content_type='application/json')
        self.assertEqual(response.status_code,202,response.content)
        tick()
        tick()
        for job in OrganizationBackup.objects.all():
            self.assertEqual(job.status,'ready')
            with ZipFile(archive_path(job)) as archive:
                self.assertEqual(archive.read(f'media/{job.organization_id}/original'),job.organization.name.encode())
                self.assertEqual(len(json.loads(archive.read('manifest.json'))['counts']),len([n for n in archive.namelist() if n.startswith('data/')]))
                self.assertEqual(json.loads(archive.read('data/Membership.jsonl'))['fields']['user'],self.staff.pk)
                self.assertEqual(json.loads(archive.read('data/CommissioningMessage.jsonl'))['fields']['text'],job.organization.name)
                self.assertFalse(any(entry.flag_bits & 1 for entry in archive.infolist()))
                self.assertEqual(len([name for name in archive.namelist() if name.startswith('media/')]),1)
            self.assertEqual(self.client.get(self.url+f'{job.pk}/').status_code,200)
            restored = self.media.parent / f'restored-{job.pk}'
            nonce = uuid.uuid4()
            with patch('core.management.commands.rehearse_org_restore.uuid.uuid4',return_value=nonce), patch.object(
                    type(self),'databases',self.databases | {'rehearsal_'+nonce.hex}):
                call_command('rehearse_org_restore',job.pk,restored)
            with sqlite3.connect(restored/'restored/snapshot.sqlite3') as db:
                self.assertEqual(db.execute('select name from core_organization').fetchall(),[(job.organization.name,)])
                self.assertEqual(db.execute('select active from core_membership').fetchall(),[(False,)])
            self.assertEqual((restored/'restored/media'/str(job.organization_id)/'original').read_bytes(),job.organization.name.encode())

    def test_company_admin_denied(self):
        self.client.force_login(self.staff)
        for path in (self.url, self.url+'1/'):
            self.assertEqual(self.client.get(path).status_code,403)
        self.assertEqual(self.client.post(self.url,{'organizations':[self.a.pk]}).status_code,403)

    def test_foreign_media_rejected(self):
        Document.objects.create(organization=self.a,file=f'{self.b.pk}/original')
        job = OrganizationBackup.objects.create(organization=self.a,operator=self.owner)
        tick()
        job.refresh_from_db()
        self.assertEqual(job.status,'failed')
        self.assertFalse(archive_path(job).exists())

    def test_schedule_idempotent_and_selective(self):
        response = self.client.put('/api/platform/backup-schedule/',dict(enabled=True,local_time='00:00',
            timezone='Asia/Yakutsk',all_organizations=False,organizations=[self.a.pk],retention_days=30),content_type='application/json')
        self.assertEqual(response.status_code,200,response.content)
        tick()
        tick()
        self.assertEqual(list(OrganizationBackup.objects.values_list('organization_id',flat=True)),[self.a.pk])

    def test_corrupt_archive_blocks_rehearsal(self):
        job = OrganizationBackup.objects.create(organization=self.a,operator=self.owner)
        tick()
        archive_path(job).write_bytes(b'broken')
        destination = self.media.parent / 'rehearsal'
        with self.assertRaises(CommandError):
            call_command('rehearse_org_restore',job.pk,destination)
        self.assertFalse(destination.exists())

    def test_external_failure_preserves_local_copy(self):
        job = OrganizationBackup.objects.create(organization=self.a,operator=self.owner)
        with override_settings(ORG_BACKUP_MIRROR=self.media.parent/'unmounted'):
            tick()
        job.refresh_from_db()
        self.assertEqual((job.status,job.mirror_status),('ready','failed'))
        self.assertTrue(archive_path(job).exists())

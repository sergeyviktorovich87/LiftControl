import fcntl
import logging
import time
from datetime import timedelta
from zoneinfo import ZoneInfo
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections, transaction
from django.utils import timezone
from core.models import Organization, OrganizationBackup as Job, OrganizationBackupSchedule as Schedule
from core.organization_archive import archive_path, backup_root, create_archive, mirror_archive

log = logging.getLogger('liftcontrol.backups')


def tick():
    config = Schedule.objects.filter(pk=1).first()
    if config and config.enabled:
        now = timezone.now().astimezone(ZoneInfo(config.timezone))
        if now.time() >= config.local_time:
            orgs = Organization.objects.all() if config.all_organizations else config.organizations.all()
            for org in orgs.iterator():
                Job.objects.get_or_create(organization=org, occurrence=now.date())
    job = Job.objects.filter(status__in=['queued','running']).order_by('id').first()
    if job:
        job.status = 'running'
        job.save(update_fields=['status'])
        try:
            if job.occurrence is None and not (job.operator_id and job.operator.is_active and job.operator.is_superuser):
                raise PermissionError('revoked')
            job.sha256, job.size = create_archive(job)
            job.status = 'ready'
            if settings.ORG_BACKUP_MIRROR:
                try:
                    mirror_archive(job, job.sha256)
                    job.mirror_status = 'verified'
                except OSError as error:
                    log.error('backup_mirror_failed job=%s type=%s', job.pk, type(error).__name__)
                    job.mirror_status = 'failed'
        except Exception as error:
            log.error('organization_backup_failed job=%s type=%s', job.pk, type(error).__name__)
            job.status = 'failed'
        job.save(update_fields=['status','size','sha256','mirror_status'])
        log.info('organization_backup job=%s organization=%s status=%s', job.pk, job.organization_id, job.status)
    if config:
        cutoff = timezone.now() - timedelta(days=config.retention_days)
        for org_id in Job.objects.filter(status='ready', created_at__lt=cutoff).values_list('organization_id',flat=True).distinct():
            ready = Job.objects.filter(organization_id=org_id, status='ready')
            keep = list(ready.order_by('-id').values_list('id',flat=True)[:7])
            with transaction.atomic():
                expired = ready.select_for_update().filter(protected=False,created_at__lt=cutoff).exclude(pk__in=keep)
                for old in expired:
                    old.status = 'expired'
                    old.save(update_fields=['status'])
                    transaction.on_commit(lambda j=old: archive_path(j).unlink(missing_ok=True))
    return job is not None


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true')

    def handle(self, *args, once=False, **options):
        root = backup_root()
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (root / '.worker.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            for partial in root.glob('*.partial'):
                partial.unlink()
            while True:
                close_old_connections()
                busy = tick()
                if once:
                    return
                time.sleep(1 if busy else 30)

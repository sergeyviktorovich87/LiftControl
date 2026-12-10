"""Organization-scoped, unencrypted ZIP snapshots. No credentials or delivery queues."""
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from django.apps import apps
from django.conf import settings
from django.core import serializers
from django.db import connection, models, transaction
from django.utils import timezone

DIRECT = """HomePreference Building Technician Elevator Ticket Maintenance Membership TicketPhoto
DutyRoster VacationRequest DutyShift PartRequest PartPhoto ChatMessage ChatAttachment DocumentFolder
Document LiftDocumentFolder LiftDocument PersonalTask PersonalTaskAttachment NotificationPreference
AuditEvent MediaAsset TicketEvent TicketComment DutySwap CommissioningProject CommissioningExpense
CommissioningMessage NotificationInbox""".split()
SCOPES = dict.fromkeys(DIRECT, 'organization_id')
SCOPES.update(Organization='pk', VacationEvent='vacation__organization_id',
              InspectionReminder='elevator__organization_id', DocumentRevision='document__organization_id',
              PersonalTaskEvent='task__organization_id', MediaLink='asset__organization_id',
              CommissioningLift='project__organization_id', CommissioningAssignment='lift__project__organization_id',
              CommissioningProgress='lift__project__organization_id', CommissioningNeed='project__organization_id',
              CommissioningExtraWork='project__organization_id', CommissioningNameplate='lift__project__organization_id',
              CommissioningPhoto='asset__organization_id', CommissioningLiftRequest='project__organization_id',
              TicketDeliveryReceipt='ticket__organization_id')


def backup_root():
    return Path(settings.ORG_BACKUP_ROOT)


def archive_path(job):
    return backup_root() / f'org-{job.organization_id}-{job.pk}.zip'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def mirror_archive(job, checksum):
    mirror = settings.ORG_BACKUP_MIRROR
    if not mirror:
        return
    destination = Path(mirror)
    if not destination.is_mount() or destination.resolve() == backup_root().resolve():
        raise OSError('external_storage_not_mounted')
    with tempfile.NamedTemporaryFile(dir=destination, prefix='.org-backup-', delete=False) as tmp:
        temporary = Path(tmp.name)
    try:
        with archive_path(job).open('rb') as src, temporary.open('wb') as dst:
            shutil.copyfileobj(src, dst)
            dst.flush()
            os.fsync(dst.fileno())
        if digest(temporary) != checksum:
            raise OSError('external_checksum_mismatch')
        os.replace(temporary, destination / archive_path(job).name)
    finally:
        temporary.unlink(missing_ok=True)


def scope_filter(model, org_id, prefix=''):
    query = models.Q(**{prefix + SCOPES[model.__name__]: org_id})
    if model.__name__ == 'CommissioningMessage':
        query |= models.Q(**{prefix + 'project__organization_id': org_id})
    return query


def validate_relations(model, rows, org_id):
    for field in (*model._meta.fields, *model._meta.many_to_many):
        related = field.related_model
        if related is None or related._meta.app_label != 'core':
            continue
        if field.many_to_many:
            through = field.remote_field.through.objects.filter(
                **{field.m2m_field_name() + '__in': rows})
            outside = through.exclude(scope_filter(related, org_id, field.m2m_reverse_field_name() + '__')).exists()
        else:
            outside = rows.filter(**{field.name + '__isnull': False}).exclude(scope_filter(related, org_id, field.name + '__')).exists()
        if outside:
            raise ValueError('foreign_record')


def create_archive(job):
    root = backup_root()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    media = Path(settings.MEDIA_ROOT).resolve()
    if root.resolve().is_relative_to(media):
        raise ValueError('invalid_backup_root')
    if shutil.disk_usage(root).free < settings.ORG_BACKUP_RESERVE:
        raise OSError('insufficient_space')
    fd, name = tempfile.mkstemp(dir=root, suffix='.partial')
    os.close(fd)
    temp = Path(name)
    try:
        counts = {}
        files = set()
        org_id = job.organization_id
        with transaction.atomic(), ZipFile(temp, 'w', ZIP_DEFLATED, compresslevel=1) as archive:
            if connection.vendor == 'postgresql':
                with connection.cursor() as cursor:
                    cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            for name in SCOPES:
                model = apps.get_model('core', name)
                rows = model.objects.filter(scope_filter(model, org_id)).order_by('pk')
                validate_relations(model, rows, org_id)
                with archive.open(f'data/{name}.jsonl', 'w', force_zip64=True) as output:
                    count = 0
                    for row in rows.iterator(chunk_size=200):
                        for field in model._meta.fields:
                            if isinstance(field, models.FileField):
                                value = getattr(row, field.name).name
                                if value:
                                    files.add(value)
                        encoded = serializers.serialize('json', [row])
                        output.write((json.dumps(json.loads(encoded)[0], ensure_ascii=False) + '\n').encode())
                        count += 1
                        if count % 200 == 0 and shutil.disk_usage(root).free < settings.ORG_BACKUP_RESERVE:
                            raise OSError('insufficient_space')
                    counts[name] = count
            for value in sorted(files):
                source = (media / value).resolve()
                if not any(source.is_relative_to(media / p) for p in (str(org_id), f'org_{org_id}')):
                    raise ValueError('foreign_media')
                if shutil.disk_usage(root).free < settings.ORG_BACKUP_RESERVE + source.stat().st_size:
                    raise OSError('insufficient_space')
                archive.write(source, 'media/' + source.relative_to(media).as_posix())
            archive.writestr('manifest.json', json.dumps(dict(format=1, organization_id=org_id,
                              created_at=timezone.now().isoformat(), counts=counts, files=len(files))))
        with ZipFile(temp) as archive:
            if archive.testzip():
                raise ValueError('invalid_archive')
        metadata = digest(temp), temp.stat().st_size
        os.replace(temp, archive_path(job))
        return metadata
    finally:
        temp.unlink(missing_ok=True)

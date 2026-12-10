"""Rehearse one trusted snapshot in a new private SQLite database and media tree."""
import json
import shutil
import tempfile
import uuid
from pathlib import Path
from zipfile import ZipFile

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core import serializers
from django.core.management.base import BaseCommand, CommandError
from django.db import connections, models, transaction

from core.models import OrganizationBackup
from core.organization_archive import SCOPES, archive_path, digest, scope_filter


def rebuild(job, folder):
    source = archive_path(job)
    if digest(source) != job.sha256:
        raise CommandError('Контрольная сумма архива не совпадает.')
    alias = 'rehearsal_' + uuid.uuid4().hex
    connections.databases[alias] = {
        **connections['default'].settings_dict, 'ENGINE':'django.db.backends.sqlite3',
        'NAME':str(folder/'snapshot.sqlite3'), 'OPTIONS':{}, 'CONN_MAX_AGE':0,
        'USER':'','PASSWORD':'','HOST':'','PORT':'',
    }
    db = connections[alias]
    org_id = job.organization_id
    users = set()
    media_names = set()
    try:
        with db.schema_editor() as schema:
            for model in apps.get_models():
                if model._meta.managed and not model._meta.proxy:
                    schema.create_model(model)
        with ZipFile(source) as archive, transaction.atomic(using=alias):
            manifest = json.loads(archive.read('manifest.json'))
            if manifest['format'] != 1 or manifest['organization_id'] != org_id or set(manifest['counts']) != set(SCOPES):
                raise CommandError('Неверный формат или организация.')
            for name in SCOPES:
                model = apps.get_model('core', name)
                count = 0
                with archive.open(f'data/{name}.jsonl') as rows:
                    for line in rows:
                        record = json.loads(line)
                        if record['model'] != model._meta.label_lower:
                            raise CommandError('Неверная модель.')
                        item, = serializers.deserialize('python', [record], using=alias)
                        for field in model._meta.fields:
                            value = getattr(item.object, field.attname)
                            if field.related_model == get_user_model() and value is not None:
                                users.add(value)
                            if isinstance(field, models.FileField) and value:
                                media_names.add(value.name)
                        if name in ('Membership', 'CommissioningAssignment'):
                            item.object.active = False
                        item.save(using=alias)
                        count += 1
                if count != manifest['counts'][name]:
                    raise CommandError('Количество строк отличается от манифеста.')
            for pk in users:
                get_user_model().objects.using(alias).create(pk=pk,username=f'archived-{pk}',password='!',is_active=False)
            for name, scope in SCOPES.items():
                table = apps.get_model('core',name).objects.using(alias)
                if table.exclude(scope_filter(table.model,org_id)).exists():
                    raise CommandError('Обнаружены данные другой организации.')
            db.check_constraints()
            if len(media_names) != manifest['files']:
                raise CommandError('Количество вложений отличается от манифеста.')
            if shutil.disk_usage(folder).free < sum(i.file_size for i in archive.infolist()):
                raise CommandError('Недостаточно места для восстановления.')
            for name in media_names:
                path = Path(name)
                if path.is_absolute() or '..' in path.parts or path.parts[0] not in (str(org_id), f'org_{org_id}'):
                    raise CommandError('Неверный путь вложения.')
                output = folder/'media'/path
                output.parent.mkdir(parents=True,exist_ok=True)
                with archive.open('media/'+name) as src, output.open('xb') as dst:
                    shutil.copyfileobj(src,dst)
    finally:
        db.close()
        del connections[alias]
        del connections.databases[alias]


class Command(BaseCommand):
    help = 'Восстановить копию организации в новый изолированный каталог для проверки.'
    def add_arguments(self, parser):
        parser.add_argument('job', type=int)
        parser.add_argument('directory', type=Path)

    def handle(self, *args, job, directory, **options):
        archive = OrganizationBackup.objects.get(pk=job, status='ready')
        directory.mkdir(mode=0o700,exist_ok=False)
        try:
            with tempfile.TemporaryDirectory(dir=directory) as staging:
                root = Path(staging)
                rebuild(archive,root)
                root.rename(directory/'restored')
        except BaseException:
            shutil.rmtree(directory)
            raise
        self.stdout.write('Проверено. База и вложения восстановлены в отдельном каталоге.')

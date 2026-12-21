"""Exercise the real installer and a DB+media restore on a disposable CI runner."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import time
import urllib.request


def run(*args,**kwargs):
    return subprocess.run(args,check=True,**kwargs)



def verify_installed_wallpaper_cache(command, root):
    list_files = "import json;from pathlib import Path;print(json.dumps(sorted(p.name for p in Path('/app/staticfiles/web/assets').glob('*.webp'))))"
    names = json.loads(run(*command, 'exec', '-T', 'api', 'python', '-c', list_files,
                           cwd=root, capture_output=True, text=True).stdout)
    actual = {}
    for name in names:
        match = re.fullmatch(r'(city|deer|river)-[A-Za-z0-9_-]{8}\.webp', name)
        if match:
            assert match[1] not in actual, names
            actual[match[1]] = name
    assert set(actual) == {'city', 'deer', 'river'}, names
    for name in actual.values():
        url = 'http://127.0.0.1:18080/static/web/assets/' + name
        with urllib.request.urlopen(url, timeout=5) as response:
            assert response.headers.get('Content-Type') == 'image/webp', name
            assert response.headers.get('Cache-Control') == 'public, max-age=31536000, immutable', name
            assert response.read(12).startswith(b'RIFF'), name
    with urllib.request.urlopen('http://127.0.0.1:18080/sw.js', timeout=5) as response:
        assert response.headers.get('Cache-Control') == 'no-cache'
    print('INSTALLED PUBLIC WALLPAPER CACHE VERIFIED')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--package', required=True)
    parser.add_argument('--baseline-image', default='liftcontrol-api:baseline08')
    parser.add_argument('--seasonal-rollback-image')
    options=parser.parse_args()
    if os.environ.get('GITHUB_ACTIONS')!='true' or os.geteuid()!=0:
        raise RuntimeError('Only an isolated root GitHub Actions runner is supported')
    root=Path('/opt/liftcontrol')
    if root.exists():raise RuntimeError('Refusing to overwrite an existing installation')
    root.mkdir(parents=True,mode=0o755)
    package=Path(options.package).resolve()
    version=(package/'VERSION.txt').read_text().strip()
    compose='''name: lc-media-installer-ci
services:
  db:
    image: postgres:18
    environment:
      POSTGRES_PASSWORD: ci-only-database-password
      POSTGRES_DB: liftcontrol
    volumes: [ci_database:/var/lib/postgresql]
    networks: [default, backend]
    healthcheck:
      test: [CMD, pg_isready, -h, '127.0.0.1', -U, postgres, -d, liftcontrol]
      interval: 2s
      timeout: 2s
      retries: 20
  api:
    image: liftcontrol-api:0.6
    ports: ["127.0.0.1:18080:8000"]
    environment: &api_env
      DJANGO_DEBUG: "True"
      DB_ENGINE: postgresql
      DB_USER: liftapp
      DB_PASSWORD: ci-only-application-password
      DB_HOST: db
      DB_NAME: liftcontrol
      DJANGO_MEDIA_ROOT: /app/private_media
    volumes: [ci_media:/app/private_media]
  migrate:
    image: liftcontrol-api:0.6
    profiles: [maintenance]
    environment:
      <<: *api_env
      DB_USER: postgres
      DB_PASSWORD: ci-only-database-password
    entrypoint: [python, manage.py, migrate, --noinput]
volumes:
  ci_database: {}
  ci_media: {}
networks:
  backend: {}
secrets:
  django_secret_key:
    file: ./secrets/django_secret_key
  postgres_app_password:
    file: ./secrets/postgres_app_password
'''
    (root/'compose.yaml').write_text(compose)
    secrets = root/'secrets'
    secrets.mkdir()
    for name, content in {
        'django_secret_key': 'isolated-ci-secret-key-only-used-in-installer-tests',
        'postgres_app_password': 'ci-only-application-password',
    }.items():
        secret = secrets/name
        secret.write_text(content)
        secret.chmod(0o444)
    for name in ('compose.api.yaml','compose.v04.yaml','compose.v06.yaml'):(root/name).write_text('services: {}\n')
    command=['docker','compose','-f',str(root/'compose.yaml')]
    try:
        run('docker','tag',options.baseline_image,'liftcontrol-api:0.6')
        run(*command,'up','-d','db',cwd=root)
        for attempt in range(60):
            ready=subprocess.run(command+['exec','-T','db','pg_isready','-h','127.0.0.1','-U','postgres','-d','liftcontrol'],capture_output=True)
            if ready.returncode==0:break
            time.sleep(1)
        sql="CREATE ROLE liftapp LOGIN PASSWORD 'ci-only-application-password'; CREATE SCHEMA app AUTHORIZATION postgres; GRANT USAGE ON SCHEMA app TO liftapp; ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA app GRANT SELECT,INSERT,UPDATE,DELETE ON TABLES TO liftapp; ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA app GRANT USAGE,SELECT ON SEQUENCES TO liftapp;"
        run(*command,'exec','-T','db','psql','-U','postgres','-d','liftcontrol','-v','ON_ERROR_STOP=1','-c',sql,cwd=root)
        run(*command,'--profile','maintenance','run','--rm','--no-deps','migrate',cwd=root)
        seed="""import io; from PIL import Image; from django.contrib.auth import get_user_model; from django.core.files.base import ContentFile; from core.models import Building,Elevator,Ticket,TicketPhoto; b=Building.objects.create(name='Keep building',address='Keep address'); e=Elevator.objects.create(building=b,inventory_number='KEEP-001'); t=Ticket.objects.create(elevator=e,title='Keep ticket',description='Keep report'); u=get_user_model().objects.create_user('restore-check'); buffer=io.BytesIO();Image.new('RGB',(16,16),'green').save(buffer,format='PNG'); p=TicketPhoto(organization_id=1,ticket=t,uploaded_by=u);p.file.save('legacy.png',ContentFile(buffer.getvalue()));print('LEGACY_MEDIA_SEEDED')"""
        run(*command,'run','--rm','--no-deps','-T','--entrypoint','python','-e','DB_USER=postgres','-e','DB_PASSWORD=ci-only-database-password','api','manage.py','shell','-c',seed,cwd=root)
        run(*command,'up','-d','api',cwd=root)
        for attempt in range(40):
            try:
                urllib.request.urlopen('http://127.0.0.1:18080/api/health/',timeout=1).close();break
            except OSError:time.sleep(1)
        # A real open entrapment must survive an update, not block it or be
        # silently closed to make the installation proceed.
        run(*command,'exec','-T','api','python','manage.py','shell','-c',"from core.models import Ticket; Ticket.objects.update(priority='ENTRAPMENT')",cwd=root)
        installed=json.load(urllib.request.urlopen('http://127.0.0.1:18080/api/health/'))['version']
        run('bash',str(package/'update-panel.sh'),cwd=package,env=dict(os.environ,LIFTCONTROL_AUTO_EXPECTED_VERSION=installed))
        if Path('/run/systemd/system').is_dir():
            run('systemctl', 'is-enabled', 'liftcontrol-workers.timer')
            # Exercise the checker directly against the isolated CI Docker socket.
            run('systemctl', 'stop', 'liftcontrol-workers.timer', 'liftcontrol-workers.service')
        current=command+['-f',str(root/'compose.updates.yaml'),'-f',str(root/'compose.media.yaml'),
                         '-f',str(root/'compose.uploads.yaml'),'-f',str(root/'compose.inspections.yaml'),
                         '-f',str(root/'compose.backups.yaml')]
        run(*current,'exec','-T','inspection-reminder-worker','python','manage.py',
            'run_inspection_reminders','--once',cwd=root)
        check=f"""import hashlib;from core.models import Ticket,TicketPhoto,MediaAsset,HomePreference;from django.core.files.storage import default_storage;from django.test import Client;from django.conf import settings;assert settings.FILE_UPLOAD_TEMP_DIR=='/app/upload_tmp';t=Ticket.objects.get();p=TicketPhoto.objects.get();a=MediaAsset.objects.get();assert t.description=='Keep report';h,_=HomePreference.objects.get_or_create(organization_id=1,defaults=dict(attention_count=4));assert h.attention_count==4;assert t.priority=='ENTRAPMENT' and t.status=='NEW';assert a.file.name.startswith('org_1/');assert p.asset_id==a.pk;assert p.file.name!=a.file.name;assert default_storage.exists(p.file.name);assert hashlib.sha256(p.file.read()).hexdigest()==a.sha256;assert hashlib.sha256(a.file.read()).hexdigest()==a.sha256;assert a.preview.size>0;assert Client(HTTP_HOST='localhost').get('/api/health/').json()['version']=={version!r};print('MIGRATED ORIGINAL AND LEGACY PATH VERIFIED')"""
        run(*current,'exec','-T','api','python','manage.py','shell','-c',check,cwd=root)
        verify_installed_wallpaper_cache(current, root)
        # Install and re-run the real package before the archive is captured.
        # A selected-field appearance reset and existing HomePreference both must survive.
        policy_create = """from django.contrib.auth import get_user_model
from django.test import Client
owner = get_user_model().objects.filter(is_superuser=True).first()
if owner is None:
    owner = get_user_model().objects.create_superuser('backup-check', password=None)
client = Client(HTTP_HOST='localhost')
client.force_login(owner)
url = '/api/appearance-defaults/'
payload = dict(scope='organization', organization_id=1, values=dict(season='winter', density='compact'), expected_revisions={'1': 0})
assert client.patch(url, data=payload, content_type='application/json').status_code == 200
payload.update(values=dict(season='spring'), expected_revisions={'1': 1}, replace_personal=True, confirm_replace=True)
assert client.patch(url, data=payload, content_type='application/json').status_code == 200
"""
        policy_check = """from core.models import AppearanceDefault, HomePreference, AuditEvent
row = AppearanceDefault.objects.get(organization_id=1)
assert (row.generation, row.values, row.reset) == (2, {'season': 'spring', 'density': 'compact'}, {'season': 1})
assert HomePreference.objects.get(organization_id=1).attention_count == 4
assert AuditEvent.objects.filter(organization_id=1, action='appearance.defaults.updated').count() == 2
print('POSTGRES APPEARANCE POLICY AND EXISTING HOME PREFERENCES VERIFIED')
"""
        if (Path(__file__).resolve().parents[2]/'backend/core/migrations/0053_appearance_default.py').is_file():
            run(*current,'exec','-T','api','python','manage.py','shell','-c',policy_create,cwd=root)
        worker = 'inspection-reminder-worker'
        run(*current, 'stop', worker, cwd=root)
        status_file = root / 'updates' / 'host-worker-status.json'
        old_report = status_file.read_bytes()
        checker = ('python3', str(root / 'check-workers.py'))
        with (root / '.panel-update.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            run(*checker, cwd=root)
            assert status_file.read_bytes() == old_report
        run(*checker, cwd=root)
        report = json.loads(status_file.read_text())
        assert report['ok'] and report['workers'][worker]['state'] == 'running'
        # A repeat update must restore a stopped worker and preserve existing media.
        run(*current, 'stop', worker, cwd=root)
        run('bash',str(package/'update-panel.sh'),cwd=package)
        assert json.loads(status_file.read_text())['workers'][worker]['state'] == 'running'
        if (Path(__file__).resolve().parents[2]/'backend/core/migrations/0053_appearance_default.py').is_file():
            run(*current,'exec','-T','api','python','manage.py','shell','-c',policy_check,cwd=root)
        if options.seasonal_rollback_image:
            # Switch the actual HTTP service to old code on the same live PostgreSQL
            # database (disposable runner only). Never reverse the additive migration.
            def health_version(want):
                for _ in range(45):
                    try:
                        with urllib.request.urlopen('http://127.0.0.1:18080/api/health/', timeout=1) as response:
                            if json.load(response)['version'] == want:
                                return
                    except OSError:
                        pass
                    time.sleep(1)
                raise AssertionError('API did not start as ' + want)

            override = root/'compose.seasonal-rollback-test.yaml'
            override.write_text(json.dumps({'services':{'api':{'image':options.seasonal_rollback_image}}}))
            old = current+['-f',str(override)]
            run(*old,'up','-d','--no-deps','--force-recreate','api',cwd=root)
            health_version('0.13.131')
            old_probe = """from django.contrib.auth import get_user_model
from django.test import Client
from core.models import HomePreference, Ticket
owner = get_user_model().objects.filter(is_superuser=True).first()
assert owner is not None
client = Client(HTTP_HOST='localhost')
client.force_login(owner)
profile = client.get('/api/me/')
assert profile.status_code == 200 and 'appearance_defaults_api' not in profile.json()
assert client.get('/api/appearance-defaults/').status_code == 404
assert Ticket.objects.get().description == 'Keep report'
assert HomePreference.objects.get(organization_id=1).attention_count == 4
"""
            run(*old,'exec','-T','api','python','manage.py','shell','-c',old_probe,cwd=root)
            run(*current,'up','-d','--no-deps','--force-recreate','api',cwd=root)
            health_version(version)
            run(*current,'exec','-T','api','python','manage.py','shell','-c',policy_check,cwd=root)
            print('POSTGRES SAME-DATABASE 0.13.131 ROLLBACK AND RE-UPGRADE VERIFIED')
        if Path('/run/systemd/system').is_dir():
            run('systemctl', 'is-enabled', 'liftcontrol-panel-backup.timer')
            run('systemctl', 'stop', 'liftcontrol-panel-backup.timer', 'liftcontrol-panel-backup.service')
        backup_tool = ('python3', str(root / 'backup-media.py'), '--panel')
        run(*backup_tool, cwd=root)
        queue_backup = """from django.contrib.auth import get_user_model
from django.test import Client
owner = get_user_model().objects.filter(is_superuser=True).first()
if owner is None:
    owner = get_user_model().objects.create_superuser('backup-check', password=None)
client = Client(HTTP_HOST='localhost')
client.force_login(owner)
assert client.get('/api/data/backups/').json()['available']
assert client.post('/api/data/backups/', data={}, content_type='application/json').status_code == 202
"""
        run(*current, 'exec', '-T', 'api', 'python', 'manage.py', 'shell', '-c', queue_backup, cwd=root)
        run(*backup_tool, cwd=root)
        check_download = """from django.contrib.auth import get_user_model
from django.test import Client
owner = get_user_model().objects.filter(is_superuser=True).first()
client = Client(HTTP_HOST='localhost')
client.force_login(owner)
backup = client.get('/api/data/backups/').json()
assert backup['state'] == 'completed' and backup['archive']['bytes'] > 0, backup
response = client.get('/api/data/backups/' + backup['archive']['name'] + '/')
assert response.status_code == 200 and next(iter(response.streaming_content)).startswith(bytes([31, 139]))
response.close()
"""
        run(*current, 'exec', '-T', 'api', 'python', 'manage.py', 'shell', '-c', check_download, cwd=root)
        archive=sorted(Path('/srv/liftcontrol-data/backups').glob('*.tar.gz'))[-1]
        restore=Path('/tmp/lc-media-restore');restore.mkdir(mode=0o755)
        run('python3',str(root/'backup-media.py'),'--verify',str(archive))
        with tarfile.open(archive) as data:data.extractall(restore,filter='data')
        run('chown','-R','10001:10001',str(restore))
        run(*current,'exec','-T','db','createdb','-U','postgres','lc_media_restore',cwd=root)
        with (restore/'database.dump').open('rb') as file:
            run(*current,'exec','-T','db','pg_restore','-U','postgres','-d','lc_media_restore','--single-transaction','--exit-on-error',stdin=file,cwd=root)
        run(*current,'run','--rm','--no-deps','-T','-e','DB_NAME=lc_media_restore','-e','DJANGO_MEDIA_ROOT=/restore/media','-v',str(restore/'media')+':/restore/media:ro','--entrypoint','python','api','manage.py','shell','-c',check,cwd=root)
        if (Path(__file__).resolve().parents[2]/'backend/core/migrations/0053_appearance_default.py').is_file():
            run(*current,'run','--rm','--no-deps','-T','-e','DB_NAME=lc_media_restore','--entrypoint','python','api','manage.py','shell','-c',policy_check,cwd=root)
        print('REAL INSTALLER, REPEATED MIGRATION AND DATABASE+MEDIA RESTORE VERIFIED')
    finally:
        subprocess.run(command+['down','--volumes','--remove-orphans'],cwd=root,check=False)


if __name__=='__main__':main()

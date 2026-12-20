"""Exercise the real installer and a DB+media restore on a disposable CI runner."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import time
import urllib.request


def run(*args,**kwargs):
    return subprocess.run(args,check=True,**kwargs)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--bridge', required=True)
    parser.add_argument('--baseline-image', default='liftcontrol-api:baseline08')
    options=parser.parse_args()
    if os.environ.get('GITHUB_ACTIONS')!='true' or os.geteuid()!=0:
        raise RuntimeError('Only an isolated root GitHub Actions runner is supported')
    root=Path('/opt/liftcontrol')
    if root.exists():raise RuntimeError('Refusing to overwrite an existing installation')
    root.mkdir(parents=True,mode=0o755)
    bridge=Path(options.bridge).resolve()
    state=Path('/var/lib/liftcontrol-updater')
    if state.exists():raise RuntimeError('Refusing to overwrite host updater state')
    state.mkdir(mode=0o700)
    (root/'updates').mkdir(mode=0o755)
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
    volumes: [ci_media:/app/private_media, ./updates:/updates:ro]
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

        def health():
            return json.load(urllib.request.urlopen('http://127.0.0.1:18080/api/health/',timeout=5))['version']
        assert health()=='0.13.119'
        def api(code):
            run(*command,'exec','-T','api','python','manage.py','shell','--verbosity','0','-c',code,cwd=root)
        owner = """from django.contrib.auth import get_user_model
from django.test import Client
from core.models import Organization, Membership
users=get_user_model()
org=Organization.objects.get(pk=1)
user,_=users.objects.get_or_create(username='isolated-migration-owner',defaults={'is_staff':True,'is_superuser':True})
Membership.objects.get_or_create(user=user,organization=org,defaults={'role':'ADMIN'})
client=Client(HTTP_HOST='localhost',HTTP_X_ORGANIZATION_ID=str(org.pk))
client.force_login(user)
url='/api/updates/system/'
"""
        run('python3',str(bridge),cwd=root)
        api(owner+"""r=client.post(url,{'action':'check'},content_type='application/json');assert r.status_code==202,r.content""")
        run('python3',str(bridge),cwd=root)
        time.sleep(11)
        api(owner+"""assert client.get(url).json()['host']['target']=='0.13.121'
r=client.post(url,{'action':'install','target':'0.13.121'},content_type='application/json');assert r.status_code==202,r.content""")
        run('python3',str(bridge),cwd=root)
        assert health()=='0.13.119'
        time.sleep(11)
        api(owner+"""from django.db.migrations.recorder import MigrationRecorder
assert not MigrationRecorder.Migration.objects.filter(app='core',name='0052_member_presence').exists()
host=client.get(url).json()['host']
assert host['state']=='migration_approval' and host['migration_challenge']
r=client.post(url,{'action':'confirm_migration','target':host['target'],'challenge':host['migration_challenge']},content_type='application/json')
assert r.status_code==202,r.content
""")
        run('python3',str(bridge),cwd=root)
        assert health()=='0.13.121'
        status=json.loads((root/'updates/host-update-status.json').read_text())
        assert status['state']=='installed' and 'migration_challenge' not in status,status
        api("""from django.db.migrations.recorder import MigrationRecorder
from core.models import Ticket
assert MigrationRecorder.Migration.objects.filter(app='core',name='0052_member_presence').exists()
assert Ticket.objects.get().description=='Keep report'
""")
        backup=max((root/'backups').glob('before-offline-*/database.dump'),key=lambda p:p.stat().st_mtime)
        run(*command,'exec','-T','db','createdb','-U','postgres','restore_119',cwd=root)
        with backup.open('rb') as dump:
            run(*command,'exec','-T','db','pg_restore','-U','postgres','-d','restore_119','--single-transaction','--exit-on-error',stdin=dump,cwd=root)
        result=run(*command,'exec','-T','db','psql','-U','postgres','-d','restore_119','-At','-c',
                   "SELECT (SELECT count(*) FROM app.django_migrations WHERE name='0052_member_presence'),(SELECT count(*) FROM app.core_ticket WHERE description='Keep report')",
                   cwd=root,capture_output=True,text=True)
        assert result.stdout.strip()=='0|1',result.stdout
        print('PASS official check, verified challenge, owner approval, .119 -> .121 installed, old database backup restored separately')
    finally:
        subprocess.run(command+['down','-v','--remove-orphans'],cwd=root)


if __name__=='__main__':
    main()

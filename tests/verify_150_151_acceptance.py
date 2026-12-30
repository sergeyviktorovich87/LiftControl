"""Disposable exact-image .150 -> .151 -> .150 -> .151; no live application or database."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import urllib.request

PREV_VERSION=None  # supplied and allowlisted
NEXT_VERSION='0.13.151'
PREV_COMMIT=None  # supplied and allowlisted
NEXT_COMMIT=None  # supplied from exact final source SHA at execution


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def output(*args, **kwargs):
    return run(*args, capture_output=True, text=True, **kwargs).stdout.strip()


def health(want):
    for _ in range(60):
        try:
            with urllib.request.urlopen('http://127.0.0.1:18080/api/health/',timeout=2) as r:
                if json.load(r)['version']==want:
                    return
        except (OSError,ValueError,KeyError):
            pass
        time.sleep(1)
    raise AssertionError('Expected healthy '+want)


def check_image(command, root, service, image, commit):
    cid=output(*command,'ps','-q',service,cwd=root)
    assert cid,service
    assert output('docker','inspect','--format','{{.Image}}',cid)==image
    env=json.loads(output('docker','inspect','--format','{{json .Config.Env}}',cid))
    assert 'BUILD_COMMIT='+commit in env
    print('EXACT_CONTAINER',service,commit,image)


def stop_timers():
    if Path('/run/systemd/system').is_dir():
        run('systemctl','stop','liftcontrol-workers.timer','liftcontrol-workers.service',
            'liftcontrol-panel-backup.timer','liftcontrol-panel-backup.service',
            'liftcontrol-media-backup.timer','liftcontrol-media-backup.service')


def snapshot(command,root,*,migrated):
    """Normalize only the one additive migration/false capability. Preserve actual rows and IDs."""
    script="""import json
from core import models
from django.contrib.auth import get_user_model
from django.db.migrations.recorder import MigrationRecorder
from django.db import connection
names=['Organization','Building','Elevator','Technician','Membership','Ticket','TicketEvent','TicketComment','TicketPhoto','MediaAsset','MediaLink','MediaUploadReceipt','WarehouseItem','WarehouseHolding','HomePreference','DutyShift','TicketDeliveryReceipt','PlanningPushDelivery','PushSubscription','PushDelivery','NotificationInbox','AuditEvent']
rows={n:list(getattr(models,n).objects.order_by('pk').values()) for n in names}
rows['users']=list(get_user_model().objects.order_by('pk').values('id','username','is_active'))
migrations=list(MigrationRecorder.Migration.objects.order_by('app','name').values('app','name','applied'))
added=[m for m in migrations if (m['app'],m['name'])==('core','0054_push_ticket_lifecycle')]
assert bool(added)==MIGRATED and len(added)<=1
rows['migrations']=migrations
with connection.cursor() as c:
 c.execute('SELECT oid FROM pg_database WHERE datname=current_database()');rows['database_oid']=c.fetchone()[0]
 c.execute("SELECT is_nullable,column_default,data_type FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='core_pushsubscription' AND column_name='ticket_lifecycle'")
 column=c.fetchone();assert bool(column)==MIGRATED,column
 if MIGRATED:
  assert column[0]=='NO' and column[2]=='boolean' and column[1] in ('false','false::boolean'),column
  c.execute('SELECT id,ticket_lifecycle FROM core_pushsubscription ORDER BY id');flags=dict(c.fetchall())
 else:flags={row['id']:False for row in rows['PushSubscription']}
for row in rows['PushSubscription']:
 observed=flags[row['id']]
 if 'ticket_lifecycle' in row:assert row['ticket_lifecycle']==observed
 row['ticket_lifecycle']=observed
old=next(t for t in rows['Ticket'] if t['title']=='Keep ticket')
assert old['priority']=='ENTRAPMENT' and old['status']=='NEW'
assert len(rows['TicketPhoto'])==1 and len(rows['MediaAsset'])==2 and len(rows['MediaLink'])==2
assert len(rows['WarehouseHolding'])==1 and rows['WarehouseHolding'][0]['quantity']==3
assert sum(x['body']=='Keep work note' for x in rows['TicketComment'])==1
assert rows['DutyShift'][0]['acknowledged_at'] and rows['DutyShift'][0]['acknowledged_by_id']
print(json.dumps(rows,sort_keys=True,default=str))
""".replace('MIGRATED',repr(migrated))
    data=json.loads(output(*command,'exec','-T','api','python','manage.py','shell','-c',script,cwd=root).splitlines()[-1])
    media=Path('/srv/liftcontrol-data/media');assert media.is_dir()
    files={str(p.relative_to(media)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(media.rglob('*')) if p.is_file()}
    assert len(files)>=3,files
    for asset in data['MediaAsset']:assert files[asset['file']]==asset['sha256']
    a=next(x for x in data['MediaAsset'] if str(x['id'])==str(data['TicketPhoto'][0]['asset_id']))
    assert files[data['TicketPhoto'][0]['file']]==a['sha256']
    return hashlib.sha256(json.dumps({'db':data,'files':files},sort_keys=True,default=str).encode()).hexdigest()


def ticket_video(command, root, raw, *, seed=False):
    """Use actual authorized API and original bytes; never inspect production media."""
    script = """import base64, hashlib, uuid
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APIClient
from core.models import Organization, Membership, Ticket, MediaAsset
raw=base64.b64decode(RAW)
seed=SEED
User=get_user_model()
t=Ticket.objects.get(title='Keep ticket')
company=t.organization
if seed:
 foreign=Organization.objects.create(name='Synthetic foreign org')
 owner=User.objects.create_user('synthetic-video-owner')
 Membership.objects.create(organization=company,user=owner,role='ADMIN')
 Membership.objects.create(organization=foreign,user=owner,role='ADMIN')
else:
 foreign=Organization.objects.get(name='Synthetic foreign org')
 owner=User.objects.get(username='synthetic-video-owner')
with override_settings(ALLOWED_HOSTS=['testserver']):
 c=APIClient(); c.force_authenticate(user=owner)
 if seed:
  r=c.post('/api/media/uploads/', {'upload_id':str(uuid.uuid4()),'kind':'ticket','target_id':str(t.pk),'file':SimpleUploadedFile('ci-ticket-immutable.mp4',raw,content_type='video/mp4')},format='multipart',HTTP_X_ORGANIZATION_ID=str(company.pk))
  assert r.status_code==201,r.data
 listing=c.get(f'/api/media/?ticket={t.pk}',HTTP_X_ORGANIZATION_ID=str(company.pk))
 assert listing.status_code==200,listing.data
 assets=[a for a in listing.data['results'] if a['name']=='ci-ticket-immutable.mp4']
 assert len(assets)==1
 a=assets[0]; assert a['content_type']=='video/mp4' and a['size']==len(raw) and a['sha256']==hashlib.sha256(raw).hexdigest()
 assert MediaAsset.objects.get(pk=a['id']).file.read()==raw
 url=a['url']; assert url.endswith('?organization='+str(company.pk))
 full=c.get(url)
 assert full.status_code==200 and full['Content-Type']=='video/mp4' and full['Content-Length']==str(len(raw))
 assert full['Cache-Control']=='private, no-store' and full['Content-Security-Policy']=="default-src 'none'; sandbox"
 assert b''.join(full.streaming_content)==raw
 for value,start,end in [('bytes=0-31',0,31),('bytes=-32',len(raw)-32,len(raw)-1)]:
  r=c.get(url,HTTP_RANGE=value)
  assert r.status_code==206 and r['Content-Range']==f'bytes {start}-{end}/{len(raw)}' and r['Content-Length']=='32'
  assert b''.join(r.streaming_content)==raw[start:end+1]
 assert c.get(url,HTTP_X_ORGANIZATION_ID=str(foreign.pk),HTTP_RANGE='bytes=0-31').status_code==404
 c.force_authenticate(user=None)
 assert c.get(url,HTTP_RANGE='bytes=0-31').status_code in (401,403)
print('EXACT_TICKET_VIDEO_BYTES_AUTH_RANGE_OK',a['id'],a['sha256'])
"""
    script = script.replace('RAW',repr(base64.b64encode(raw).decode())).replace('SEED',repr(seed))
    run(*command,'exec','-T','api','python','manage.py','shell','-c',script,cwd=root)


def run_shell(command,root,script):
    run(*command,'exec','-T','api','python','manage.py','shell','-c',script,cwd=root)


def seeded_queue(command,root):
    # Synthetic endpoints never contacted; attempts/read receipts are just fixture state.
    script="""from datetime import datetime,timezone
from core.models import PushSubscription,PushDelivery,Ticket,TicketDeliveryReceipt
from django.contrib.auth import get_user_model
from django.utils import timezone as clock
u=get_user_model().objects.get(username='restore-check');t=Ticket.objects.get(title='Keep ticket')
sub=PushSubscription.objects.create(organization=t.organization,user=u,endpoint='https://fcm.googleapis.com/fcm/send/isolated-ci-old',p256dh='synthetic-key',auth='synthetic-auth')
PushDelivery.objects.create(organization=t.organization,ticket=t,subscription=sub,kind='created',state='SENT',attempts=1,sent_at=clock.now(),next_attempt_at=datetime(2098,1,1,tzinfo=timezone.utc))
PushDelivery.objects.create(organization=t.organization,ticket=t,subscription=sub,kind='created',state='PENDING',attempts=0,next_attempt_at=datetime(2098,1,1,tzinfo=timezone.utc))
TicketDeliveryReceipt.objects.create(ticket=t,event=t.events.get(action='created'),recipient=u,received_at=clock.now(),read_at=clock.now())
print('EXACT_150_LEGACY_PUSH_QUEUE_SEEDED')
"""
    run_shell(command,root,script)


def lifecycle_business(command,root):
    script="""from datetime import datetime,timezone as tz
from django.db import transaction
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from unittest.mock import patch
from core.models import Organization,Membership,Ticket,Elevator,PushSubscription,PushDelivery
from core.push_notifications import deliver_one
U=get_user_model();u=U.objects.get(username='restore-check');admin=U.objects.get(username='synthetic-video-owner')
org=Organization.objects.get(pk=1);foreign=Organization.objects.get(name='Synthetic foreign org');lift=Elevator.objects.get(inventory_number='KEEP-001')
legacy=PushSubscription.objects.get(endpoint__endswith='isolated-ci-old');assert legacy.ticket_lifecycle is False
sub=PushSubscription.objects.create(organization=org,user=u,endpoint='https://fcm.googleapis.com/fcm/send/isolated-ci-new',p256dh='synthetic-key',auth='synthetic-auth',ticket_lifecycle=True)
other=U.objects.create_user('synthetic-foreign-push-recipient');Membership.objects.create(organization=foreign,user=other,role='DISPATCHER')
foreign_sub=PushSubscription.objects.create(organization=foreign,user=other,endpoint='https://fcm.googleapis.com/fcm/send/isolated-ci-foreign',p256dh='synthetic-key',auth='synthetic-auth',ticket_lifecycle=True)
with override_settings(ALLOWED_HOSTS=['testserver']),patch('django.utils.timezone.now',return_value=datetime(2098,12,27,0,0,tzinfo=tz.utc)):
 manager=APIClient();manager.force_authenticate(admin);manager.credentials(HTTP_X_ORGANIZATION_ID=str(org.pk))
 worker=APIClient();worker.force_authenticate(u);worker.credentials(HTTP_X_ORGANIZATION_ID=str(org.pk))
 def create(title,priority='NORMAL'):
  # The fixture has no active duty; a new ticket remains NEW.
  r=manager.post('/api/tickets/',{'elevator':lift.pk,'title':title,'description':'Синтетическая заявка','priority':priority,'assigned_to':lift.assigned_technician_id},format='json')
  assert r.status_code==201,r.data;t=Ticket.objects.get(pk=r.data['id']);assert t.status=='NEW'
  # Durable dispatch may have reached provider. Explicit simulated SENT; no push call.
  q=PushDelivery.objects.filter(ticket=t,subscription=sub,kind='created');assert q.count()==1
  q.update(state='SENT',attempts=1,sent_at=timezone.now(),next_attempt_at=datetime(2098,1,1,tzinfo=tz.utc))
  return t
 a=create('CI lifecycle completed')
 r=worker.post(f'/api/tickets/{a.pk}/accept/',{},format='json');assert r.status_code==200,r.data
 accepted=PushDelivery.objects.get(ticket=a,subscription=sub,kind='tray_accepted')
 with patch('core.webpush_transport.send',return_value='SENT') as send:
  assert deliver_one(accepted,{})=='SENT';send.assert_called_once()
  payload=send.call_args.args[1];assert payload['lifecycle']=='update' and payload['target']=='ticket-tray' and payload['tray_ticket_id']==a.pk and 'ticket_id' not in payload and payload['recipient_id']==u.pk
 r=worker.post(f'/api/tickets/{a.pk}/complete/',{'work_description':'Синтетическая работа'},format='json');assert r.status_code==200,r.data
 completed=PushDelivery.objects.get(ticket=a,subscription=sub,kind='tray_completed')
 b=create('CI lifecycle canceled')
 r=manager.post(f'/api/tickets/{b.pk}/cancel/',{'reason':'Синтетический дубль'},format='json');assert r.status_code==200,r.data
 canceled=PushDelivery.objects.get(ticket=b,subscription=sub,kind='tray_canceled')
 for row in (completed,canceled):
  with patch('core.webpush_transport.send',return_value='SENT') as send:
   assert deliver_one(row,{})=='SENT';send.assert_called_once();assert send.call_args.args[1]['lifecycle']=='close'
 alarm=create('CI lifecycle unacknowledged alarm','ENTRAPMENT')
 r=worker.post(f'/api/tickets/{alarm.pk}/accept/',{},format='json');assert r.status_code==200,r.data
 assert not alarm.events.filter(action='entrapment_acknowledged').exists()
 assert not PushDelivery.objects.filter(ticket=alarm,kind__startswith='tray_').exists()
 original=PushDelivery.objects.get(ticket=alarm,subscription=sub,kind='created')
 with patch('core.webpush_transport.send',return_value='SENT') as send:
  assert deliver_one(original,{})=='SENT';send.assert_called_once();assert send.call_args.args[1]['priority']=='ENTRAPMENT'
 acknowledged=create('CI lifecycle acknowledged alarm','ENTRAPMENT')
 r=worker.post(f'/api/tickets/{acknowledged.pk}/accept/',{},format='json');assert r.status_code==200,r.data
 acknowledged.refresh_from_db()
 r=worker.post(f'/api/tickets/{acknowledged.pk}/acknowledge-entrapment/',{'expected_updated_at':acknowledged.updated_at.isoformat()},format='json');assert r.status_code==200,r.data
 assert acknowledged.events.filter(action='entrapment_acknowledged').count()==1
 ack_control=PushDelivery.objects.get(ticket=acknowledged,subscription=sub,kind='tray_acknowledged')
 ack_original=PushDelivery.objects.get(ticket=acknowledged,subscription=sub,kind='created')
 with patch('core.webpush_transport.send',return_value='SENT') as send:
  assert deliver_one(ack_original,{})=='SUPERSEDED';send.assert_not_called()
  assert deliver_one(ack_control,{})=='SENT';send.assert_called_once()
  payload=send.call_args.args[1];assert payload['lifecycle']=='update' and payload['tray_ticket_id']==acknowledged.pk and 'priority' not in payload
 assert not PushDelivery.objects.filter(subscription__in=(legacy,foreign_sub),kind__startswith='tray_').exists()
 assert not PushDelivery.objects.filter(ticket__in=(a,b,alarm,acknowledged),subscription=foreign_sub).exists()
 # Ensure actual committed lifecycle outbox rows remain available across rollback;
 # scheduled background workers stopped and their next attempts far future.
 PushDelivery.objects.filter(ticket__in=(a,b,alarm,acknowledged)).update(next_attempt_at=datetime(2098,1,1,tzinfo=tz.utc))
 print('EXACT_151_COMMITTED_LIFECYCLE_AND_UNACK_ALARM_OK')
"""
    run_shell(command,root,script)


def monthly_readback(command,root):
    script="""from datetime import datetime,timedelta,timezone as tz
import json,hashlib
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APIClient
from unittest.mock import patch
from core.models import Organization,Elevator,Ticket,PushSubscription,PushDelivery
from core.push_notifications import deliver_one
at=datetime(2098,12,27,0,0,tzinfo=tz.utc)+timedelta(seconds=1)
company=Organization.objects.get(pk=1);foreign=Organization.objects.get(name='Synthetic foreign org');lift=Elevator.objects.get(inventory_number='KEEP-001')
U=get_user_model();u=U.objects.get(username='restore-check');admin=U.objects.get(username='synthetic-video-owner')
url=f'/api/home/attention/{lift.pk}/monthly/'
with override_settings(ALLOWED_HOSTS=['testserver']),patch('django.utils.timezone.now',return_value=at):
 c=APIClient(); c.force_authenticate(user=admin)
 r=c.get(url,HTTP_X_ORGANIZATION_ID=str(company.pk));assert r.status_code==200,r.data
 data=r.json(); rows=data['tickets']; assert data['lift']['id']==lift.pk and data['total']==3 and data['next_before'] is None
 assert [t['title'] for t in rows]==['CI lifecycle acknowledged alarm','CI lifecycle unacknowledged alarm','CI lifecycle completed']
 assert [t['status'] for t in rows]==['IN_PROGRESS','IN_PROGRESS','DONE']
 assert [t['description'] for t in rows]==['Синтетическая заявка']*3 and rows[2]['resolution']=='Синтетическая работа'
 assert rows[0]['priority']==rows[1]['priority']=='ENTRAPMENT' and rows[0]['resolution']==rows[1]['resolution']==''
 assert r['Cache-Control']=='private, no-store'
 c.force_authenticate(user=u);r=c.get(url,HTTP_X_ORGANIZATION_ID=str(company.pk));assert r.status_code==200 and r.json()==data
 c.force_authenticate(user=admin);assert c.get(url,HTTP_X_ORGANIZATION_ID=str(foreign.pk)).status_code==404
 c.force_authenticate(user=None);assert c.get(url).status_code in (401,403)
 rows=list(PushDelivery.objects.filter(kind__startswith='tray_').order_by('pk'));assert {r.kind for r in rows}=={'tray_accepted','tray_completed','tray_canceled','tray_acknowledged'} and all(r.state=='PENDING' for r in rows)
 for row in rows:
  with patch('core.webpush_transport.send',return_value='SENT') as send:
   status=deliver_one(row,{})
   if row.kind=='tray_accepted':assert status=='SUPERSEDED';send.assert_not_called()
   else:
    assert status=='SENT';send.assert_called_once();payload=send.call_args.args[1];assert payload['target']=='ticket-tray' and payload['lifecycle']==('update' if row.kind=='tray_acknowledged' else 'close')
 sub=PushSubscription.objects.get(endpoint__endswith='isolated-ci-new')
 for title,ack in [('CI lifecycle unacknowledged alarm',False),('CI lifecycle acknowledged alarm',True)]:
  t=Ticket.objects.get(title=title);assert bool(t.events.filter(action='entrapment_acknowledged').exists())==ack
  with patch('core.webpush_transport.send',return_value='SENT') as send:
   status=deliver_one(PushDelivery.objects.get(ticket=t,subscription=sub,kind='created'),{})
   if ack:assert status=='SUPERSEDED';send.assert_not_called()
   else:assert status=='SENT';send.assert_called_once();assert send.call_args.args[1]['priority']=='ENTRAPMENT'
print(hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False).encode()).hexdigest())
"""
    return output(*command,'exec','-T','api','python','manage.py','shell','-c',script,cwd=root).splitlines()[-1]


def exact_package(path,version,commit):
    assert (path/'VERSION.txt').read_text().strip()==version
    assert (path/'SOURCE_COMMIT.txt').read_text().strip()==commit
    run('sha256sum','--check','--strict','PATCH.sha256',cwd=path)
    return json.loads((path/'SERVER_IMAGE.json').read_text())


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--previous-package',required=True,type=Path)
    parser.add_argument('--previous-version',required=True,choices=('0.13.150',))
    parser.add_argument('--previous-sha',required=True)
    parser.add_argument('--previous-image-sha256',required=True)
    parser.add_argument('--previous-config-id',required=True)
    parser.add_argument('--previous-image-id',required=True)
    parser.add_argument('--package',required=True,type=Path)
    parser.add_argument('--candidate-sha',required=True)
    parser.add_argument('--candidate-image-sha256',required=True)
    parser.add_argument('--candidate-config-id',required=True)
    parser.add_argument('--candidate-image-id',required=True)
    parser.add_argument('--video-fixture',required=True,type=Path)
    options=parser.parse_args()
    global NEXT_COMMIT,PREV_VERSION,PREV_COMMIT
    import re
    assert re.fullmatch(r'[0-9a-f]{40}',options.candidate_sha)
    assert re.fullmatch(r'[0-9a-f]{64}',options.candidate_image_sha256)
    assert re.fullmatch(r'sha256:[0-9a-f]{64}',options.candidate_config_id)
    assert re.fullmatch(r'sha256:[0-9a-f]{64}',options.candidate_image_id)
    assert (options.previous_version,options.previous_sha) == ('0.13.150','7dffd8d7f4e21ddbc6d4298d65c2e62c8e7c9554')
    assert options.candidate_sha=='e5d129f2737f4dc6838169d56495fcfadc180253'
    assert re.fullmatch(r'[0-9a-f]{64}',options.previous_image_sha256)
    assert re.fullmatch(r'sha256:[0-9a-f]{64}',options.previous_config_id)
    assert re.fullmatch(r'sha256:[0-9a-f]{64}',options.previous_image_id)
    PREV_VERSION,PREV_COMMIT=options.previous_version,options.previous_sha
    NEXT_COMMIT=options.candidate_sha
    raw_video=options.video_fixture.read_bytes()
    assert 0<len(raw_video)<=1024*1024
    if os.environ.get('GITHUB_ACTIONS')!='true' or os.environ.get('RUNNER_ENVIRONMENT')!='github-hosted' or os.geteuid()!=0:
        raise RuntimeError('Only an isolated root GitHub Actions runner is supported')
    root=Path('/opt/liftcontrol')
    if root.exists() or Path('/srv/liftcontrol-data').exists():
        raise RuntimeError('Refusing to overwrite an existing installation')
    root.mkdir(parents=True,mode=0o755)
    previous=options.previous_package.resolve()
    package=options.package.resolve()
    spec140=exact_package(previous,PREV_VERSION,PREV_COMMIT)
    spec141=exact_package(package,NEXT_VERSION,NEXT_COMMIT)
    assert spec140['sha256']==options.previous_image_sha256
    assert spec141['sha256']==options.candidate_image_sha256
    assert spec140['config_id']==options.previous_config_id
    assert spec140['image_id']==options.previous_image_id
    assert spec141['config_id']==options.candidate_config_id
    assert spec141['image_id']==options.candidate_image_id
    driver=output('docker','info','--format','{{.Driver}}')
    assert driver in ('overlay2','overlayfs')
    id140=spec140['config_id' if driver=='overlay2' else 'image_id']
    id141=spec141['config_id' if driver=='overlay2' else 'image_id']
    run('python3',str(previous/'load-release-image.py'),str(previous),PREV_VERSION,PREV_COMMIT,'liftcontrol-api:predecessor-exact')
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
        run('docker','tag','liftcontrol-api:predecessor-exact','liftcontrol-api:0.6')
        run(*command,'up','-d','db',cwd=root)
        for attempt in range(60):
            ready=subprocess.run(command+['exec','-T','db','pg_isready','-h','127.0.0.1','-U','postgres','-d','liftcontrol'],capture_output=True)
            if ready.returncode==0:break
            time.sleep(1)
        sql="CREATE ROLE liftapp LOGIN PASSWORD 'ci-only-application-password'; CREATE SCHEMA app AUTHORIZATION postgres; GRANT USAGE ON SCHEMA app TO liftapp; ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA app GRANT SELECT,INSERT,UPDATE,DELETE ON TABLES TO liftapp; ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA app GRANT USAGE,SELECT ON SEQUENCES TO liftapp;"
        run(*command,'exec','-T','db','psql','-U','postgres','-d','liftcontrol','-v','ON_ERROR_STOP=1','-c',sql,cwd=root)
        run(*command,'--profile','maintenance','run','--rm','--no-deps','migrate',cwd=root)
        seed="""import io
from PIL import Image
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from core.models import Building,Elevator,Ticket,TicketPhoto,Technician,Membership,TicketEvent,TicketComment,WarehouseItem,WarehouseHolding,HomePreference,DutyShift
from datetime import datetime,timedelta,timezone as tz
u=get_user_model().objects.create_user('restore-check')
tech=Technician.objects.create(full_name='Synthetic mechanic')
Membership.objects.create(organization_id=1,user=u,technician=tech,role='MECHANIC')
old=datetime(2020,1,1,0,0,tzinfo=tz.utc)
DutyShift.objects.create(organization_id=1,technician=tech,start=old,end=old+timedelta(days=1),acknowledged_at=old,acknowledged_by=u)
b=Building.objects.create(name='Keep building',address='Keep address')
e=Elevator.objects.create(building=b,inventory_number='KEEP-001',assigned_technician=tech)
t=Ticket.objects.create(elevator=e,building=b,title='Keep ticket',description='Keep report',priority='ENTRAPMENT',assigned_to=tech,created_by=u)
TicketEvent.objects.create(organization_id=1,ticket=t,actor=u,action='created',after='NEW')
TicketComment.objects.create(organization_id=1,ticket=t,author=u,body='Keep work note')
item=WarehouseItem.objects.create(organization_id=1,name='Keep part',article='KEEP-PART',on_hand=8)
WarehouseHolding.objects.create(item=item,technician=tech,quantity=3)
HomePreference.objects.update_or_create(organization_id=1,defaults={'attention_count':4})
buffer=io.BytesIO()
Image.new('RGB',(16,16),'green').save(buffer,format='PNG')
p=TicketPhoto(organization_id=1,ticket=t,uploaded_by=u)
p.file.save('legacy.png',ContentFile(buffer.getvalue()))
print('LEGACY_MEDIA_SEEDED')
"""
        run(*command,'run','--rm','--no-deps','-T','--entrypoint','python','-e','DB_USER=postgres','-e','DB_PASSWORD=ci-only-database-password','api','manage.py','shell','-c',seed,cwd=root)
        run(*command,'up','-d','api',cwd=root)
        health(PREV_VERSION)
        check_image(command,root,'api',id140,PREV_COMMIT)
        # Establish the installed .143 shape using its published, verified package.
        run('bash',str(previous/'update-panel.sh'),cwd=previous,env=dict(os.environ,LIFTCONTROL_AUTO_EXPECTED_VERSION=PREV_VERSION))
        stop_timers()
        current=command+['-f',str(root/'compose.updates.yaml'),'-f',str(root/'compose.media.yaml'),
                         '-f',str(root/'compose.uploads.yaml'),'-f',str(root/'compose.inspections.yaml'),
                         '-f',str(root/'compose.backups.yaml')]
        health(PREV_VERSION)
        for service in ('api','inspection-reminder-worker'):
            check_image(current,root,service,id140,PREV_COMMIT)
        ticket_video(current, root, raw_video, seed=True)
        seeded_queue(current,root)
        lifecycle_business(current,root)
        monthly=monthly_readback(current,root)
        before=snapshot(current,root,migrated=True)
        print('PREDECESSOR_BUSINESS_SNAPSHOT',before)
        backups=root/'backups'
        old_points=set(backups.iterdir())
        run('bash',str(package/'update-panel.sh'),cwd=package,env=dict(os.environ,LIFTCONTROL_AUTO_EXPECTED_VERSION=PREV_VERSION))
        stop_timers()
        health(NEXT_VERSION)
        for service in ('api','inspection-reminder-worker'):
            check_image(current,root,service,id141,NEXT_COMMIT)
        assert snapshot(current,root,migrated=True)==before
        ticket_video(current, root, raw_video)
        run('docker','run','--rm','--network','none','--tmpfs','/tmp:rw,mode=1777','-e','DJANGO_DEBUG=True','-e','DB_ENGINE=sqlite','-e','DJANGO_SQLITE_PATH=/tmp/check.sqlite3','-e','DJANGO_MEDIA_ROOT=/tmp/media','--entrypoint','python',id141,'manage.py','test','core.tests_ticket_tray','core.tests_tray_accept','core.tests_push_reliability','core.test_duty_auto_accept','core.tests_repair_prefill','--noinput')
        print('EXACT_151_PUSH_TRAY_REGRESSIONS_OK_SQLITE')
        new_points=set(backups.iterdir())-old_points
        assert len(new_points)==1,new_points
        point=new_points.pop()
        assert (point/'installed-source.txt').read_text().strip()==NEXT_COMMIT
        rollback=point/'compose.rollback.yaml'
        assert rollback.is_file()
        assert (point/'database.dump').stat().st_size>0
        assert monthly_readback(current,root)==monthly
        after_new=snapshot(current,root,migrated=True)
        assert after_new==before
        print('EXACT_NEW_LIFECYCLE_STATE_SNAPSHOT',after_new)
        # The real installer's rollback recipe must reference the actual prior
        # prebuilt image, not a local rebuild. Do not restore or reverse DB.
        old=current+['-f',str(rollback)]
        cfg=json.loads(output(*old,'config','--format','json',cwd=root))
        for service in ('api','inspection-reminder-worker'):
            tag=cfg['services'][service]['image']
            assert output('docker','image','inspect','--format','{{.Id}}',tag)==id140
        run('docker','tag',id140,'liftcontrol-api:0.6')
        run(*old,'up','-d','--no-build','--no-deps','--force-recreate','api','inspection-reminder-worker',cwd=root)
        health(PREV_VERSION)
        for service in ('api','inspection-reminder-worker'):
            check_image(old,root,service,id140,PREV_COMMIT)
        assert snapshot(old,root,migrated=True)==after_new
        assert monthly_readback(old,root)==monthly
        assert snapshot(old,root,migrated=True)==before
        ticket_video(old, root, raw_video)
        print('EXACT_PREDECESSOR_ROLLBACK_SAME_DATABASE',after_new)
        run('bash',str(package/'update-panel.sh'),cwd=package,env=dict(os.environ,LIFTCONTROL_AUTO_EXPECTED_VERSION=PREV_VERSION))
        stop_timers()
        health(NEXT_VERSION)
        for service in ('api','inspection-reminder-worker'):
            check_image(current,root,service,id141,NEXT_COMMIT)
        assert monthly_readback(current,root)==monthly
        assert snapshot(current,root,migrated=True)==before
        ticket_video(current, root, raw_video)
        print('EXACT_151_INSTALL_ROLLBACK_RETRY_DB_MEDIA_PUSH_OK',before)
    finally:
        if 'current' in locals():
            subprocess.run(current+['down','--volumes','--remove-orphans'],cwd=root,check=False)
        else:
            subprocess.run(command+['down','--volumes','--remove-orphans'],cwd=root,check=False)


if __name__=='__main__':
    main()


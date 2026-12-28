"""Disposable exact-image .147 -> .148 transition; no live application or database."""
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
NEXT_VERSION='0.13.148'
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


def snapshot(command,root,*,expect_new=False):
    script="""import json
from core import models
from django.contrib.auth import get_user_model
from django.db.migrations.recorder import MigrationRecorder
from django.db import connection
names=['Organization','Building','Elevator','Technician','Membership','Ticket','TicketEvent','TicketComment','TicketPhoto','MediaAsset','MediaLink','MediaUploadReceipt','WarehouseItem','WarehouseHolding','HomePreference','DutyShift','TicketDeliveryReceipt','PlanningPushDelivery','PushSubscription']
rows={n:list(getattr(models,n).objects.order_by('pk').values()) for n in names}
rows['users']=list(get_user_model().objects.order_by('pk').values('id','username','is_active'))
rows['migrations']=list(MigrationRecorder.Migration.objects.order_by('app','name').values('app','name','applied'))
with connection.cursor() as c:
 c.execute('SELECT oid FROM pg_database WHERE datname=current_database()')
 rows['database_oid']=c.fetchone()[0]
assert rows['Ticket'][0]['priority']=='ENTRAPMENT' and rows['Ticket'][0]['status']=='NEW'
rows['duty_audit']=list(models.AuditEvent.objects.filter(action__in=['ticket.auto_accepted','duty.shift_taken','duty.assignment','duty.auto_accepted']).order_by('pk').values())
rows['duty_reminders']=list(models.NotificationInbox.objects.filter(event_type='duty_shift_reminder').order_by('pk').values())
assert len(rows['TicketPhoto'])==1 and len(rows['MediaAsset'])==2 and len(rows['MediaLink'])==2
assert len(rows['WarehouseHolding'])==1 and rows['WarehouseHolding'][0]['quantity']==3
assert len(rows['TicketComment'])==1
assert rows['DutyShift'][0]['acknowledged_at'] and rows['DutyShift'][0]['acknowledged_by_id']
print(json.dumps(rows,sort_keys=True,default=str))
"""
    data=json.loads(output(*command,'exec','-T','api','python','manage.py','shell','-c',script,cwd=root).splitlines()[-1])
    assert len(data['Ticket']) == (2 if expect_new else 1)
    assert len(data['DutyShift']) == (3 if expect_new else 1)
    if expect_new:
        assert data['Ticket'][1]['status']=='IN_PROGRESS' and data['Ticket'][1]['accepted_at']
        assert data['DutyShift'][1]['acknowledged_at'] and data['DutyShift'][1]['acknowledged_by_id']
        assert data['DutyShift'][2]['acknowledged_at'] is None and data['DutyShift'][2]['acknowledged_by_id'] is None
        assert len(data['duty_reminders'])==1 and len(data['duty_audit'])==5
        autos=[a for a in data['duty_audit'] if a['action']=='duty.auto_accepted']
        assert len(autos)==2
        for row in data['DutyShift'][1:]:
            a=next(a for a in autos if str(a['object_id'])==str(row['id']))
            assert a['organization_id']==row['organization_id'] and a['actor_id'] is None
        assert not any(a['action']=='duty.shift_taken' and str(a['object_id'])==str(data['DutyShift'][2]['id']) for a in data['duty_audit'])
    else:
        assert len(data['TicketEvent'])==1 and not data['duty_reminders'] and not data['duty_audit']
    media=Path('/srv/liftcontrol-data/media')
    assert media.is_dir()
    files={str(p.relative_to(media)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(media.rglob('*')) if p.is_file()}
    assert len(files)>=3,files
    for asset in data['MediaAsset']:
        assert files[asset['file']]==asset['sha256']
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


def duty_readback(command,root,*,expect_auto_api):
    script="""from datetime import datetime,timedelta,timezone as tz
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APIClient
from core.models import Organization,DutyShift,AuditEvent
at=datetime(2098,12,27,0,0,tzinfo=tz.utc)
U=get_user_model()
company=Organization.objects.get(name='Synthetic foreign org')
pending=DutyShift.objects.get(organization=company)
manual=DutyShift.objects.get(organization_id=1,start=at-timedelta(hours=1))
u=U.objects.get(username='restore-check')
v=U.objects.get(username='synthetic-pending-mechanic')
assert pending.acknowledged_at is None and pending.acknowledged_by_id is None
assert manual.acknowledged_at==at+timedelta(minutes=1) and manual.acknowledged_by_id==u.pk
for shift,member,confirmed in [(manual,u,True),(pending,v,False)]:
 event=AuditEvent.objects.get(organization=shift.organization,action='duty.auto_accepted',object_id=str(shift.pk),actor__isnull=True)
 assert event.details['identity']==[shift.technician_id,shift.start.astimezone(tz.utc).isoformat()]
 assert event.details['effective_at']==at.isoformat()
 assert AuditEvent.objects.filter(organization=shift.organization,action='duty.shift_taken',object_id=str(shift.pk)).count()==int(confirmed)
 with override_settings(ALLOWED_HOSTS=['testserver']),patch('django.utils.timezone.now',return_value=at+timedelta(minutes=2)):
  c=APIClient(); c.force_authenticate(user=member); c.credentials(HTTP_X_ORGANIZATION_ID=str(shift.organization_id))
  res=c.get('/api/me/'); assert res.status_code==200,res.data
  data=res.data['duty_shift']
  assert data['id']==shift.pk and data['acknowledged_at']==shift.acknowledged_at
  if EXPECT_AUTO: assert data['auto_accepted_at']==at
  else: assert 'auto_accepted_at' not in data
print('EXACT_148_DUTY_AUDIT_CONTACT_READBACK_OK',EXPECT_AUTO)
"""
    script=script.replace('EXPECT_AUTO',repr(expect_auto_api))
    run(*command,'exec','-T','api','python','manage.py','shell','-c',script,cwd=root)


def exact_package(path,version,commit):
    assert (path/'VERSION.txt').read_text().strip()==version
    assert (path/'SOURCE_COMMIT.txt').read_text().strip()==commit
    run('sha256sum','--check','--strict','PATCH.sha256',cwd=path)
    return json.loads((path/'SERVER_IMAGE.json').read_text())


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--previous-package',required=True,type=Path)
    parser.add_argument('--previous-version',required=True,choices=('0.13.147',))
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
    assert (options.previous_version,options.previous_sha) == ('0.13.147','bfaa73e8086eecb773deeae0119fe489477cf7b9')
    assert options.candidate_sha=='5dc0a932ec406b518c599ce5b6f32234a82c2bfc'
    assert re.fullmatch(r'[0-9a-f]{64}',options.previous_image_sha256)
    assert re.fullmatch(r'sha256:[0-9a-f]{64}',options.previous_config_id)
    assert re.fullmatch(r'sha256:[0-9a-f]{64}',options.previous_image_id)
    PREV_VERSION,PREV_COMMIT=options.previous_version,options.previous_sha
    NEXT_COMMIT=options.candidate_sha
    raw_video=options.video_fixture.read_bytes()
    assert 0<len(raw_video)<=1024*1024
    if os.environ.get('GITHUB_ACTIONS')!='true' or os.geteuid()!=0:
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
        before=snapshot(current,root)
        print('PREDECESSOR_BUSINESS_SNAPSHOT',before)
        backups=root/'backups'
        old_points=set(backups.iterdir())
        run('bash',str(package/'update-panel.sh'),cwd=package,env=dict(os.environ,LIFTCONTROL_AUTO_EXPECTED_VERSION=PREV_VERSION))
        stop_timers()
        health(NEXT_VERSION)
        for service in ('api','inspection-reminder-worker'):
            check_image(current,root,service,id141,NEXT_COMMIT)
        assert snapshot(current,root)==before
        ticket_video(current, root, raw_video)
        run('docker','run','--rm','--network','none','--tmpfs','/tmp:rw,mode=1777','-e','DJANGO_DEBUG=True','-e','DB_ENGINE=sqlite','-e','DJANGO_SQLITE_PATH=/tmp/check.sqlite3','-e','DJANGO_MEDIA_ROOT=/tmp/media','--entrypoint','python',id141,'manage.py','test','core.tests_push_reliability.PushReliabilityTests.test_accept_after_reassignment_keeps_pending_entrapment_alarm','core.test_duty_auto_accept','--noinput')
        print('EXACT_148_REASSIGNED_ALARM_AND_AUTO_DUTY_REGRESSION_OK')
        new_points=set(backups.iterdir())-old_points
        assert len(new_points)==1,new_points
        point=new_points.pop()
        assert (point/'installed-source.txt').read_text().strip()==NEXT_COMMIT
        rollback=point/'compose.rollback.yaml'
        assert rollback.is_file()
        assert (point/'database.dump').stat().st_size>0
        # Exercise the new, exact installed runtime before rolling back; no real push transport.
        new_business="""from datetime import datetime,time,timedelta,timezone as tz
from zoneinfo import ZoneInfo
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APIClient
from core.models import Organization,Technician,DutyShift,Ticket,AuditEvent,NotificationInbox,Elevator,Membership,PushSubscription,PlanningPushDelivery
from core.duty_shift_reminders import process_reminders,TARGET
from core.duty_auto_accept import process_auto_acceptance
from core.planning_push import deliver
company=Organization.objects.get(pk=1)
company.timezone='Asia/Yakutsk'; company.save(update_fields=['timezone'])
u=get_user_model().objects.get(username='restore-check')
tech=Technician.objects.get(full_name='Synthetic mechanic')
e=Elevator.objects.get(inventory_number='KEEP-001')
manager=get_user_model().objects.create_user('synthetic-manager')
Membership.objects.create(organization=company,user=manager,role='ADMIN')
sub=PushSubscription.objects.create(organization=company,user=u,endpoint='https://fcm.googleapis.com/fcm/send/ci-route',p256dh='test',auth='test')
zone=ZoneInfo(company.timezone)
at=datetime(2098,12,27,0,0,tzinfo=tz.utc)  # fixed synthetic future, no real worker race
with patch('django.utils.timezone.now',return_value=at-timedelta(hours=1)):
 shift=DutyShift.objects.create(organization=company,technician=tech,start=at-timedelta(hours=1),end=at+timedelta(days=2),assignment_mode='DUTY')
with override_settings(ALLOWED_HOSTS=['testserver']),patch('django.utils.timezone.now',return_value=at):
 c=APIClient(); c.force_authenticate(user=u); c.credentials(HTTP_X_ORGANIZATION_ID=str(company.pk))
 res=c.post('/api/tickets/',{'elevator':e.pk,'title':'CI autoaccept','assigned_to':tech.pk},format='json')
 assert res.status_code==201,res.data
 t=Ticket.objects.get(pk=res.data['id']); assert t.status=='IN_PROGRESS' and t.accepted_at and t.duty_shift_id==shift.pk
 assert process_auto_acceptance(at)==1 and process_auto_acceptance(at)==0
 shift.refresh_from_db(); assert shift.acknowledged_at is None and shift.acknowledged_by_id is None
 r=c.get('/api/me/'); assert r.status_code==200 and r.data['duty_shift']['auto_accepted_at']==at and r.data['duty_shift']['acknowledged_at'] is None
 assert process_reminders(at)==1 and process_reminders(at)==0
 notice=NotificationInbox.objects.get(event_type=TARGET,organization=company,user=u)
 detail=c.get(f'/api/push/inbox/{notice.pk}/?organization={company.pk}'); assert detail.status_code==200,detail.data
 context=detail.data['duty_context']
 with patch('django.utils.timezone.now',return_value=at+timedelta(minutes=1)):
  c.force_authenticate(user=manager)
  shift.refresh_from_db()
  res=c.post(f'/api/duty/{shift.pk}/assignment/',{'assignment_mode':'LIFT','expected_updated_at':shift.updated_at.isoformat()},format='json'); assert res.status_code==200,res.data
  c.force_authenticate(user=u)
  res=c.post(f'/api/duty/{shift.pk}/acknowledge/',{'push_context':context},format='json'); assert res.status_code in (400,403),res.data
  detail=c.get(f'/api/push/inbox/{notice.pk}/?organization={company.pk}'); assert detail.status_code==200,detail.data
  fresh=detail.data['duty_context']
  assert process_reminders(at+timedelta(minutes=1))==0
  assert NotificationInbox.objects.filter(event_type=TARGET,organization=company,user=u).count()==1
  row=PlanningPushDelivery.objects.get(notification=notice,subscription=sub)
  with patch('core.planning_push.send',return_value='SENT') as send:
   assert deliver(row,{})=='SENT'
   send.assert_called_once()
  res=c.post(f'/api/duty/{shift.pk}/acknowledge/',{'push_context':fresh},format='json'); assert res.status_code==200,res.data
  assert res.data['auto_accepted_at']==at and res.data['acknowledged_at']==at+timedelta(minutes=1)
 shift.refresh_from_db(); assert shift.acknowledged_at==at+timedelta(minutes=1) and shift.acknowledged_by_id==u.pk
 assert AuditEvent.objects.filter(action='ticket.auto_accepted',object_id=str(t.pk)).count()==1
 assert AuditEvent.objects.filter(action='duty.shift_taken',object_id=str(shift.pk)).count()==1
foreign=Organization.objects.get(name='Synthetic foreign org')
foreign.timezone='Asia/Yakutsk'; foreign.save(update_fields=['timezone'])
pending_user=get_user_model().objects.create_user('synthetic-pending-mechanic')
pending_tech=Technician.objects.create(organization=foreign,full_name='Synthetic pending mechanic')
Membership.objects.create(organization=foreign,user=pending_user,technician=pending_tech,role='MECHANIC')
with patch('django.utils.timezone.now',return_value=at-timedelta(hours=1)):
 pending=DutyShift.objects.create(organization=foreign,technician=pending_tech,start=at-timedelta(hours=1),end=at+timedelta(days=2))
with patch('django.utils.timezone.now',return_value=at):
 assert process_auto_acceptance(at)==1 and process_auto_acceptance(at)==0
 pending.refresh_from_db(); assert pending.acknowledged_at is None and pending.acknowledged_by_id is None
print('EXACT_ROUTING_CHANGE_REMINDER_DELIVERY_AND_FRESH_ACK_OK')
"""
        run(*current,'exec','-T','api','python','manage.py','shell','-c',new_business,cwd=root)
        duty_readback(current,root,expect_auto_api=True)
        after_new=snapshot(current,root,expect_new=True)
        print('EXACT_NEW_DUTY_STATE_SNAPSHOT',after_new)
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
        duty_readback(old,root,expect_auto_api=False)
        assert snapshot(old,root,expect_new=True)==after_new
        ticket_video(old, root, raw_video)
        print('EXACT_PREDECESSOR_ROLLBACK_SAME_DATABASE',after_new)
        run('bash',str(package/'update-panel.sh'),cwd=package,env=dict(os.environ,LIFTCONTROL_AUTO_EXPECTED_VERSION=PREV_VERSION))
        stop_timers()
        health(NEXT_VERSION)
        for service in ('api','inspection-reminder-worker'):
            check_image(current,root,service,id141,NEXT_COMMIT)
        duty_readback(current,root,expect_auto_api=True)
        assert snapshot(current,root,expect_new=True)==after_new
        ticket_video(current, root, raw_video)
        print('EXACT_148_INSTALL_ROLLBACK_RETRY_DB_MEDIA_OK',after_new)
    finally:
        if 'current' in locals():
            subprocess.run(current+['down','--volumes','--remove-orphans'],cwd=root,check=False)
        else:
            subprocess.run(command+['down','--volumes','--remove-orphans'],cwd=root,check=False)


if __name__=='__main__':
    main()


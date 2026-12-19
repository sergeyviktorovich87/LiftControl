"""Synthetic migration and backup smoke for product feedback; not a production tool."""
import hashlib
import io
import json
import os
from pathlib import Path
import sys
from uuid import UUID

repo_root = Path(__file__).resolve().parent.parent
backend_root = Path(os.environ.get('FEEDBACK_BACKEND_ROOT', str(repo_root / 'backend'))).resolve()
if not (backend_root / 'liftcontrol' / 'settings.py').is_file():
    raise RuntimeError(f'Feedback smoke backend root does not contain LiftControl: {backend_root}')
sys.path.insert(0, str(backend_root))
os.environ.setdefault('DJANGO_SETTINGS_MODULE','liftcontrol.settings')
import django
django.setup()
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client
from core.models import Membership, Organization

MODE, RECORD = sys.argv[1:]
manifest = Path(RECORD)
password = 'Synthetic-LiftControl-CI-only-19!'
key = UUID('58e57b0a-936d-4caa-a693-dad1c5831777')


def client(name, company):
    browser = Client()
    assert browser.login(username=name, password=password), name
    browser.defaults['HTTP_X_ORGANIZATION_ID'] = str(company)
    return browser


def assert_scope(meta):
    own=client('feedback-author',meta['one'])
    admin=client('feedback-admin',meta['one'])
    colleague=client('feedback-peer',meta['one'])
    outsider=client('feedback-outsider',meta['two'])
    path=meta['photo_url']
    for browser in (own,admin):
        photo=browser.get(path)
        assert photo.status_code==200, photo.status_code
        assert photo['Cache-Control']=='private, no-store'
        assert hashlib.sha256(photo.content).hexdigest()==meta['photo_sha']
    assert colleague.get(path).status_code==404
    assert outsider.get(path).status_code==404
    assert Client().get(path).status_code in (401,403)
    assert colleague.get('/api/feedback/?scope=queue').status_code==403
    rows=admin.get('/api/feedback/?scope=queue')
    assert rows.status_code==200 and rows.json()['count']==1
    assert rows.json()['results'][0]['id']==meta['id']
    assert own.get('/api/feedback/').json()['count']==1
    assert outsider.get('/api/feedback/?scope=queue').json()['count']==0


if MODE=='baseline':
    with connection.cursor() as cur:
        assert 'core_productfeedback' not in connection.introspection.table_names(cur)
    one=Organization.objects.create(name='Synthetic feedback A')
    two=Organization.objects.create(name='Synthetic feedback B')
    for name,org,role in [('feedback-author',one,'DISPATCHER'),('feedback-admin',one,'ADMIN'),
                          ('feedback-peer',one,'DIRECTOR'),('feedback-outsider',two,'ADMIN')]:
        user=get_user_model().objects.create_user(name,password=password)
        Membership.objects.create(user=user,organization=org,role=role)
    manifest.write_text(json.dumps({'one':one.pk,'two':two.pk}))
elif MODE=='seed':
    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image
    from core.models import ProductFeedback
    meta=json.loads(manifest.read_text())
    own=client('feedback-author',meta['one'])
    with connection.cursor() as cur:
        cur.execute("SELECT current_user, (SELECT rolsuper FROM pg_roles WHERE rolname=current_user)")
        assert cur.fetchone()==('feedback_app',False)
    buffer=io.BytesIO()
    exif=Image.Exif()
    exif[0x010f]='SyntheticVendor'
    exif[0x0112]=6
    Image.new('RGB',(12,16),'red').save(buffer,'JPEG',comment=b'SyntheticComment',exif=exif)
    def post():
        return own.post('/api/feedback/',
                        {'kind':'BUG','description':'Synthetic feedback API restore',
                         'photo':SimpleUploadedFile('synthetic.jpg',buffer.getvalue(),'image/jpeg')},
                        HTTP_IDEMPOTENCY_KEY=str(key))
    created=post()
    assert created.status_code==201, created.content
    retry=post()
    assert retry.status_code==200 and retry.json()['id']==created.json()['id']
    assert ProductFeedback.objects.count()==1
    meta.update(id=created.json()['id'],photo_url=created.json()['photo_url'])
    photo=own.get(meta['photo_url'])
    assert photo.status_code==200
    assert b'SyntheticVendor' not in photo.content and b'SyntheticComment' not in photo.content
    with Image.open(io.BytesIO(photo.content)) as reopened:
        assert reopened.size==(16,12) and not reopened.getexif()
    meta['photo_sha']=hashlib.sha256(photo.content).hexdigest()
    manifest.write_text(json.dumps(meta))
    assert_scope(meta)
elif MODE=='restore':
    from core.models import ProductFeedback
    meta=json.loads(manifest.read_text())
    assert_scope(meta)
    assert ProductFeedback.objects.count()==1
    row=ProductFeedback.objects.get(pk=meta['id'])
    assert row.idempotency_key==key and row.request_fingerprint and row.author.username=='feedback-author'
    assert hashlib.sha256(bytes(row.photo)).hexdigest()==meta['photo_sha']
elif MODE=='old':
    from django.db.migrations.recorder import MigrationRecorder
    meta=json.loads(manifest.read_text())
    assert ('core','0052_product_feedback_idempotency') in MigrationRecorder(connection).applied_migrations()
    existing=client('feedback-author',meta['one'])
    assert existing.get('/api/health/').status_code==200
    assert existing.get('/api/me/').json()['organization_id']==meta['one']
    assert existing.get('/api/tickets/').status_code==200
    # Rollback means old code ignores additive tables, not that it exposes feedback.
    assert existing.get('/api/feedback/').status_code==404
else:
    raise ValueError(MODE)
print('PASS feedback PostgreSQL '+MODE)

"""Browser requests only; the host executes a fixed, verified release updater."""
import hashlib
import json
import os
import re
import stat
import time
from datetime import timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from django.views.decorators.cache import never_cache
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError, Throttled
from rest_framework.response import Response

from .access import MemberAccess, audit
from .models import AuditEvent
from .updates import VERSION

ACTION = 'system_update.request'
VERSION_RE = re.compile(r'(?:0|[1-9][0-9]{0,5})\.(?:0|[1-9][0-9]{0,5})\.(?:0|[1-9][0-9]{0,5})')
CHALLENGE_RE = re.compile(r'[0-9a-f]{64}')
STATES = frozenset(('idle','checking','available','current','installing','installed',
                    'deferred','migration_approval','blocked','failed','changed'))
REQUEST_WINDOW = timedelta(minutes=10)
ACTIVE = frozenset(('checking','installing'))


def read_host_report(filename):
    path = Path(os.getenv('LIFTCONTROL_UPDATES_DIR', '/updates')) / filename
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022 or info.st_size > 4096:
                return None
            raw = json.loads(source.read(4097))
        return raw if isinstance(raw, dict) else None
    except (OSError, ValueError, TypeError):
        return None


def read_status():
    raw = read_host_report('host-update-status.json')
    if not raw or not isinstance(raw.get('state'), str) or raw['state'] not in STATES:
        return None
    updated = raw.get('updated')
    if type(updated) is not int or updated > time.time()+60:
        return None
    target = raw.get('target', '')
    if not isinstance(target, str) or (target and not VERSION_RE.fullmatch(target)):
        return None
    request_id = raw.get('request_id', 0)
    if type(request_id) is not int or request_id < 0:
        return None
    challenge = raw.get('migration_challenge')
    token = ''
    if (raw.get('migration_confirm_api') == 1 and raw['state'] == 'migration_approval' and
            isinstance(challenge,dict) and type(challenge.get('expires')) is int and
            time.time() <= challenge['expires'] <= time.time()+360 and
            isinstance(challenge.get('token'),str) and CHALLENGE_RE.fullmatch(challenge['token'])):
        token = challenge['token']
    return {'migration_challenge':token, 'migration_confirm_api':raw.get('migration_confirm_api') == 1, 'state':raw['state'], 'target':target, 'updated':updated,
            'request_id':request_id, 'auto_enabled':raw.get('auto_enabled') is True,
            'reachable':time.time()-updated < (3600 if raw['state'] in ACTIVE else 120)}


def read_worker_status():
    report = read_host_report('host-worker-status.json')
    if not report:
        return None
    now = time.time()
    updated = report.get('updated')
    workers = report.get('workers')
    if type(updated) is not int or updated > now + 60 or not isinstance(workers, dict):
        return None
    names = ('push-worker', 'native-push-worker', 'inspection-reminder-worker')
    states = ('running', 'disabled', 'stopped', 'missing', 'starting', 'restarting',
              'unhealthy', 'paused', 'image_mismatch', 'error')
    result = {}
    for name in names:
        worker = workers.get(name)
        if not isinstance(worker, dict) or worker.get('state') not in states:
            return None
        row = {'state': worker['state'], 'oom': worker.get('oom') is True}
        if type(worker.get('exit_code')) is int:
            row['exit_code'] = worker['exit_code']
        result[name] = row
    return {'updated': updated, 'stale': now - updated > 180, 'workers': result}


def recent_request(after=0):
    return AuditEvent.objects.filter(action=ACTION, pk__gt=after,
        created_at__gte=timezone.now()-REQUEST_WINDOW,
        actor__is_active=True, actor__is_superuser=True).order_by('pk').first()


@never_cache
@api_view(['GET','POST'])
@authentication_classes([SessionAuthentication])
@permission_classes([MemberAccess])
def system_update(request):
    if not request.user.is_superuser:
        raise PermissionDenied('Только владелец сервера может управлять обновлением системы.')
    current = read_status()
    if request.method == 'GET':
        pending = recent_request(current['request_id'] if current else 0)
        observed = request.query_params.get('request_id','')
        request_state = None
        if re.fullmatch(r'[1-9][0-9]{0,17}', observed):
            row = AuditEvent.objects.filter(action=ACTION, pk=int(observed), actor=request.user).first()
            if row:
                if current and current['request_id'] >= row.pk:
                    request_state = 'received'
                elif current and current['reachable'] and current['state'] not in ACTIVE and row.created_at < timezone.now()-REQUEST_WINDOW:
                    request_state = 'expired'
                else:
                    request_state = 'pending'
        return Response({'request_state':request_state, 'installed':VERSION, 'host':current, 'worker_status':read_worker_status(),
                         'pending':pending.pk if pending else None})
    if not current or not current['reachable']:
        raise ValidationError('Служба обновления VPS недоступна.')
    if current['state'] in ACTIVE:
        raise ValidationError('Обновление уже выполняется.')
    if not isinstance(request.data, dict) or set(request.data)-{'action','target','challenge'}:
        raise ValidationError('Некорректный запрос.')
    action = request.data.get('action')
    target = request.data.get('target','')
    challenge = request.data.get('challenge','')
    if action not in ('check','install','confirm_migration') or not isinstance(target,str):
        raise ValidationError('Неизвестная операция.')
    if action == 'check' and target:
        raise ValidationError('Проверка не принимает номер версии.')
    if action == 'install' and (not VERSION_RE.fullmatch(target) or
            current['state'] != 'available' or target != current['target'] or
            tuple(map(int,target.split('.'))) <= tuple(map(int,VERSION.split('.')))):
        raise ValidationError('Сначала проверьте доступное обновление.')
    if action != 'confirm_migration' and challenge:
        raise ValidationError('Подтверждение не соответствует операции.')
    with transaction.atomic():
        # Serialize server-wide requests using the first existing superuser row.
        get_user_model().objects.select_for_update().filter(is_superuser=True).order_by('pk').first()
        if action == 'confirm_migration':
            fresh = read_status()
            if (not fresh or not fresh['reachable'] or fresh['state'] != 'migration_approval' or
                    not isinstance(challenge,str) or not challenge or challenge != fresh['migration_challenge'] or
                    not VERSION_RE.fullmatch(target) or target != fresh['target'] or
                    tuple(map(int,target.split('.'))) <= tuple(map(int,VERSION.split('.')))):
                raise ValidationError('Проверка обновления устарела. Проверьте релиз заново.')
            current = fresh
        if recent_request(current['request_id']):
            raise ValidationError('Запрос уже отправлен службе.')
        if AuditEvent.objects.filter(action=ACTION,created_at__gte=timezone.now()-timedelta(seconds=10)).exists():
            raise Throttled(wait=10)
        row = audit(request.user,ACTION,details={'action':action,'target':target,**({'challenge':hashlib.sha256(challenge.encode()).hexdigest()} if action=='confirm_migration' else {})})
    return Response({'request_id':row.pk},status=202)

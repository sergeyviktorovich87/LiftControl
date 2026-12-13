"""Expose verified archives and queue one fixed operation for the host."""
import os
import re
import stat
import time
from datetime import timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db import transaction
from django.http import FileResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from .access import MemberAccess, audit
from .models import AuditEvent
from .system_updates import read_host_report

ACTION = 'system_backup.request'
ARCHIVE_NAME = re.compile(r'liftcontrol-\d{8}-\d{6}\.tar\.gz')


def recent_request(after):
    return AuditEvent.objects.filter(action=ACTION, pk__gt=after,
                                     created_at__gte=timezone.now()-timedelta(minutes=10),
                                     actor__is_active=True, actor__is_superuser=True).order_by('pk').first()


def host_status():
    report = read_host_report('host-backup-request.json')
    if not report or report.get('state') not in ('idle', 'running', 'completed', 'failed'):
        return None
    if type(report.get('updated')) is not int or type(report.get('request_id')) is not int:
        return None
    age = time.time() - report['updated']
    max_age = 2 * 3600 if report['state'] == 'running' else 120
    if report['request_id'] < 0 or not -60 <= age < max_age:
        return None
    return report


def latest_archive():
    report = read_host_report('host-backup-archive.json')
    if not report or not isinstance(report.get('name'), str) or not ARCHIVE_NAME.fullmatch(report['name']):
        return None
    if type(report.get('updated')) is not int or not 0 < report['updated'] < time.time() + 60:
        return None
    if type(report.get('bytes')) is not int or report['bytes'] <= 0:
        return None
    return report


def owner_only(request):
    if not request.user.is_superuser:
        raise PermissionDenied('Полная резервная копия доступна только владельцу сервера.')


@never_cache
@api_view(['GET', 'POST'])
@authentication_classes([SessionAuthentication])
@permission_classes([MemberAccess])
def backups(request):
    owner_only(request)
    if request.method == 'GET':
        host = host_status()
        pending = recent_request(host['request_id']) if host else None
        return Response({'available': host is not None, 'state': 'queued' if pending else host['state'] if host else None,
                         'archive': latest_archive()})
    if request.data:
        raise ValidationError('Создание копии не принимает параметры.')
    with transaction.atomic():
        get_user_model().objects.select_for_update().filter(is_superuser=True).order_by('pk').first()
        host = host_status()
        if not host:
            raise ValidationError('Служба резервного копирования VPS недоступна.')
        if host['state'] == 'running' or recent_request(host['request_id']):
            raise ValidationError('Резервная копия уже запрошена.')
        row = audit(request.user, ACTION)
    return Response({'request_id': row.pk}, status=202)


@never_cache
@api_view(['GET'])
@authentication_classes([SessionAuthentication])
@permission_classes([MemberAccess])
def download(request, name):
    owner_only(request)
    archive = latest_archive()
    if not archive or name != archive['name']:
        raise NotFound('Архив недоступен. Обновите список.')
    folder = Path(os.getenv('LIFTCONTROL_BACKUPS_DIR', '/server-backups'))
    try:
        stream = os.fdopen(os.open(folder / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb')
    except OSError:
        raise NotFound('Архив недоступен. Обновите список.')
    try:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o027 or info.st_size != archive['bytes']:
            raise NotFound('Проверенный архив недоступен.')
        audit(request.user, 'system_backup.download', details={'archive': name})
        return FileResponse(stream, as_attachment=True, filename=name, content_type='application/gzip')
    except Exception:
        stream.close()
        raise

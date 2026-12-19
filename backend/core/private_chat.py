"""One-to-one chats. The private tables are deliberately not general chat/media."""
import hashlib
import json
from pathlib import PurePath
from uuid import UUID

from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Count, F, OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.serializers import IntegerField

from .access import MemberAccess, org
from .avatars import avatar_members, avatar_url
from .media import normalize, serve
from .media_vault import CHAT_FILE_EXTENSIONS, upload_name
from .models import NotificationInbox, PrivateChatAttachment, PrivateChatDialog, PrivateChatMessage
from .uploads import MAX_FILE_BYTES, MAX_FILE_MB, MAX_MULTIPART_FILES
from .views import ChatThrottle

OPERATIONS = PrivateChatDialog.Scope.OPERATIONS
COMMISSIONING = PrivateChatDialog.Scope.COMMISSIONING
TARGETS = {OPERATIONS: 'private_chat', COMMISSIONING: 'commissioning_private_chat'}
PREFIX = {OPERATIONS: 'chat-private/', COMMISSIONING: 'commissioning/chat-private/'}
PAGE_SIZE = 50


def eligible_people(company_id, scope):
    members = avatar_members(company_id, commissioning=scope == COMMISSIONING)
    if scope == OPERATIONS:
        return members.exclude(role='ADJUSTER')
    return members


def visible_dialogs(company_id, scope, user_id):
    """Both people must still be eligible in this exact company and section."""
    allowed = eligible_people(company_id, scope).values('user_id')
    return PrivateChatDialog.objects.filter(
        Q(person_low_id=user_id) | Q(person_high_id=user_id),
        organization_id=company_id, scope=scope,
        person_low_id__in=allowed, person_high_id__in=allowed,
    )


def _request_company(request, scope):
    company = org(request.user)
    if not eligible_people(company.pk, scope).filter(user_id=request.user.pk).exists():
        raise PermissionDenied('Нет доступа к личным чатам этого раздела.')
    return company


def _response(data, *, status=None):
    return Response(data, status=status, headers={'Cache-Control': 'private, no-store'})


def _member_map(company_id, scope):
    people = eligible_people(company_id, scope).values(
        'user_id', 'user__first_name', 'user__last_name', 'user__username', 'role', 'user__useravatar__revision',
    ).order_by('user__first_name', 'user__last_name', 'user_id')
    return {p['user_id']: {
        'id': p['user_id'],
        'name': (' '.join([p['user__first_name'], p['user__last_name']]).strip() or p['user__username']),
        'role': p['role'],
        'avatar_url': avatar_url(p['user_id'], company_id, p['user__useravatar__revision'], commissioning=scope == COMMISSIONING),
    } for p in people}


def _dialog_rows(company_id, scope, user_id):
    newest = PrivateChatMessage.objects.filter(dialog_id=OuterRef('pk')).order_by('-pk')
    return visible_dialogs(company_id, scope, user_id).annotate(
        last_id=Subquery(newest.values('pk')[:1]),
        last_author=Subquery(newest.values('author_id')[:1]),
        last_at=Subquery(newest.values('created_at')[:1]),
        last_has_attachments=Subquery(newest.annotate(file_count=Count('attachments')).values('file_count')[:1]),
        unread=Count('messages', filter=Q(messages__read_at__isnull=True) & ~Q(messages__author_id=user_id)),
    ).order_by(F('last_id').desc(nulls_last=True), '-pk')


def _dialog_data(row, user_id, people):
    peer_id = row.person_high_id if row.person_low_id == user_id else row.person_low_id
    last = None if row.last_id is None else {
        'id': row.last_id, 'author': row.last_author, 'created_at': row.last_at,
        'has_attachments': bool(row.last_has_attachments),
    }
    return {'id': row.pk, 'participant': people[peer_id], 'last_message': last, 'unread': row.unread}


def _num(value):
    return IntegerField(min_value=1, max_value=2**63 - 1).run_validation(value)


@api_view(['GET'])
@permission_classes([MemberAccess])
def participants(request, scope):
    company = _request_company(request, scope)
    people = list(_member_map(company.pk, scope).values())
    return _response({'participants': people, 'total': len(people)})


@api_view(['GET', 'POST'])
@permission_classes([MemberAccess])
@throttle_classes([ChatThrottle])
def dialogs(request, scope):
    actor = request.user.pk
    company = _request_company(request, scope)
    people = _member_map(company.pk, scope)
    rows = _dialog_rows(company.pk, scope, actor)
    if request.method == 'GET':
        data = [_dialog_data(row, actor, people) for row in rows if row.person_low_id in people and row.person_high_id in people]
        return _response({'dialogs': data, 'unread': sum(d['unread'] for d in data)})
    peer = _num(request.data.get('user_id'))
    if peer == actor or peer not in people:
        raise ValidationError('Выберите другого доступного сотрудника.')
    low, high = sorted([actor, peer])
    with transaction.atomic():
        row, created = PrivateChatDialog.objects.get_or_create(organization=company, scope=scope, person_low_id=low, person_high_id=high)
        current = get_object_or_404(rows, pk=row.pk)
        return _response({'dialog': _dialog_data(current, actor, people)}, status=201 if created else 200)


@api_view(['GET'])
@permission_classes([MemberAccess])
def dialog(request, scope, dialog_id):
    company = _request_company(request, scope)
    actor = request.user.pk
    people = _member_map(company.pk, scope)
    row = get_object_or_404(_dialog_rows(company.pk, scope, actor), pk=dialog_id,
                           person_low_id__in=people, person_high_id__in=people)
    return _response({'dialog': _dialog_data(row, actor, people),
                      'participants': [people[row.person_low_id], people[row.person_high_id]]})


def _message_data(row, actor, company_id, scope):
    files = [{
        'id': a.pk, 'name': a.original_name, 'mime': a.content_type, 'size': a.size,
        'url': f'/api/{PREFIX[scope]}{row.dialog_id}/attachments/{a.pk}/?organization={company_id}',
    } for a in row.attachments.all()]
    return {'id': row.pk, 'author': row.author_id,
            'author_name': row.author.get_full_name() or row.author.username,
            'created_at': row.created_at, 'body': row.body, 'attachments': files,
            'read_at': row.read_at if row.author_id == actor else None}


def _files(request):
    uploads = request.FILES.getlist('files') + request.FILES.getlist('files[]')
    if len(uploads) > MAX_MULTIPART_FILES or any(not 0 < f.size <= MAX_FILE_BYTES for f in uploads):
        raise ValidationError(f'До {MAX_MULTIPART_FILES} файлов размером до {MAX_FILE_MB} МБ каждый.')
    prepared = []
    for upload in uploads:
        name = upload_name(upload)
        raw_hash = hashlib.file_digest(upload, 'sha256').hexdigest()
        upload.seek(0)
        content, mime = (upload, 'application/octet-stream') if PurePath(name).suffix.lower() in CHAT_FILE_EXTENSIONS else normalize(upload)
        content.seek(0)
        prepared.append((content, name, mime, raw_hash))
    return prepared


@api_view(['GET', 'POST'])
@permission_classes([MemberAccess])
@throttle_classes([ChatThrottle])
def messages(request, scope, dialog_id):
    company = _request_company(request, scope)
    actor = request.user.pk
    available = visible_dialogs(company.pk, scope, actor)
    chat = get_object_or_404(available, pk=dialog_id)
    source = chat.messages.select_related('author').prefetch_related('attachments')
    if request.method == 'GET':
        before = request.query_params.get('before')
        after = request.query_params.get('after')
        if before is not None and after is not None:
            raise ValidationError('Укажите только одну границу сообщений.')
        if before is not None:
            source = source.filter(pk__lt=_num(before))
        if after is not None:
            boundary = IntegerField(min_value=0, max_value=2**63 - 1).run_validation(after)
            source = source.filter(pk__gt=boundary)
        rows = list(source.order_by('pk' if after is not None else '-pk')[:PAGE_SIZE+1])
        more = len(rows) > PAGE_SIZE
        rows = rows[:PAGE_SIZE]
        if after is None:
            rows.reverse()
        return _response({'messages': [_message_data(m, actor, company.pk, scope) for m in rows],
                          'next_before': rows[0].pk if rows and more and after is None else None,
                          'next_after': rows[-1].pk if rows and more and after is not None else None})
    content = request.data.get('body', '')
    try:
        client_id = UUID(str(request.data['client_id']))
        if client_id.version != 4:
            raise ValueError()
    except (ValueError, KeyError, TypeError):
        raise ValidationError('Неверный идентификатор отправки сообщения.')
    expected_sender = request.data.get('expected_sender')
    if expected_sender is not None and str(expected_sender) != str(actor):
        raise PermissionDenied('Учётная запись изменилась. Откройте чат заново.')
    if not isinstance(content, str) or len(content) > 4000:
        raise ValidationError('До 4000 символов в сообщении.')
    content = content.strip()
    uploads = _files(request)
    if not content and not uploads:
        raise ValidationError('Добавьте текст или файл.')
    fingerprints = [(name, digest) for _, name, _, digest in uploads]
    digest = hashlib.sha256(json.dumps([content, fingerprints], ensure_ascii=False).encode()).hexdigest()
    saved = []
    try:
        with transaction.atomic():
            # Serialize messages and read-through in this pair only.
            get_object_or_404(available.select_for_update(), pk=chat.pk)
            row, created = PrivateChatMessage.objects.get_or_create(
                dialog=chat, author=request.user, client_id=client_id,
                defaults={'body': content, 'payload_hash': digest},
            )
            if row.payload_hash != digest:
                raise ValidationError('Этот идентификатор уже использован для другого сообщения.')
            if created:
                for data, name, mime, _ in uploads:
                    file = PrivateChatAttachment(message=row, original_name=name, content_type=mime, size=data.size)
                    file.file.save('attachment', data, save=False)
                    saved.append(file.file.name)
                    file.save()
                peer = chat.person_high_id if chat.person_low_id == actor else chat.person_low_id
                from .notification_inbox import _enqueue
                target = TARGETS[scope]
                # Private chats ship to the PWA only. _enqueue schedules the
                # browser transport by target; don't feed the native APK worker.
                _enqueue(company, [peer], 'private_chat_message', row.pk, 'message',
                         'Новое личное сообщение', target, chat.pk)
    except BaseException:
        # A failed send must not leave uploaded files nor delete a committed file.
        for path in saved:
            try:
                if not PrivateChatAttachment.objects.filter(file=path).exists():
                    default_storage.delete(path)
            except Exception:
                pass
        raise
    return _response({'message': _message_data(row, actor, company.pk, scope)}, status=201 if created else 200)


@api_view(['POST'])
@permission_classes([MemberAccess])
def search(request, scope, dialog_id):
    company = _request_company(request, scope)
    actor = request.user.pk
    chat = get_object_or_404(visible_dialogs(company.pk, scope, actor), pk=dialog_id)
    query = request.data.get('query', '')
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 160:
        raise ValidationError('Введите от 1 до 160 символов для поиска.')
    before = request.data.get('before')
    source = chat.messages.filter(body__icontains=query.strip()).select_related('author').prefetch_related('attachments')
    if before is not None:
        source = source.filter(pk__lt=_num(before))
    result = list(source.order_by('-pk')[:PAGE_SIZE+1])
    rows = list(reversed(result[:PAGE_SIZE]))
    return _response({'messages': [_message_data(m, actor, company.pk, scope) for m in rows],
                      'next_before': rows[0].pk if len(result) > PAGE_SIZE else None})


@api_view(['POST'])
@permission_classes([MemberAccess])
def read(request, scope, dialog_id):
    company = _request_company(request, scope)
    actor = request.user.pk
    ids = request.data.get('ids')
    if ids is not None:
        if 'through' in request.data or not isinstance(ids, list) or not 1 <= len(ids) <= 100:
            raise ValidationError('Передайте от 1 до 100 номеров сообщений.')
        ids = {_num(value) for value in ids}
        bound = Q(pk__in=ids)
        inbox_bound = Q(event_id__in=ids)
    else:
        through = _num(request.data.get('through'))
        bound = Q(pk__lte=through)
        inbox_bound = Q(event_id__lte=through)
    with transaction.atomic():
        chat = get_object_or_404(visible_dialogs(company.pk, scope, actor).select_for_update(), pk=dialog_id)
        if ids is None:
            get_object_or_404(chat.messages, pk=through)
        now = timezone.now()
        marked = chat.messages.filter(bound, read_at__isnull=True).exclude(author_id=actor)
        updated = marked.update(read_at=now)
        NotificationInbox.objects.filter(inbox_bound, organization=company, user_id=actor, target_type=TARGETS[scope],
                                        target_id=dialog_id, read_at__isnull=True).update(read_at=now)
    return _response({**({'through': through} if ids is None else {}), 'marked': updated})


@api_view(['GET'])
@permission_classes([MemberAccess])
def attachment(request, scope, dialog_id, attachment_id):
    company = _request_company(request, scope)
    allowed = visible_dialogs(company.pk, scope, request.user.pk).filter(pk=dialog_id).values('pk')
    row = get_object_or_404(PrivateChatAttachment, pk=attachment_id, message__dialog_id__in=allowed)
    return serve(row, request)

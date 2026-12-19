"""Organization-local feedback. An entry cannot trigger deployment or set release proof."""
from collections.abc import Mapping
from hashlib import sha256
import json
from uuid import UUID

from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from .access import MemberAccess, admin_user, audit, org
from .media import normalize
from .models import ProductFeedback

from .uploads import MAX_FEEDBACK_PHOTO_BYTES
SCREENS = ('home', 'tickets', 'maintenance', 'warehouse', 'commissioning', 'settings', 'chat', 'other')


class NewFeedback(serializers.Serializer):
    kind = serializers.ChoiceField(choices=ProductFeedback.Kind.values)
    description = serializers.CharField(max_length=2000, trim_whitespace=True)
    screen = serializers.ChoiceField(choices=SCREENS, required=False, allow_blank=True, default='')
    client_version = serializers.RegexField(r'\A[0-9]+\.[0-9]+\.[0-9]+(?:-[a-zA-Z0-9.]+)?\Z',
                                           max_length=32, required=False, allow_blank=True, default='')
    photo = serializers.FileField(required=False)


class FeedbackThrottle(UserRateThrottle):
    scope = 'product_feedback'

    def get_rate(self):
        return '8/hour'

    def allow_request(self, request, view):
        return request.method != 'POST' or super().allow_request(request, view)


class FeedbackPagination(PageNumberPagination):
    page_size = 30


def _private(response):
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


def _rows(user, *, all_members=False):
    if all_members and not admin_user(user):
        raise PermissionDenied('Очередь доступна администратору.')
    rows = ProductFeedback.objects.filter(organization=org(user))
    if not all_members:
        rows = rows.filter(author=user)
    return rows.defer('photo')


def _can_read(user):
    return _rows(user, all_members=admin_user(user))


def _data(row):
    return {
        'id': row.pk, 'author_id': row.author_id, 'kind': row.kind, 'description': row.description,
        'screen': row.screen, 'client_version': row.client_version, 'state': row.state,
        'created_at': row.created_at, 'updated_at': row.updated_at,
        'photo_url': (
            reverse('product-feedback-photo', args=[row.pk]) + f'?organization={row.organization_id}'
            if row.photo_size else None
        ),
    }


def _key(request):
    value = request.headers.get('Idempotency-Key')
    if value is None:
        return None
    try:
        if len(value) != 36:
            raise ValueError()
        return UUID(value)
    except ValueError:
        raise ValidationError({'idempotency_key': 'Укажите UUID в заголовке Idempotency-Key.'})


def _fingerprint(data, upload):
    photo_digest = None
    if upload is not None:
        digest = sha256()
        for chunk in upload.chunks():
            digest.update(chunk)
        upload.seek(0)
        photo_digest = digest.hexdigest()
    payload = json.dumps([data, photo_digest], sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return sha256(payload.encode('utf-8')).hexdigest()


def _replay(row, fingerprint):
    if row.request_fingerprint != fingerprint:
        return _private(Response({'detail': 'Этот ключ уже использован для другого обращения.'}, status=409))
    return _private(Response(_data(row), status=200))


@api_view(['GET', 'POST'])
@permission_classes([MemberAccess])
@throttle_classes([FeedbackThrottle])
def collection(request):
    if request.method == 'GET':
        scope = request.query_params.get('scope', 'mine')
        if scope not in ('mine', 'queue'):
            raise ValidationError({'scope': 'Недопустимый фильтр.'})
        rows = _rows(request.user, all_members=(scope == 'queue')).order_by('-created_at', '-id')
        pagination = FeedbackPagination()
        page = pagination.paginate_queryset(rows, request)
        return _private(pagination.get_paginated_response([_data(row) for row in page]))
    key = _key(request)
    fields = request.data
    if not isinstance(fields, Mapping) or set(fields) - {'kind', 'description', 'screen', 'client_version', 'photo'}:
        raise ValidationError('Передавайте только поля формы обращения.')
    upload = request.FILES.get('photo')
    if upload is not None and not 0 < upload.size <= MAX_FEEDBACK_PHOTO_BYTES:
        raise ValidationError({'photo': 'Фото должно быть до 3 МБ.'})
    form = NewFeedback(data=fields)
    form.is_valid(raise_exception=True)
    data = dict(form.validated_data)
    upload = data.pop('photo', None)
    identity = {'organization': org(request.user), 'author': request.user}
    fingerprint = ''
    if key is not None:
        fingerprint = _fingerprint(data, upload)
        identity['idempotency_key'] = key
        existing = ProductFeedback.objects.defer('photo').filter(**identity).first()
        if existing is not None:
            return _replay(existing, fingerprint)

    if upload is not None:
        content, _ = normalize(upload, video=False, strip_metadata=True)
        if content.size > MAX_FEEDBACK_PHOTO_BYTES:
            raise ValidationError({'photo': 'Сожмите фото до 3 МБ.'})
        data.update(photo=content.read(), photo_size=content.size)
    if key is None:
        row = ProductFeedback.objects.create(**identity, **data)
    else:
        # The database uniqueness constraint is the arbiter across concurrent
        # requests; get_or_create inserts atomically and reads the winner.
        row, created = ProductFeedback.objects.defer('photo').get_or_create(
            **identity, defaults={**data, 'request_fingerprint': fingerprint})
        if not created:
            return _replay(row, fingerprint)
    return _private(Response(_data(row), status=201))


@api_view(['GET', 'PATCH'])
@permission_classes([MemberAccess])
def detail(request, feedback_id):
    if request.method == 'GET':
        return _private(Response(_data(get_object_or_404(_can_read(request.user), pk=feedback_id))))
    with transaction.atomic():
        row = get_object_or_404(_rows(request.user, all_members=True).select_for_update(), pk=feedback_id)
        if not isinstance(request.data, Mapping) or set(request.data) != {'state'}:
            raise ValidationError('Можно изменить только этап проверки.')
        state = request.data.get('state')
        transitions = {
            'NEW': ('WORKING',),
            'WORKING': ('REVIEW',),
            'REVIEW': ('WORKING',),
        }
        if state not in transitions[row.state]:
            raise ValidationError({'state': 'Этот переход недоступен.'})
        previous = row.state
        row.state = state
        row.save(update_fields=['state', 'updated_at'])
        audit(request.user, 'product_feedback.state', row.pk, {'from': previous, 'to': state})
    return _private(Response(_data(row)))


@api_view(['GET'])
@permission_classes([MemberAccess])
def photo(request, feedback_id):
    row = get_object_or_404(_can_read(request.user).filter(photo_size__gt=0), pk=feedback_id)
    response = HttpResponse(bytes(row.photo), content_type='image/jpeg')
    response['Content-Security-Policy'] = "default-src 'none'; sandbox"
    return _private(response)

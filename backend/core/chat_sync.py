"""Incremental, tenant-scoped conversation reads for the web panel."""
import hashlib
import json
import re
from collections import defaultdict

from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.serializers import IntegerField

from .models import ChatAttachment, CommissioningPhoto

PAGE_SIZE = 200
VERSION = re.compile(r'[0-9a-f]{24}\Z')


def sync_messages(rows, payload, render, *, company_id, user_id, commissioning=False):
    if not isinstance(payload, dict):
        raise ValidationError('Передайте параметры синхронизации.')
    known = payload.get('known', {})
    if not isinstance(known, dict) or len(known) > PAGE_SIZE or any(
        len(key) > 19 or not key.isascii() or not key.isdigit() or not 1 <= int(key) <= 2**63 - 1
        or not isinstance(version, str) or (version and not VERSION.fullmatch(version))
        for key, version in known.items()
    ):
        raise ValidationError('Некорректный список сообщений для синхронизации.')
    known = {int(key): version for key, version in known.items()}
    cursor = IntegerField(min_value=0, max_value=2**63 - 1)
    after = cursor.run_validation(payload['after']) if 'after' in payload else None
    before = cursor.run_validation(payload['before']) if 'before' in payload else None
    if after is not None and before is not None:
        raise ValidationError('Выберите один курсор синхронизации.')
    head = payload.get('head', False) is True
    page = []
    more = False
    if head or after is not None or before is not None:
        if after is not None:
            query = rows.filter(pk__gt=after).order_by('pk')
        else:
            query = (rows.filter(pk__lt=before) if before is not None else rows).order_by('-pk')
        found = list(query.values_list('pk', flat=True)[:PAGE_SIZE+1])
        more = len(found) > PAGE_SIZE
        page = found[:PAGE_SIZE]
    ids = set(page) | known.keys()
    versions = message_versions(rows, ids, commissioning, company_id, user_id)
    changed = [pk for pk, version in versions.items() if known.get(pk) != version or pk in page]
    result = render(rows.filter(pk__in=changed).order_by('pk')) if changed else []
    # A row may be removed between the projection and serialization.
    for message in result:
        message['sync_version'] = versions[message['id']]
    missing = (known.keys() - versions.keys()) | ((known.keys() & set(changed)) - {row['id'] for row in result})
    pinned = None
    if head or after is not None:
        fields = ['pk', 'text' if commissioning else 'body']
        if not commissioning:
            fields.append('warehouse_snapshot')
        pin = rows.filter(pinned=True).order_by('-pk').values(*fields).first()
        if pin:
            body = pin.get('text') if commissioning else pin.get('body')
            pinned = {'id': pin['pk'], 'body': body or (pin.get('warehouse_snapshot') or {}).get('title', '')}
    return Response({
        'messages': result, 'deleted': sorted(missing), 'more': more, 'pinned': pinned,
        'cursor': max(page, default=after or 0),
        'oldest': min(page, default=before or 0),
    }, headers={'Cache-Control': 'private, no-store'})


def message_versions(rows, ids, commissioning, company_id, user_id):
    if not ids:
        return {}
    text = 'text' if commissioning else 'body'
    fields = ['pk', text, 'author_id', 'author__first_name', 'author__last_name', 'author__username',
              'pinned', 'reply_to_id', 'reply_to__'+text, 'reply_to__author__first_name',
              'reply_to__author__last_name', 'reply_to__author__username']
    if not commissioning:
        fields += ['warehouse_snapshot', 'reply_to__warehouse_snapshot',
                   'linked_ticket_id', 'linked_ticket__updated_at',
                   'linked_part_id', 'linked_part__status', 'linked_part__part', 'linked_part__quantity']
    projection = list(rows.filter(pk__in=ids).values_list(*fields))
    files = CommissioningPhoto if commissioning else ChatAttachment
    attachments = defaultdict(list)
    for message_id, attachment_id, asset_id, name in files.objects.filter(
        message_id__in=[row[0] for row in projection],
    ).order_by('pk').values_list('message_id', 'pk', 'asset_id', 'original_name'):
        attachments[message_id].append((attachment_id, asset_id, name))
    from .message_receipts import summaries
    receipts = summaries(company_id, 'commissioning_team_chat' if commissioning else 'team_chat',
                         [row[0] for row in projection if row[2] == user_id])
    return {pk: hashlib.sha256(json.dumps(
        [values, attachments[pk], receipts.get(pk)], default=str, sort_keys=True,
    ).encode()).hexdigest()[:24] for pk, *values in projection}

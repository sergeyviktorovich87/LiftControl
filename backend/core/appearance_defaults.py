"""Organization appearance defaults; personal choices stay on each device."""
import re

from django.db import transaction
from django.http import Http404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .access import MemberAccess, org
from .models import AppearanceDefault, AuditEvent, Organization


ENUMS = {
    'season': {'off', 'winter', 'spring', 'summer', 'autumn'},
    'mode': {'light', 'dark', 'auto'},
    'font': {'system', 'inter', 'roboto', 'pt'},
    'density': {'compact', 'normal', 'spacious'},
    'wallpaper': {'none', 'river', 'city', 'deer'},
}
FIELDS = frozenset(ENUMS) | {'color', 'scale', 'contrast', 'wallpaperTransparency'}


def preference_values(values):
    if not isinstance(values, dict) or not values or set(values) - FIELDS:
        raise ValidationError('Выберите только поддерживаемые настройки оформления.')
    output = {}
    for key, value in values.items():
        # null removes one organization default, without deleting local device preferences.
        valid = value is None
        if key in ENUMS:
            valid |= isinstance(value, str) and value in ENUMS[key]
        elif key == 'color':
            valid |= isinstance(value, str) and bool(re.fullmatch(r'#[0-9a-fA-F]{6}', value))
            if isinstance(value, str):
                value = value.lower()
        elif key == 'scale':
            valid |= type(value) is int and 90 <= value <= 140
        elif key == 'wallpaperTransparency':
            valid |= type(value) is int and 75 <= value <= 100
        elif key == 'contrast':
            valid |= type(value) is bool
        if not valid:
            raise ValidationError({key: 'Некорректное значение настройки оформления.'})
        output[key] = value
    return output


def organization_preferences(organization_id):
    row = AppearanceDefault.objects.filter(organization_id=organization_id).values('values', 'reset', 'generation').first()
    return row or {'values': {}, 'reset': {}, 'generation': 0}


def private_response(data):
    return Response(data, headers={'Cache-Control': 'private, no-store', 'Vary': 'Cookie, X-Organization-ID'})


@api_view(['GET', 'PATCH'])
@permission_classes([MemberAccess])
def defaults(request):
    if request.method == 'GET':
        company = org(request.user)
        if request.query_params.get('scope') == 'all':
            if not request.user.is_superuser:
                raise PermissionDenied('Нет доступа к общим настройкам.')
            organization_ids = Organization.objects.order_by('pk').values_list('pk', flat=True)
            existing = dict(AppearanceDefault.objects.values_list('organization_id', 'generation'))
            return private_response({'revisions': {str(pk): existing.get(pk, 0) for pk in organization_ids}})
        return private_response({'organization_id': company.pk, **organization_preferences(company.pk)})
    if not request.user.is_superuser:
        raise PermissionDenied('Общие настройки может менять только суперадминистратор.')
    data = request.data
    if not isinstance(data, dict) or set(data) - {'scope', 'organization_id', 'values', 'replace_personal', 'confirm_replace', 'expected_revisions'}:
        raise ValidationError('Некорректные поля запроса.')
    scope = data.get('scope')
    target = data.get('organization_id')
    if scope not in ('organization', 'all') or (scope == 'organization' and (type(target) is not int or target < 1)) or (scope == 'all' and 'organization_id' in data):
        raise ValidationError('Укажите одну организацию или все организации.')
    replace = data.get('replace_personal', False)
    confirm = data.get('confirm_replace', False)
    if type(replace) is not bool or type(confirm) is not bool or replace != confirm:
        raise ValidationError('Для замены личного выбора требуется отдельное подтверждение.')
    values = preference_values(data.get('values'))
    expected = data.get('expected_revisions')
    if not isinstance(expected, dict) or any(type(v) is not int or v < 0 for v in expected.values()):
        raise ValidationError('Откройте настройки заново перед сохранением.')
    with transaction.atomic():
        companies = Organization.objects.select_for_update().order_by('pk')
        if scope == 'organization':
            companies = companies.filter(pk=target)
        companies = list(companies)
        if scope == 'organization' and not companies:
            raise Http404
        snapshots = {company.pk: organization_preferences(company.pk) for company in companies}
        if expected != {str(pk): meta['generation'] for pk, meta in snapshots.items()}:
            return Response({'detail': 'Настройки изменились. Обновите предпросмотр.'}, status=409,
                            headers={'Cache-Control': 'private, no-store'})
        affected = 0
        for company in companies:
            prior = snapshots[company.pk]
            next_values = dict(prior['values'])
            next_reset = dict(prior['reset'])
            for key, value in values.items():
                if value is None:
                    next_values.pop(key, None)
                else:
                    next_values[key] = value
                if replace:
                    next_reset[key] = next_reset.get(key, 0) + 1
            if (next_values, next_reset) == (prior['values'], prior['reset']):
                continue
            after = {'values': next_values, 'reset': next_reset, 'generation': prior['generation'] + 1}
            AppearanceDefault.objects.update_or_create(organization=company, defaults=after)
            AuditEvent.objects.create(
                organization=company, actor=request.user, action='appearance.defaults.updated',
                object_id=str(company.pk),
                details={'scope': scope, 'replace_personal': replace, 'before': prior,
                         'after': after, 'fields': sorted(values)},
            )
            affected += 1
    return private_response({'organizations_updated': affected})

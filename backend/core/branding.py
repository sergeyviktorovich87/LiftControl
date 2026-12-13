"""Organization branding is resolved only after authenticated access checks."""
import json
from types import SimpleNamespace

from django.conf import settings
from django.http import JsonResponse
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_safe
from rest_framework.exceptions import PermissionDenied

from .access import select_organization, org
from .pwa_icons import organization_icon_url


@require_safe
def manifest(request):
    data = json.loads((settings.BASE_DIR / 'static/web/manifest.webmanifest').read_text())
    if 'Android' in request.headers.get('User-Agent', ''):
        # Chromium on Android requires fullscreen to override the initial orientation.
        data['display'] = 'fullscreen'
        data['orientation'] = 'portrait-primary'
    if request.user.is_authenticated:
        if not request.user.is_active:
            return JsonResponse({'detail': 'Нет доступа.'}, status=403)
        scoped = SimpleNamespace(user=request.user, headers=request.headers, method=request.method,
                                 query_params=request.GET, session=request.session)
        try:
            select_organization(scoped)
            company = org(request.user)
        except PermissionDenied:
            return JsonResponse({'detail': 'Нет доступа.'}, status=403)
        data['name'] = company.name
        data['short_name'] = company.name
        data['start_url'] = f'/?organization={company.pk}'
        for icon in data['icons']:
            size = int(icon['sizes'].split('x', 1)[0])
            icon['src'] = organization_icon_url(company.name, size) or icon['src']
    # Keep the installed app ID and scope stable: no duplicate installs or lost push.
    response = JsonResponse(data, content_type='application/manifest+json', json_dumps_params={'ensure_ascii': False})
    response['Cache-Control'] = 'private, no-store'
    patch_vary_headers(response, ('Cookie', 'X-Organization-ID', 'User-Agent'))
    return response

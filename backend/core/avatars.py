"""Private, account-level avatars shared within the selected organization."""
from io import BytesIO
from uuid import uuid4

from PIL import Image, ImageOps, UnidentifiedImageError
from django.contrib.auth import get_user_model
from django.db import transaction
from django.http import Http404, HttpResponse
from django.urls import reverse
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from .access import MemberAccess, audit, memberships, org
from .models import Membership, UserAvatar

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 20_000_000


def avatar_url(user_id, organization_id, revision, *, own=False):
    if not revision:
        return None
    path = reverse('own-avatar') if own else reverse('staff-avatar', args=[user_id])
    return f'{path}?organization={organization_id}&v={revision.hex}'


def own_avatar_url(user, organization):
    revision = UserAvatar.objects.filter(user=user).values_list('revision', flat=True).first()
    return avatar_url(user.pk, organization.pk, revision, own=True)


def technician_avatar_url(organization, technician_id):
    profile = Membership.objects.filter(
        organization=organization, active=True, user__is_active=True,
        technician_id=technician_id, technician__organization=organization, technician__active=True,
    ).values_list('user_id', 'user__useravatar__revision').first()
    return avatar_url(profile[0], organization.pk, profile[1]) if profile else None


def thumbnail(upload):
    if not upload or upload.size > MAX_BYTES:
        raise ValidationError('Выберите фото размером до 5 МБ.')
    try:
        with Image.open(upload, formats=('JPEG', 'PNG', 'WEBP')) as image:
            if image.width * image.height > MAX_PIXELS or getattr(image, 'is_animated', False):
                raise ValidationError('Выберите обычное фото разрешением до 20 мегапикселей.')
            oriented = ImageOps.exif_transpose(image)
            cropped = ImageOps.fit(oriented, (256, 256)).convert('RGBA')
            background = Image.new('RGB', cropped.size, 'white')
            background.paste(cropped, mask=cropped.getchannel('A'))
            output = BytesIO()
            background.save(output, 'JPEG', quality=86, optimize=True)
            return output.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ValidationError('Загрузите изображение JPEG, PNG или WebP.')


def image_response(user_id):
    data = UserAvatar.objects.filter(user_id=user_id).values_list('image', flat=True).first()
    if data is None:
        raise Http404
    return HttpResponse(bytes(data), content_type='image/jpeg', headers={
        'Cache-Control': 'private, no-store',
        'X-Content-Type-Options': 'nosniff',
    })


@api_view(['GET', 'POST', 'DELETE'])
@permission_classes([MemberAccess])
@parser_classes([MultiPartParser])
def own_avatar(request):
    if request.method == 'GET':
        return image_response(request.user.pk)
    company = org(request.user)
    image = thumbnail(request.FILES.get('photo')) if request.method == 'POST' else None
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=request.user.pk)
        if image is None:
            if UserAvatar.objects.filter(user=request.user).delete()[0]:
                audit(request.user, 'avatar.removed', request.user.pk)
            url = None
        else:
            revision = uuid4()
            UserAvatar.objects.update_or_create(user=request.user, defaults={'image': image, 'revision': revision})
            audit(request.user, 'avatar.saved', request.user.pk)
            url = avatar_url(request.user.pk, company.pk, revision, own=True)
    return Response({'avatar_url': url}, headers={'Cache-Control': 'private, no-store'})


@api_view(['GET'])
@permission_classes([MemberAccess])
def staff_avatar(request, user_id):
    company = org(request.user)
    if not memberships(user_id).filter(organization=company, user__is_active=True).exists():
        raise Http404
    return image_response(user_id)

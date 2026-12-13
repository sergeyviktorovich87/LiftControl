"""Render public letter tiles without looking up any organization data."""
import re
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from string import ascii_uppercase, digits
from unicodedata import normalize

from django.http import Http404, HttpResponse
from django.urls import reverse
from django.views.decorators.http import require_safe
from PIL import Image, ImageDraw, ImageFont

GLYPHS = frozenset(ascii_uppercase + digits + 'Ё' + ''.join(chr(code) for code in range(ord('А'), ord('Я') + 1)))
LEGAL_PREFIX = re.compile(r'^(?:ООО|АО|ПАО|ИП)\s+(?=[«"„“]|\w)', re.IGNORECASE)
FONT = Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')


def organization_icon_url(name, size):
    name = LEGAL_PREFIX.sub('', normalize('NFC', name).lstrip())
    glyph = next((character.upper() for character in name if character.isalnum()), '')
    if glyph not in GLYPHS:
        return None
    return reverse('pwa-monogram-v1', kwargs={'glyph_code': f'{ord(glyph):04x}', 'size': size})


@lru_cache(maxsize=2 * len(GLYPHS))
def _render(glyph, size):
    icon = Image.new('RGB', (512, 512), '#18222e')
    draw = ImageDraw.Draw(icon)
    font = ImageFont.truetype(str(FONT), 250)
    weight = 7
    left, top, right, bottom = draw.textbbox((0, 0), glyph, font=font, stroke_width=weight)
    draw.text(
        (256 - (left + right) / 2, 222 - (top + bottom) / 2),
        glyph, font=font, fill='#eff5fa', stroke_width=weight, stroke_fill='#eff5fa',
    )
    draw.rounded_rectangle((181, 345, 331, 365), radius=5, fill='#4596f4')
    if size != icon.width:
        icon = icon.resize((size, size), Image.Resampling.LANCZOS)
    output = BytesIO()
    icon.save(output, format='PNG')
    return output.getvalue()


@require_safe
def monogram(request, glyph_code, size):
    glyph = chr(int(glyph_code, 16))
    if glyph not in GLYPHS:
        raise Http404
    response = HttpResponse(_render(glyph, int(size)), content_type='image/png')
    response['Cache-Control'] = 'public, max-age=31536000, immutable'
    return response

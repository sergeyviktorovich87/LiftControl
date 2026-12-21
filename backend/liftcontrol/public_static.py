"""HTTP caching for explicitly public files emitted by the offline PWA build."""
import re


# Vite's output hashes the contents. deploy/offline/package.py replaces this
# generated assets directory on each build; never use the rule for uploads.
_BUILT_WALLPAPERS = re.compile(r'/static/web/assets/(?:city|deer|river)-[A-Za-z0-9_-]{8}\.webp')


def cache_bundled_wallpaper(headers, _path, url):
    if _BUILT_WALLPAPERS.fullmatch(url):
        headers['Cache-Control'] = 'public, max-age=31536000, immutable'

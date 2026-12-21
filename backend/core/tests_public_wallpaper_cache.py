from pathlib import Path
from tempfile import TemporaryDirectory
from django.contrib.auth import get_user_model
from django.test import Client, SimpleTestCase, TestCase
from liftcontrol.public_static import cache_bundled_wallpaper


class BundledWallpaperCacheTests(SimpleTestCase):
    def test_only_content_fingerprinted_builtin_wallpapers_can_be_reused_long_term(self):
        positive = (
            'web/assets/city-Ab12_-x9.webp',
            'web/assets/deer-_Zm3x48R.webp',
            'web/assets/river-01abX_-0.webp',
        )
        negative = (
            'web/assets/city.webp',
            'web/assets/city-recent.webp',
            'web/assets/custom-Ab12_-x9.webp',
            'web/assets/city-Ab12_-x9.png',
            'web/other/city-Ab12_-x9.webp',
        )
        with TemporaryDirectory() as folder:
            for name in positive + negative:
                target = Path(folder) / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b'local public fixture bytes')
            with self.settings(DEBUG=False, STATIC_ROOT=folder, WHITENOISE_USE_FINDERS=False,
                               WHITENOISE_AUTOREFRESH=False, WHITENOISE_MAX_AGE=60):
                client = Client()
                for name in positive:
                    with self.subTest(name=name):
                        response = client.get('/static/' + name)
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual(response['Cache-Control'], 'public, max-age=31536000, immutable')
                        self.assertEqual(b''.join(response.streaming_content), b'local public fixture bytes')
                        response = client.get('/static/' + name, HTTP_IF_NONE_MATCH=response['ETag'])
                        self.assertEqual(response.status_code, 304)
                        self.assertEqual(response['Cache-Control'], 'public, max-age=31536000, immutable')
                for name in negative:
                    with self.subTest(name=name):
                        response = client.get('/static/' + name)
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual(response['Cache-Control'], 'max-age=60, public')
                        self.assertEqual(b''.join(response.streaming_content), b'local public fixture bytes')
                worker = client.get('/sw.js')
                self.assertEqual(worker['Cache-Control'], 'no-cache')
                self.assertTrue(b''.join(worker.streaming_content))

    def test_private_paths_never_receive_an_override(self):
        for url in (
            '/api/staff/42/avatar/?organization=1&v=revision',
            '/api/media/city-Ab12_-x9.webp/preview/',
            '/uploads/city-Ab12_-x9.webp',
            '/static/private/city-Ab12_-x9.webp',
            '/',
        ):
            with self.subTest(url=url):
                headers = {'Cache-Control': 'private, no-store'}
                cache_bundled_wallpaper(headers, '/fixture', url)
                self.assertEqual(headers['Cache-Control'], 'private, no-store')


class PwaPrivateCachePolicyTests(TestCase):
    def test_authenticated_shell_and_manifest_do_not_enter_the_public_asset_cache(self):
        from core.models import Membership, Organization

        company = Organization.objects.create(name='Cache only the bundled artwork')
        user = get_user_model().objects.create_user('static-cache-policy-owner')
        Membership.objects.create(user=user, organization=company, role='ADMIN')
        self.client.force_login(user)

        shell = self.client.get(f'/?organization={company.pk}')
        self.assertEqual(shell.status_code, 200)
        self.assertIn('no-store', shell['Cache-Control'])
        self.assertNotIn('immutable', shell['Cache-Control'])

        manifest = self.client.get(f'/manifest.webmanifest?organization={company.pk}')
        self.assertEqual(manifest.status_code, 200)
        self.assertEqual(manifest['Cache-Control'], 'private, no-store')
        self.assertIn('Cookie', manifest['Vary'])
        self.assertIn('X-Organization-ID', manifest['Vary'])

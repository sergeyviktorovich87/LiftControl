from io import BytesIO

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from PIL import Image
from .models import Organization, Membership, Technician


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class OrganizationBrandingTests(TestCase):
    def setUp(self):
        self.one=Organization.objects.get(pk=1)
        self.one.name='Эверест';self.one.save(update_fields=['name'])
        self.two=Organization.objects.create(name='Вторая организация')
        self.foreign=Organization.objects.create(name='Закрытая организация')
        self.user=get_user_model().objects.create_user(username='brand-user',password='test-password')
        Membership.objects.create(user=self.user,organization=self.one,role='DISPATCHER')
        Membership.objects.create(user=self.user,organization=self.two,role='DISPATCHER')

    def test_anonymous_manifest_never_discloses_organization(self):
        response=self.client.get('/manifest.webmanifest',{'organization':self.foreign.pk})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['name'],'Рабочая панель')
        self.assertNotIn(self.foreign.name,response.content.decode())
        self.assertIn('no-store',response['Cache-Control'])

    def test_selected_organization_names_and_stable_install_identity(self):
        self.client.force_login(self.user)
        for company in (self.one,self.two,self.one):
            response=self.client.get('/manifest.webmanifest',{'organization':company.pk})
            self.assertEqual(response.status_code,200)
            data=response.json()
            self.assertEqual(data['name'],company.name);self.assertEqual(data['short_name'],company.name)
            self.assertEqual(data['start_url'],f'/?organization={company.pk}')
            self.assertEqual(data['id'],'/');self.assertEqual(data['scope'],'/')
            self.assertEqual(data['share_target']['action'],'/share-to-chat/')
            self.assertIn('no-store',response['Cache-Control']);self.assertIn('Cookie',response['Vary'])

    def test_android_manifest_starts_portrait_and_allows_runtime_orientation_override(self):
        self.client.force_login(self.user)
        url = '/manifest.webmanifest'
        params = {'organization': self.one.pk}
        android = self.client.get(url, params, HTTP_USER_AGENT='Mozilla/5.0 (Linux; Android 17) Chrome/150.0.0.0')
        desktop = self.client.get(url, params, HTTP_USER_AGENT='Mozilla/5.0 (Windows NT 10.0) Chrome/150.0.0.0')
        self.assertIn('User-Agent', android['Vary'])
        self.assertEqual(android.json(), {**desktop.json(), 'display': 'fullscreen', 'orientation': 'portrait-primary'})
        self.assertEqual(desktop.json()['display'], 'standalone')

    def test_organization_icon_is_a_public_letter_tile_and_tracks_rename(self):
        self.one.name = 'ООО «Мегаполис»'
        self.one.save(update_fields=['name'])
        self.two.name = 'Эверест'
        self.two.save(update_fields=['name'])
        self.client.force_login(self.user)
        icons_by_company = []
        for company, code in ((self.one, '041c'), (self.two, '042d')):
            manifest = self.client.get('/manifest.webmanifest', {'organization': company.pk}).json()
            icons = manifest['icons']
            self.assertEqual([icon['src'] for icon in icons], [
                f'/pwa-monograms/v1/{code}/192.png',
                f'/pwa-monograms/v1/{code}/512.png',
            ])
            self.assertIn('maskable', icons[1]['purpose'].split())
            profile = self.client.get('/api/me/', HTTP_X_ORGANIZATION_ID=str(company.pk)).json()
            self.assertEqual(profile['pwa_icon_url'], icons[0]['src'])
            icons_by_company.append(icons[1]['src'])

        self.two.name = 'Ёлка'
        self.two.save(update_fields=['name'])
        renamed = self.client.get('/manifest.webmanifest', {'organization': self.two.pk}).json()
        self.assertIn('/0401/', renamed['icons'][0]['src'])
        self.assertEqual(renamed['id'], '/')
        self.assertEqual(renamed['start_url'], f'/?organization={self.two.pk}')

        self.client.logout()
        images = []
        for url in icons_by_company:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response['Content-Type'], 'image/png')
            self.assertIn('immutable', response['Cache-Control'])
            self.assertNotIn('Cookie', response.get('Vary', ''))
            with Image.open(BytesIO(response.content)) as icon:
                self.assertEqual(icon.size, (512, 512))
                self.assertEqual(icon.getpixel((0, 0)), (24, 34, 46))
                self.assertEqual(icon.format, 'PNG')
            images.append(response.content)
        self.assertNotEqual(*images)
        thumbnail = self.client.get('/pwa-monograms/v1/041c/192.png')
        with Image.open(BytesIO(thumbnail.content)) as icon:
            self.assertEqual(icon.size, (192, 192))

    def test_monogram_endpoint_rejects_unsupported_glyphs_and_sizes(self):
        for url in ('/pwa-monograms/v1/00ff/192.png', '/pwa-monograms/v1/041c/2048.png'):
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post('/pwa-monograms/v1/041c/192.png').status_code, 405)

    def test_foreign_invalid_and_revoked_organization_cannot_supply_branding(self):
        self.client.force_login(self.user)
        for value in (self.foreign.pk,'bad','-1'):
            response=self.client.get('/manifest.webmanifest',{'organization':value})
            self.assertEqual(response.status_code,403)
            self.assertNotIn(self.foreign.name,response.content.decode())
        Membership.objects.filter(user=self.user,organization=self.two).update(active=False)
        self.assertEqual(self.client.get('/manifest.webmanifest',{'organization':self.two.pk}).status_code,403)

    def test_foreign_technician_link_and_inactive_mechanic_have_no_brand_access(self):
        Membership.objects.filter(user=self.user).delete()
        tech=Technician.objects.create(organization=self.foreign,full_name='Чужой механик')
        member=Membership.objects.create(user=self.user,organization=self.one,role='MECHANIC',technician=tech)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get('/manifest.webmanifest',{'organization':self.one.pk}).status_code,403)
        tech.organization=self.one;tech.active=False;tech.save()
        self.assertEqual(self.client.get('/manifest.webmanifest',{'organization':self.one.pk}).status_code,403)

    def test_login_and_password_setup_have_no_previous_product_name(self):
        for path in ('/login/','/employee-password/'):
            response=self.client.get(path,secure=True)
            self.assertNotContains(response,'Лифт Контроль')
            self.assertContains(response,'Рабочая панель')

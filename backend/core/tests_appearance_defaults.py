from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from .models import AppearanceDefault, AuditEvent, Membership, Organization


class AppearanceDefaultsTests(APITestCase):
    path = '/api/appearance-defaults/'

    def setUp(self):
        self.one = Organization.objects.create(name='Первая')
        self.two = Organization.objects.create(name='Вторая')
        self.owner = get_user_model().objects.create_superuser(username='owner', password='owner-test-only')
        self.admin = get_user_model().objects.create_user(username='admin')
        Membership.objects.create(user=self.admin, organization=self.one, role='ADMIN')
        self.client.force_authenticate(self.owner)

    def patch(self, values, generation=0, **extra):
        return self.client.patch(self.path, {
            'scope': 'organization', 'organization_id': self.one.pk,
            'values': values, 'expected_revisions': {str(self.one.pk): generation},
            **extra,
        }, format='json')

    def test_isolation_and_platform_only_write(self):
        self.assertEqual(self.patch({'season': 'winter'}).status_code, 200)
        self.client.force_authenticate(self.admin)
        current = self.client.get(self.path, HTTP_X_ORGANIZATION_ID=str(self.one.pk))
        self.assertEqual(current.json(), {'organization_id': self.one.pk, 'generation': 1,
                                         'values': {'season': 'winter'}, 'reset': {}})
        self.assertIn('no-store', current['Cache-Control'])
        self.assertEqual(self.client.get(self.path, HTTP_X_ORGANIZATION_ID=str(self.two.pk)).status_code, 403)
        self.assertEqual(self.client.get(self.path+'?scope=all').status_code, 403)
        self.assertEqual(self.patch({'season': 'autumn'}, generation=1).status_code, 403)
        self.assertEqual(self.client.get('/api/me/').json()['appearance_defaults']['values'], {'season': 'winter'})

    def test_confirmed_replacement_touches_only_selected_fields(self):
        self.assertEqual(self.patch({'season': 'winter', 'color': '#ABCDEF'}).status_code, 200)
        self.assertEqual(self.patch({'season': 'spring'}, generation=1, replace_personal=True).status_code, 400)
        self.assertEqual(self.patch({'season': 'spring'}, generation=1, replace_personal=True,
                                    confirm_replace=True).status_code, 200)
        row = AppearanceDefault.objects.get(organization=self.one)
        self.assertEqual(row.values, {'season': 'spring', 'color': '#abcdef'})
        self.assertEqual(row.reset, {'season': 1})
        self.assertFalse(AppearanceDefault.objects.filter(organization=self.two).exists())
        audit = AuditEvent.objects.filter(action='appearance.defaults.updated', organization=self.one).first()
        self.assertEqual(audit.details['before']['values'], {'season': 'winter', 'color': '#abcdef'})
        self.assertEqual(audit.details['after']['reset'], {'season': 1})
        self.assertEqual(audit.details['fields'], ['season'])
        self.assertEqual(self.patch({'color': None}, generation=2).status_code, 200)
        row.refresh_from_db()
        self.assertEqual(row.values, {'season': 'spring'})
        self.assertEqual(row.reset, {'season': 1})

    def test_apply_all_is_atomic_and_rejects_stale_preview(self):
        revisions = self.client.get(self.path+'?scope=all').json()['revisions']
        self.assertIn(str(self.one.pk), revisions)
        self.assertIn(str(self.two.pk), revisions)
        self.assertEqual(self.patch({'season': 'spring'}).status_code, 200)
        data = {'scope': 'all', 'values': {'season': 'autumn'}, 'expected_revisions': revisions}
        self.assertEqual(self.client.patch(self.path, data, format='json').status_code, 409)
        self.assertFalse(AppearanceDefault.objects.filter(organization=self.two).exists())
        data['expected_revisions'] = self.client.get(self.path+'?scope=all').json()['revisions']
        self.assertEqual(self.client.patch(self.path, data, format='json').status_code, 200)
        for company in (self.one, self.two):
            self.assertEqual(AppearanceDefault.objects.get(organization=company).values, {'season': 'autumn'})

    def test_rejects_unshared_and_invalid_values(self):
        for values in ({'wallpaper': 'custom'}, {'customWallpaper': 'data:image/jpeg;base64,abc='},
                       {'seasonMotion': True}, {'season': 'bad'}, {'scale': True},
                       {'wallpaperTransparency': 15}, {'contrast': 1}, {'mode': ['dark']},
                       {'color': 'red'}, {}):
            with self.subTest(values=values):
                self.assertEqual(self.patch(values).status_code, 400)
        self.assertFalse(AppearanceDefault.objects.filter(organization=self.one).exists())

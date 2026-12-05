from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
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

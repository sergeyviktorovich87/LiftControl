from datetime import timedelta
from io import BytesIO

from PIL import Image
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import AuditEvent, ChatMessage, CommissioningMessage, DutyShift, Membership, Organization, Technician, Ticket


class StaffAvatarTests(TestCase):
    def setUp(self):
        self.company = Organization.objects.create(name='Мегаполис')
        self.other = Organization.objects.create(name='Эверест')
        self.client = APIClient()
        self.mechanic = Technician.objects.create(organization=self.company, full_name='Алексей Андросов')
        self.admin = self.employee('ADMIN', 'Сергей', 'admin')
        self.dispatcher = self.employee('DISPATCHER', 'Ирина', 'dispatch')
        self.worker = self.employee('MECHANIC', 'Алексей', 'mechanic', technician=self.mechanic, can_commissioning=True)
        self.adjuster = self.employee('ADJUSTER', 'Иван', 'adjuster')
        self.foreign = self.employee('ADMIN', 'Чужой', 'foreign', company=self.other)

    def employee(self, role, name, username, company=None, **extra):
        user = get_user_model().objects.create_user(username, first_name=name)
        Membership.objects.create(user=user, organization=company or self.company, role=role, **extra)
        return user

    def request(self, method, user, path, body=None, company=None):
        self.client.force_authenticate(user)
        return getattr(self.client, method)(path, body, format='multipart',
                                           HTTP_X_ORGANIZATION_ID=str((company or self.company).pk))

    @staticmethod
    def photo(color='green'):
        output = BytesIO()
        Image.new('RGB', (350, 260), color).save(output, 'PNG')
        return SimpleUploadedFile('photo.png', output.getvalue(), content_type='image/png')

    def test_staff_contains_linked_and_unlinked_roles_with_no_duplicates_or_foreign_rows(self):
        archived = Technician.objects.create(organization=self.company, full_name='Архивный', active=False)
        Technician.objects.create(organization=self.company, full_name='Инженер', role='ENGINEER')
        archived_user = self.employee('DISPATCHER', 'Отключённый', 'retired', active=False)
        self.assertEqual(Membership.objects.filter(user=archived_user).count(), 1)
        result = self.request('get', self.dispatcher, '/api/staff/')
        self.assertEqual(result.status_code, 200)
        rows = {row['full_name']: row for row in result.data}
        self.assertEqual(len(result.data), 5)
        self.assertEqual(rows['Алексей Андросов']['roles'], ['Механик', 'Наладчик'])
        self.assertTrue(rows['Алексей Андросов']['can_view_lifts'])
        self.assertEqual(rows['Сергей']['roles'], ['Администратор'])
        self.assertEqual(rows['Ирина']['roles'], ['Диспетчер'])
        self.assertFalse(rows['Ирина']['can_view_lifts'])
        self.assertNotIn('Чужой', rows)
        self.assertNotIn('Отключённый', rows)
        archived_rows = self.request('get', self.worker, '/api/staff/?include_archived=1').data
        self.assertEqual({row['full_name'] for row in archived_rows if not row['active']},
                         {archived.full_name, 'Отключённый'})
        self.assertEqual(self.request('get', self.adjuster, '/api/staff/').status_code, 403)

    def test_avatar_lifecycle_is_account_level_and_private_to_the_organization(self):
        Membership.objects.create(user=self.admin, organization=self.other, role='DIRECTOR')
        own_path = '/api/me/avatar/'
        result = self.request('post', self.admin, own_path, {'photo': self.photo()})
        self.assertEqual(result.status_code, 200, result.data)
        first_url = result.data['avatar_url']
        self.assertEqual(self.request('get', self.admin, '/api/me/').data['avatar_url'], first_url)
        second_org_url = self.request('get', self.admin, '/api/me/', company=self.other).data['avatar_url']
        self.assertIn(f'organization={self.other.pk}', second_org_url)
        self.assertEqual(first_url.split('&v=')[-1], second_org_url.split('&v=')[-1])
        my_row = next(row for row in self.request('get', self.worker, '/api/staff/').data if row['full_name']=='Сергей')
        served = self.request('get', self.worker, my_row['avatar_url'])
        self.assertEqual(served.status_code, 200)
        self.assertEqual(served['Content-Type'], 'image/jpeg')
        self.assertEqual(served['Cache-Control'], 'private, no-store')
        self.assertEqual(Image.open(BytesIO(served.content)).size, (256, 256))
        self.assertEqual(self.request('get', self.adjuster, my_row['avatar_url']).status_code, 403)
        self.assertEqual(self.request('get', self.foreign, f'/api/staff/{self.worker.pk}/avatar/', company=self.other).status_code, 404)
        self.assertEqual(self.request('delete', self.worker, my_row['avatar_url']).status_code, 405)
        own = self.request('get', self.admin, own_path, company=self.other)
        self.assertEqual(own.content, served.content)
        self.assertEqual(own['Cache-Control'], 'private, no-store')
        replaced = self.request('post', self.admin, own_path, {'photo': self.photo('red')})
        self.assertNotEqual(first_url, replaced.data['avatar_url'])
        self.assertIsNone(self.request('delete', self.admin, own_path, company=self.other).data['avatar_url'])
        self.assertEqual(self.request('get', self.admin, own_path).status_code, 404)
        self.assertEqual(AuditEvent.objects.filter(action='avatar.saved', actor=self.admin).count(), 2)

    def test_upload_rejects_non_image_and_allows_adjuster_to_change_own_avatar(self):
        own_path = '/api/me/avatar/'
        fake = SimpleUploadedFile('fake.png', b'<svg/>', content_type='image/png')
        self.assertEqual(self.request('post', self.admin, own_path, {'photo': fake}).status_code, 400)
        self.assertEqual(self.request('post', self.adjuster, own_path, {'photo': self.photo()}).status_code, 200)
        self.assertEqual(self.request('get', self.adjuster, own_path).status_code, 200)

    def test_current_duty_uses_profile_avatar_and_updates_after_replacement(self):
        now = timezone.now()
        DutyShift.objects.create(
            organization=self.company, technician=self.mechanic,
            start=now-timedelta(hours=1), end=now+timedelta(hours=1),
        )
        self.assertIsNone(self.request('get', self.dispatcher, '/api/me/').data['duty_shift']['avatar_url'])
        self.assertEqual(self.request('post', self.worker, '/api/me/avatar/', {'photo': self.photo()}).status_code, 200)
        current = self.request('get', self.dispatcher, '/api/me/').data['duty_shift']['avatar_url']
        self.assertTrue(current.startswith(f'/api/staff/{self.worker.pk}/avatar/?organization={self.company.pk}'))
        self.assertEqual(self.request('get', self.dispatcher, current).status_code, 200)
        self.request('post', self.worker, '/api/me/avatar/', {'photo': self.photo('red')})
        replaced = self.request('get', self.dispatcher, '/api/me/').data['duty_shift']['avatar_url']
        self.assertNotEqual(current, replaced)
        self.assertIsNone(self.request('get', self.foreign, '/api/me/', company=self.other).data['duty_shift'])
        self.assertEqual(self.request('get', self.foreign, replaced, company=self.other).status_code, 404)
        self.request('delete', self.worker, '/api/me/avatar/')
        self.assertIsNone(self.request('get', self.dispatcher, '/api/me/').data['duty_shift']['avatar_url'])


    def test_chat_author_photo_is_scoped_to_active_membership(self):
        message = ChatMessage.objects.create(organization=self.company, author=self.worker, body='Проверил лифт')
        path = f'/api/chat/{message.pk}/'
        self.request('post', self.worker, '/api/me/avatar/', {'photo': self.photo()})
        listing = self.request('get', self.dispatcher, '/api/chat/').data
        url = listing[0]['author_avatar_url']
        self.assertEqual(self.request('get', self.dispatcher, path).data['author_avatar_url'], url)
        self.assertEqual(self.request('get', self.dispatcher, url).status_code, 200)
        self.assertEqual(self.request('get', self.foreign, url, company=self.other).status_code, 404)
        Membership.objects.filter(user=self.worker, organization=self.company).update(active=False)
        self.assertIsNone(self.request('get', self.dispatcher, path).data['author_avatar_url'])
        self.assertEqual(self.request('get', self.dispatcher, url).status_code, 404)

    def test_commissioning_chat_photo_is_available_to_adjuster_with_access(self):
        Membership.objects.filter(user=self.adjuster, organization=self.company).update(can_commissioning=True)
        self.request('post', self.worker, '/api/me/avatar/', {'photo': self.photo()})
        self.request('post', self.dispatcher, '/api/me/avatar/', {'photo': self.photo()})
        self.request('post', self.admin, '/api/me/avatar/', {'photo': self.photo()})
        self.assertEqual(self.request('get', self.adjuster, f'/api/commissioning/avatars/{self.admin.pk}/').status_code, 404)
        message = CommissioningMessage.objects.create(
            organization=self.company, author=self.worker, text='Пусконаладка завершена',
        )
        listing = self.request('get', self.adjuster, '/api/commissioning/chat/')
        self.assertEqual(listing.status_code, 200)
        url = listing.data[0]['author_avatar_url']
        self.assertTrue(url.startswith(f'/api/commissioning/avatars/{self.worker.pk}/?'))
        self.assertEqual(self.request('get', self.adjuster, url).status_code, 200)
        self.assertEqual(self.request('get', self.adjuster, f'/api/commissioning/chat/{message.pk}/').data['author_avatar_url'], url)
        self.assertEqual(self.request('get', self.dispatcher, url).status_code, 403)
        self.assertEqual(self.request('get', self.foreign, url, company=self.other).status_code, 404)
        self.assertEqual(self.request('get', self.adjuster, f'/api/commissioning/avatars/{self.dispatcher.pk}/').status_code, 404)
        Membership.objects.filter(user=self.worker, organization=self.company).update(can_commissioning=False)
        self.assertIsNone(self.request('get', self.adjuster, '/api/commissioning/chat/').data[0]['author_avatar_url'])

    def test_assignee_photo_is_returned_only_on_the_ticket_card(self):
        ticket = Ticket.objects.create(organization=self.company, assigned_to=self.mechanic, title='Заявка')
        self.request('post', self.worker, '/api/me/avatar/', {'photo': self.photo()})
        path = f'/api/tickets/{ticket.pk}/'
        result = self.request('get', self.dispatcher, path)
        self.assertEqual(result.status_code, 200)
        url = result.data['assignee_avatar_url']
        self.assertTrue(url.startswith(f'/api/staff/{self.worker.pk}/avatar/?'))
        self.assertNotIn('assignee_avatar_url', self.request('get', self.dispatcher, '/api/tickets/').data[0])
        ticket.assigned_to = None
        ticket.save(update_fields=['assigned_to'])
        self.assertIsNone(self.request('get', self.dispatcher, path).data['assignee_avatar_url'])

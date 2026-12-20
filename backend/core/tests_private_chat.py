from tempfile import TemporaryDirectory
from uuid import uuid4
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache.backends.locmem import LocMemCache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .models import ChatMessage, CommissioningMessage, MediaAsset, Membership, NotificationInbox, Organization, PlanningPushDelivery, PrivateChatMessage, PushSubscription
from .notification_content import inbox_text
from .planning_push import target
from .views import ChatThrottle


class PrivateChatTests(TestCase):
    def setUp(self):
        # Django rolls back fixture IDs, but DRF's cache survives the rollback.
        # Give each test a fresh cache without changing ChatThrottle's real rate.
        throttle_cache = LocMemCache('private-chat-test-'+uuid4().hex,{})
        self.addCleanup(throttle_cache.clear)
        self.enterContext(patch.object(ChatThrottle,'cache',throttle_cache))
        self.fake_media = TemporaryDirectory()
        self.addCleanup(self.fake_media.cleanup)
        setting = override_settings(MEDIA_ROOT=self.fake_media.name)
        setting.enable()
        self.addCleanup(setting.disable)
        self.company = Organization.objects.create(name='ООО Тест')
        self.other = Organization.objects.create(name='ООО Другое')
        self.a = self.add('alice', commissioning=True)
        self.b = self.add('bob', commissioning=True)
        self.c = self.add('manager', role='ADMIN')
        self.d = self.add('invited', role='ADJUSTER', commissioning=True)
        self.inactive = self.add('inactive', active=False)
        self.outside = self.add('outside', org=self.other)
        self.unqualified = self.add('unqualified', role='MECHANIC')
        self.super = get_user_model().objects.create_superuser(username='root-chat', password='synthetic')
        Membership.objects.create(user=self.a,organization=self.other,role='DISPATCHER',can_commissioning=True)
        Membership.objects.create(user=self.b,organization=self.other,role='DISPATCHER',can_commissioning=True)
        self.client = APIClient()
        self.operations = '/api/chat-private/'
        self.commissioning = '/api/commissioning/chat-private/'

    def add(self, username, role='DISPATCHER', commissioning=False, active=True, org=None):
        user = get_user_model().objects.create_user(username=username, first_name=username.capitalize())
        Membership.objects.create(user=user, organization=org or self.company, role=role, active=active, can_commissioning=commissioning)
        return user

    def as_user(self, user, org=None):
        self.client.force_authenticate(user)
        self.client.defaults['HTTP_X_ORGANIZATION_ID'] = str((org or self.company).pk)
        return self.client

    def create(self, path=None, sender=None, peer=None):
        res = self.as_user(sender or self.a).post(path or self.operations, {'user_id': (peer or self.b).pk}, format='json')
        self.assertIn(res.status_code, (200, 201), res.content)
        return res.json()['dialog']['id']

    def send(self, dialog, *, path=None, body='Личное тестовое сообщение', sender=None, token=None):
        res = self.as_user(sender or self.a).post(f'{path or self.operations}{dialog}/messages/',
            {'body': body, 'client_id': token or str(uuid4())}, format='json')
        self.assertIn(res.status_code, (200, 201), res.content)
        return res.json()['message']

    def test_rosters_include_quiet_eligible_staff_exclude_other_staff(self):
        roster = self.as_user(self.a).get(self.operations+'participants/').json()
        self.assertEqual({p['id'] for p in roster['participants']}, {self.a.pk, self.b.pk, self.c.pk})
        self.assertEqual(roster['total'], 3)
        roster = self.as_user(self.d).get(self.commissioning+'participants/').json()
        self.assertEqual({p['id'] for p in roster['participants']}, {self.a.pk, self.b.pk, self.c.pk, self.d.pk})
        self.assertEqual(self.as_user(self.d).get(self.operations+'participants/').status_code, 403)
        self.assertEqual(self.as_user(self.super).get(self.operations+'participants/').status_code, 403)

    def test_pair_is_unique_and_scope_and_company_are_distinct(self):
        chat = self.create()
        self.assertEqual(chat, self.create(sender=self.b, peer=self.a))
        other_scope = self.create(path=self.commissioning)
        self.assertNotEqual(other_scope, chat)
        result = self.as_user(self.a, self.other).post(self.operations, {'user_id': self.b.pk}, format='json')
        self.assertNotEqual(result.json()['dialog']['id'], chat)
        result = self.as_user(self.b).get(f'{self.operations}{chat}/').json()
        self.assertEqual({p['id'] for p in result['participants']}, {self.a.pk, self.b.pk})
        self.assertEqual(result['dialog']['participant']['id'], self.a.pk)

    def test_only_pair_receives_notification_and_read_receipt(self):
        for person in (self.a,self.b,self.c):
            PushSubscription.objects.create(organization=self.company,user=person,
                endpoint=f'https://example.invalid/{person.pk}',p256dh='synthetic-key',auth='synthetic-auth')
        chat = self.create()
        item = self.send(chat)
        row = NotificationInbox.objects.get(event_type='private_chat_message')
        self.assertEqual((row.user, row.target_id, row.target_type), (self.b, chat, 'private_chat'))
        self.assertEqual(inbox_text(row), '')
        row.body = 'Unexpected private body in transport record'
        self.assertEqual(inbox_text(row), '')
        self.assertIsNone(row.commissioning_push_after)
        self.assertEqual(list(PlanningPushDelivery.objects.filter(notification=row).values_list('subscription__user_id',flat=True)), [self.b.pk])
        self.assertTrue(target(row).endswith(f'#chat/private/{chat}'))
        self.assertEqual(self.as_user(self.b).get(self.operations).json()['unread'], 1)
        counters = self.as_user(self.b).get('/api/notifications/counts/').json()
        self.assertEqual((counters['unread'], counters['sections']['chat'], counters['sections']['commissioning'], counters['commissioning_chat']), (1, 1, 0, 0))
        self.as_user(self.a).post(f'{self.operations}{chat}/read/', {'through': item['id']}, format='json')
        self.assertIsNone(PrivateChatMessage.objects.get(pk=item['id']).read_at)
        result = self.as_user(self.b).post(f'{self.operations}{chat}/read/', {'through': item['id']}, format='json')
        self.assertEqual(result.json()['marked'], 1)
        self.assertEqual(self.as_user(self.b).get(self.operations).json()['unread'], 0)
        self.assertIsNotNone(self.as_user(self.a).get(f'{self.operations}{chat}/messages/').json()['messages'][0]['read_at'])
        row.refresh_from_db()
        self.assertIsNotNone(row.read_at)
        self.assertEqual(self.as_user(self.b).get('/api/notifications/counts/').json()['sections']['chat'], 0)

    def test_section_badges_include_only_corresponding_private_chat_inboxes(self):
        ops = self.create()
        self.send(ops)
        commissioning = self.create(path=self.commissioning)
        message = self.send(commissioning, path=self.commissioning)
        counters = self.as_user(self.b).get('/api/notifications/counts/').json()
        self.assertEqual((counters['unread'], counters['sections']['chat'], counters['sections']['commissioning'], counters['commissioning_chat']), (2, 1, 1, 1))
        self.as_user(self.b).post(f'{self.commissioning}{commissioning}/read/', {'through': message['id']}, format='json')
        counters = self.as_user(self.b).get('/api/notifications/counts/').json()
        self.assertEqual((counters['unread'], counters['sections']['chat'], counters['sections']['commissioning'], counters['commissioning_chat']), (1, 1, 0, 0))

    def test_private_after_zero_starts_from_empty_dialog_and_pages_in_ascending_order(self):
        chat = self.create()
        rows = PrivateChatMessage.objects.bulk_create([
            PrivateChatMessage(dialog_id=chat,author=self.a,client_id=uuid4(),payload_hash='0'*64,body=f'Synthetic {i}')
            for i in range(62)
        ])
        client = self.as_user(self.b)
        path=f'{self.operations}{chat}/messages/'
        first = client.get(path,{'after':0}).json()
        self.assertEqual([m['id'] for m in first['messages']], [m.pk for m in rows[:50]])
        self.assertEqual(first['next_after'],rows[49].pk)
        second = client.get(path,{'after':first['next_after']}).json()
        self.assertEqual([m['id'] for m in second['messages']], [m.pk for m in rows[50:]])
        self.assertIsNone(second['next_after'])
        self.assertEqual(client.get(path,{'after':-1}).status_code,400)

    def test_retry_is_idempotent_and_private_search_returns_only_expected_history(self):
        chat = self.create()
        uid = str(uuid4())
        first = self.send(chat, token=uid, body='Кодовое слово для теста')
        self.assertEqual(self.send(chat, token=uid, body='Кодовое слово для теста')['id'], first['id'])
        self.send(chat, body='Другая строка')
        self.assertEqual(PrivateChatMessage.objects.count(), 2)
        self.assertEqual(NotificationInbox.objects.filter(event_type='private_chat_message').count(), 2)
        result = self.as_user(self.b).post(f'{self.operations}{chat}/search/', {'query':'слово'}, format='json')
        self.assertEqual([x['id'] for x in result.json()['messages']], [first['id']])
        self.assertEqual(ChatMessage.objects.count(), 0)
        self.assertEqual(CommissioningMessage.objects.count(), 0)
        self.assertNotIn('Кодовое слово', self.as_user(self.a).get('/api/chat/').content.decode())

    def test_private_attachment_and_eligibility_follow_active_scope(self):
        chat = self.create(path=self.commissioning, peer=self.d)
        sent = self.as_user(self.a).post(f'{self.commissioning}{chat}/messages/', {
            'client_id':str(uuid4()), 'files': [SimpleUploadedFile('sample.txt', b'picture data'),SimpleUploadedFile('other.txt', b'other data')],
        })
        self.assertEqual(sent.status_code, 201, sent.content)
        first, second = sent.json()['message']['attachments']
        a = first if first['name']=='sample.txt' else second
        self.assertEqual(MediaAsset.objects.count(), 0)
        data = self.as_user(self.d).get(a['url'])
        self.assertEqual(data.status_code, 200)
        self.assertEqual(data['Cache-Control'], 'private, no-store')
        self.assertEqual(b''.join(data.streaming_content), b'picture data')
        self.assertEqual(self.as_user(self.c).get(a['url']).status_code, 404)
        self.assertEqual(self.as_user(self.a).get(f'{self.operations}{chat}/').status_code, 404)
        self.assertEqual(self.as_user(self.a, self.other).get(f'{self.commissioning}{chat}/').status_code, 404)
        self.assertNotEqual(self.as_user(self.super).get(f'{self.commissioning}{chat}/').status_code, 200)
        Membership.objects.filter(organization=self.company, user=self.d).update(can_commissioning=False)
        self.assertNotEqual(self.as_user(self.d).get(a['url']).status_code, 200)
        self.assertEqual(self.as_user(self.a).get(f'{self.commissioning}{chat}/').status_code, 404)
        self.assertEqual(self.as_user(self.d).get('/api/notifications/').json()['results'], [])

    def test_explicit_read_ids_preserve_unseen_messages(self):
        chat = self.create()
        items = [row.pk for row in PrivateChatMessage.objects.bulk_create([
            PrivateChatMessage(dialog_id=chat, author=self.a, client_id=uuid4(), payload_hash='1'*64,
                               body=f'Сообщение {i}') for i in range(52)
        ])]
        page = self.as_user(self.b).get(f'{self.operations}{chat}/messages/').json()
        self.assertNotIn(items[0], [row['id'] for row in page['messages']])
        result = self.as_user(self.b).post(f'{self.operations}{chat}/read/', {'ids': items[-2:]}, format='json')
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(result.json()['marked'], 2)
        self.assertEqual(self.as_user(self.b).get(self.operations).json()['unread'], 50)
        self.assertIsNone(PrivateChatMessage.objects.get(pk=items[0]).read_at)

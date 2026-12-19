import io
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.test import APITestCase

from .models import AuditEvent, Membership, Organization, ProductFeedback


class FeedbackPilot(APITestCase):
    def setUp(self):
        cache.clear()
        self.a = Organization.objects.create(name='Company A')
        self.b = Organization.objects.create(name='Company B')
        self.author = self.member('author', self.a, 'DISPATCHER')
        self.colleague = self.member('colleague', self.a, 'DISPATCHER')
        self.admin = self.member('admin', self.a, 'ADMIN')
        self.outside = self.member('outside', self.b, 'ADMIN')
        self.path = '/api/feedback/'

    def member(self, username, company, role):
        user = get_user_model().objects.create_user(username=username)
        Membership.objects.create(user=user, organization=company, role=role)
        return user

    def identity(self, user, company):
        self.client.force_authenticate(user=user)
        self.client.credentials(HTTP_X_ORGANIZATION_ID=str(company.pk))

    def submit(self, **fields):
        self.identity(self.author, self.a)
        return self.client.post(self.path, {'kind': 'BUG', 'description': 'Example', **fields})

    def test_explicit_photo_scoped_org_and_owner(self):
        source = io.BytesIO()
        exif = Image.Exif()
        exif[0x010F] = 'VendorSynthetic'
        exif[0x0112] = 6  # Orientation: rotate by 90 degrees.
        Image.new('RGB', (12, 16), 'red').save(
            source, 'JPEG', comment=b'GPS: synthetic', exif=exif,
            icc_profile=b'private synthetic ICC')
        sent = self.submit(photo=SimpleUploadedFile('user-secret-name.jpg', source.getvalue(), 'image/jpeg'),
                           screen='home', client_version='0.13.113')
        self.assertEqual(sent.status_code, 201, sent.data)
        self.assertEqual(sent.data['state'], 'NEW')
        photo = sent.data['photo_url']
        view = self.client.get(photo)
        self.assertEqual(view.status_code, 200)
        self.assertEqual(view['Cache-Control'], 'private, no-store')
        for value in (b'GPS: synthetic', b'VendorSynthetic', b'private synthetic ICC'):
            self.assertNotIn(value, view.content)
        with Image.open(io.BytesIO(view.content)) as normalized:
            self.assertEqual(normalized.size, (16, 12))
            self.assertFalse(normalized.getexif())
        self.assertEqual(self.client.get(photo).content, view.content)
        self.assertNotIn('secret', str(sent.data))
        self.assertEqual(self.client.get(self.path).data['count'], 1)
        self.identity(self.colleague, self.a)
        self.assertEqual(self.client.get(photo).status_code, 404)
        self.assertEqual(self.client.get(self.path).data['count'], 0)
        self.assertEqual(self.client.get(self.path + '?scope=queue').status_code, 403)
        self.identity(self.outside, self.b)
        self.assertEqual(self.client.get(photo).status_code, 404)
        self.assertEqual(self.client.get(self.path + '?scope=queue').data['count'], 0)
        self.identity(self.admin, self.a)
        self.assertEqual(self.client.get(photo).status_code, 200)
        self.assertEqual(self.client.get(self.path + '?scope=queue').data['count'], 1)
        self.client.force_authenticate(user=None)
        self.assertIn(self.client.get(photo).status_code, (401, 403))

    def test_admin_can_triage_but_cannot_claim_release(self):
        sent = self.submit()
        self.assertEqual(sent.status_code, 201)
        target = self.path + f"{sent.data['id']}/"
        self.assertEqual(self.client.patch(target, {'state': 'WORKING'}, format='json').status_code, 403)
        self.identity(self.outside, self.b)
        self.assertEqual(self.client.patch(target, {'state': 'WORKING'}, format='json').status_code, 404)
        self.identity(self.admin, self.a)
        for state in ('AVAILABLE', 'RELEASED', 'REVIEW'):
            self.assertEqual(self.client.patch(target, {'state': state}, format='json').status_code, 400)
        for state in ('WORKING', 'REVIEW'):
            self.assertEqual(self.client.patch(target, {'state': state}, format='json').status_code, 200)
        self.assertEqual(self.client.patch(target, {'state': 'REVIEW'}, format='json').status_code, 400)
        self.assertEqual(AuditEvent.objects.filter(action='product_feedback.state').count(), 2)

    def test_idempotent_creation_keeps_one_photo_and_rejects_changed_payload(self):
        def image(color='red'):
            result = io.BytesIO()
            Image.new('RGB', (12, 12), color).save(result, 'JPEG')
            return SimpleUploadedFile('feedback.jpg', result.getvalue(), 'image/jpeg')
        self.identity(self.author, self.a)
        key = str(uuid4())
        def send(description='Example', color='red'):
            return self.client.post(self.path, {'kind': 'BUG', 'description': description, 'photo': image(color)},
                                    HTTP_IDEMPOTENCY_KEY=key)
        first = send()
        self.assertEqual(first.status_code, 201, first.data)
        with patch('core.product_feedback.normalize', side_effect=AssertionError('replay should not decode photo')):
            replay = send()
            self.assertEqual(replay.status_code, 200, replay.data)
            self.assertEqual(replay.data['id'], first.data['id'])
            self.assertEqual(send('Changed description').status_code, 409)
            self.assertEqual(send(color='blue').status_code, 409)
        self.assertEqual(ProductFeedback.objects.count(), 1)
        self.assertEqual(AuditEvent.objects.count(), 0)
        self.assertEqual(self.client.get(first.data['photo_url']).status_code, 200)

    def test_idempotency_key_isolation_and_validation(self):
        key = str(uuid4())
        payload = {'kind': 'IDEA', 'description': 'Example'}
        self.identity(self.author, self.a)
        self.assertEqual(self.client.post(self.path, payload, HTTP_IDEMPOTENCY_KEY='invalid').status_code, 400)
        first = self.client.post(self.path, payload, HTTP_IDEMPOTENCY_KEY=key)
        self.identity(self.colleague, self.a)
        other_author = self.client.post(self.path, payload, HTTP_IDEMPOTENCY_KEY=key)
        Membership.objects.create(user=self.author, organization=self.b, role='DISPATCHER')
        self.identity(self.author, self.b)
        other_org = self.client.post(self.path, payload, HTTP_IDEMPOTENCY_KEY=key)
        self.assertEqual([x.status_code for x in (first, other_author, other_org)], [201, 201, 201])
        self.assertEqual(len({x.data['id'] for x in (first, other_author, other_org)}), 3)

    def test_bad_image_and_extra_metadata_rejected(self):
        self.assertEqual(self.submit(screen='home?personal=value').status_code, 400)
        self.assertEqual(self.submit(logs='not collected').status_code, 400)
        self.assertEqual(self.submit(photo=SimpleUploadedFile('fake.png', b'not-image', 'image/png')).status_code, 400)
        self.assertEqual(self.submit(photo=SimpleUploadedFile('large.jpg', b'0'*(3*1024**2+1), 'image/jpeg')).status_code, 400)
        self.assertFalse(ProductFeedback.objects.exists())

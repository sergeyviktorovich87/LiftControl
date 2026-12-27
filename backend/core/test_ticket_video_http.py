from pathlib import Path
import hashlib, uuid
from django.core.files.uploadedfile import SimpleUploadedFile
from .tests_media_vault import MediaVaultTests
class TicketVideoHTTP(MediaVaultTests):
    def test_video_http_exact(self):
        for codec in ('h264','hevc'):
            raw=(Path(__file__).resolve().parents[2]/(codec+'.mp4')).read_bytes()
            r=self.client.post('/api/media/uploads/', {'upload_id':str(uuid.uuid4()),'kind':'ticket','target_id':self.ticket.pk,'file':SimpleUploadedFile(codec+'.mp4',raw,content_type='video/mp4')},format='multipart',HTTP_X_ORGANIZATION_ID=str(self.org.pk))
            self.assertEqual(r.status_code,201,r.content)
            url=r.json()['asset']['url']
            listing=self.client.get(f'/api/media/?ticket={self.ticket.pk}')
            self.assertIn(url,[a['url'] for a in listing.json()['results']])
            full=self.client.get(url)
            self.assertEqual(full.status_code,200)
            self.assertEqual(full['Content-Type'],'video/mp4')
            self.assertEqual(full['Content-Length'],str(len(raw)))
            self.assertEqual(b''.join(full.streaming_content),raw)
            self.assertEqual(full['Content-Security-Policy'],"default-src 'none'; sandbox")
            r=self.client.get(url,HTTP_RANGE='bytes=0-31')
            self.assertEqual(r.status_code,206)
            self.assertEqual(r['Content-Type'],'video/mp4')
            self.assertEqual(r['Content-Range'],f'bytes 0-31/{len(raw)}')
            self.assertEqual(r['Content-Length'],'32')
            self.assertEqual(b''.join(r.streaming_content),raw[:32])
            self.assertEqual(r['Cache-Control'],'private, no-store')
            print(codec, 'full 200 / 206 exact /', 'HEAD',self.client.head(url).status_code, 'CSP',full['Content-Security-Policy'])
            self.client.force_authenticate(self.owner)
            self.assertEqual(self.client.get(url,HTTP_X_ORGANIZATION_ID=str(self.other.pk),HTTP_RANGE='bytes=0-7').status_code,404)
            self.client.force_authenticate(None)
            self.assertIn(self.client.get(url,HTTP_RANGE='bytes=0-7').status_code,(401,403))
            self.client.force_authenticate(self.worker)

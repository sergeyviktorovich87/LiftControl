import hashlib
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('release_image',
    Path(__file__).resolve().parents[1] / 'deploy/offline/load-release-image.py')
release_image = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release_image)


class PrebuiltTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.package = Path(directory.name)
        self.archive = self.package / 'LiftControl-v0.13.64-server-image.tar.gz'
        self.archive.write_bytes(b'validated release bytes')
        self.image_id = 'sha256:' + 'b' * 64
        self.commit = 'a' * 40
        self.candidate = 'liftcontrol-api:update-candidate-test'
        (self.package / 'SERVER_IMAGE.json').write_text(json.dumps({
            'bytes': self.archive.stat().st_size, 'image_bytes': 400,
            'image_id': self.image_id, 'sha256': hashlib.sha256(self.archive.read_bytes()).hexdigest(),
        }))

    def test_bad_archive_never_reaches_docker_load(self):
        self.archive.write_bytes(b'changed')
        with patch.object(release_image, 'inspect', return_value=None), patch.object(release_image, 'docker') as docker:
            docker.return_value.stdout = str(self.package)
            with self.assertRaisesRegex(ValueError, 'ARCHIVE_HASH_MISMATCH'):
                release_image.load(self.package, '0.13.64', self.commit, self.candidate)
            self.assertEqual(docker.call_args_list[0].args, ('info', '--format', '{{.DockerRootDir}}'))
            self.assertEqual(docker.call_count, 1)

    def test_loads_verified_archive_and_checks_image_identity(self):
        record = {'Id': self.image_id, 'Os': 'linux', 'Architecture': 'amd64',
                  'Config': {'User': '10001:10001', 'Env': [f'BUILD_COMMIT={self.commit}']}}
        with patch.object(release_image, 'inspect', side_effect=[None, record]), patch.object(release_image, 'docker') as docker:
            docker.return_value.stdout = str(self.package)
            release_image.load(self.package, '0.13.64', self.commit, self.candidate)
            docker.assert_any_call('image', 'load', '--input', str(self.archive))
            docker.assert_any_call('image', 'tag', self.image_id, self.candidate)
        record['Config']['Env'] = ['BUILD_COMMIT=not-the-release']
        with patch.object(release_image, 'inspect', return_value=record), patch.object(release_image, 'docker') as docker:
            with self.assertRaisesRegex(ValueError, 'IMAGE_IDENTITY_MISMATCH'):
                release_image.load(self.package, '0.13.64', self.commit, self.candidate)
            docker.assert_not_called()

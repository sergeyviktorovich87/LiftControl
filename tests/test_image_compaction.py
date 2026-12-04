import copy
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('compact_image', ROOT/'deploy/offline/compact-image.py')
compact = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compact)


class ImageCompactionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = {
            'Id': 'sha256:' + 'a'*64, 'Architecture': 'amd64', 'Os': 'linux', 'Size': 1024,
            'RootFS': {'Layers': ['sha256:' + str(i) for i in range(496)]},
            'Config': {'User': '10001:10001', 'WorkingDir': '/app',
                       'Env': ['PYTHONUNBUFFERED=1', 'LITERAL=$PATH "quotes" \\ newline\nvalue'],
                       'Entrypoint': None, 'Cmd': ['gunicorn', 'liftcontrol.wsgi:application'],
                       'ExposedPorts': {'8000/tcp': {}}, 'Volumes': {'/test': {}},
                       'Labels': {'literal': '$HOME'}, 'Shell': ['/bin/bash', '-c'],
                       'Healthcheck': {'Test': ['CMD', 'python', '-V'], 'Interval': 1000000}},
        }
        self.calls = []
        self.loaded = None

    def fake_docker(self, *args, **kwargs):
        self.calls.append(args)
        if args[:2] == ('container', 'export'):
            kwargs['stdout'].write(b'root filesystem')
        return SimpleNamespace(stdout=json.dumps(str(self.root)), returncode=0)

    def fake_load(self, rootfs, config, tag):
        self.loaded = json.loads(config)
        self.assertEqual(rootfs.read_bytes(), b'root filesystem')

    def fake_inspect(self, image):
        if self.loaded is None:
            return self.source
        return {**self.source, 'Id': 'sha256:'+'b'*64,
                'RootFS': {'Layers': self.loaded['rootfs']['diff_ids']},
                'Config': self.loaded['config']}

    def run_compact(self, **kwargs):
        with patch.object(compact, 'inspect_image', side_effect=self.fake_inspect), \
                patch.object(compact, 'docker', side_effect=self.fake_docker), \
                patch.object(compact, 'require_space') as space, \
                patch.object(compact, 'load_rootfs', side_effect=self.fake_load):
            result = compact.compact(self.source['Id'], temp_root=self.root, **kwargs)
        return result, space

    def test_deep_image_preserves_configuration_and_never_uses_running_container(self):
        result, space = self.run_compact()
        self.assertRegex(result, r'^sha256:[a-f0-9]{64}$')
        self.assertNotEqual(result, self.source['Id'])
        self.assertEqual(self.loaded['config'], self.source['Config'])
        self.assertEqual(len(self.loaded['rootfs']['diff_ids']), 1)
        self.assertEqual(space.call_count, 2)
        create = next(args for args in self.calls if args[:2] == ('container', 'create'))
        name = create[create.index('--name') + 1]
        self.assertEqual(create[-1], self.source['Id'])
        self.assertIn(('container', 'export', name), self.calls)
        self.assertIn(('container', 'rm', '--volumes', name), self.calls)
        self.assertNotIn('--volumes-from', create)
        self.assertFalse(any(args[1] in ('start', 'run', 'stop', 'prune', 'tag') for args in self.calls))
        self.assertFalse(list(self.root.glob('liftcontrol-compact-*')))

    def test_shallow_image_is_reused_without_export_or_disk_copy(self):
        self.source['RootFS']['Layers'] = ['one'] * 64
        result, space = self.run_compact()
        self.assertEqual(result, self.source['Id'])
        self.assertEqual(self.calls, [])
        space.assert_not_called()

    def test_archive_uses_exact_json_and_single_rootfs_without_second_disk_copy(self):
        rootfs = self.root/'rootfs.tar'
        rootfs.write_bytes(b'fixture rootfs tar')
        config = compact.archive_config(self.source, 'b'*64)
        stream = io.BytesIO()
        compact.write_archive(stream, rootfs, config, 'liftcontrol-api:test-flat')
        with tarfile.open(fileobj=io.BytesIO(stream.getvalue())) as archive:
            manifest = json.load(archive.extractfile('manifest.json'))[0]
            self.assertEqual(manifest['RepoTags'], ['liftcontrol-api:test-flat'])
            self.assertEqual(manifest['Layers'], ['layer.tar'])
            self.assertEqual(archive.extractfile(manifest['Config']).read(), config)
            self.assertEqual(archive.extractfile('layer.tar').read(), rootfs.read_bytes())
        self.assertEqual(json.loads(config)['config'], self.source['Config'])

    def test_no_space_refuses_before_creating_container(self):
        with patch.object(compact, 'inspect_image', return_value=self.source), \
                patch.object(compact, 'docker', side_effect=self.fake_docker), \
                patch.object(compact, 'shutil') as disk:
            disk.disk_usage.return_value.free = 0
            with self.assertRaisesRegex(RuntimeError, 'IMAGE_COMPACTION_SPACE'):
                compact.compact(self.source['Id'], temp_root=self.root)
        self.assertFalse(any(args[0] == 'container' for args in self.calls))

    def test_export_failure_removes_only_temporary_container_and_export(self):
        def fail_export(*args, **kwargs):
            if args[:2] == ('container', 'export'):
                raise subprocess.CalledProcessError(1, args)
            return self.fake_docker(*args, **kwargs)
        with patch.object(compact, 'inspect_image', return_value=self.source), \
                patch.object(compact, 'docker', side_effect=fail_export), \
                patch.object(compact, 'require_space'):
            with self.assertRaises(subprocess.CalledProcessError):
                compact.compact(self.source['Id'], temp_root=self.root)
        self.assertEqual(self.calls[-1][:3], ('container', 'rm', '--volumes'))
        self.assertFalse(list(self.root.iterdir()))

    def test_insufficient_space_after_export_does_not_load_image(self):
        with patch.object(compact, 'inspect_image', return_value=self.source), \
                patch.object(compact, 'docker', side_effect=self.fake_docker), \
                patch.object(compact, 'require_space', side_effect=[None, RuntimeError('SPACE')]), \
                patch.object(compact, 'load_rootfs') as load:
            with self.assertRaisesRegex(RuntimeError, 'SPACE'):
                compact.compact(self.source['Id'], temp_root=self.root)
        load.assert_not_called()
        self.assertEqual(self.calls[-1][:3], ('container', 'rm', '--volumes'))
        self.assertFalse(list(self.root.iterdir()))

    def test_configuration_change_is_rejected(self):
        original = copy.deepcopy(self.source)
        def bad_inspect(image):
            if self.loaded is None:
                return original
            return {**self.fake_inspect(image), 'Config': {'User': 'root'}}
        with patch.object(compact, 'inspect_image', side_effect=bad_inspect), \
                patch.object(compact, 'docker', side_effect=self.fake_docker), \
                patch.object(compact, 'require_space'), \
                patch.object(compact, 'load_rootfs', side_effect=self.fake_load):
            with self.assertRaisesRegex(RuntimeError, 'CONFIG_MISMATCH'):
                compact.compact(original['Id'], temp_root=self.root)


if __name__ == '__main__':
    unittest.main()

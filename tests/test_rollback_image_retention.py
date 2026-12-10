import importlib.util
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('retention',
    Path(__file__).resolve().parents[1] / 'deploy/offline/retire-rollback-images.py')
retention = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retention)


class RollbackRetentionTests(unittest.TestCase):
    def test_keeps_two_usable_points_and_preserves_backup_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for day in range(1, 6):
                stamp = f'2026120{day}-000000'
                folder = root / f'before-offline-{stamp}'
                folder.mkdir()
                tag = f'liftcontrol-api:before-offline-{stamp}'
                (folder / 'compose.rollback.yaml').write_text(f'services:\n  api:\n    image: {tag}\n  push-worker:\n    image: {tag}\n')
                for file in ('database.dump', 'database.list', 'health.json', 'installed-source.txt'):
                    if day != 5 or file != 'installed-source.txt':
                        (folder / file).write_text('data')

            def docker(args, **options):
                return CompletedProcess(args, int(args[2] == 'inspect' and '20261204' in args[3]))

            with patch.object(retention.subprocess, 'run', side_effect=docker) as run:
                retention.retire(root)
            removed = [call.args[0][3] for call in run.call_args_list if call.args[0][2] == 'rm']
            self.assertEqual(removed, ['liftcontrol-api:before-offline-20261201-000000'])
            self.assertEqual(len(list(root.glob('*/database.dump'))), 5)

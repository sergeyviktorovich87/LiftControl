import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    'check_workers', Path(__file__).resolve().parents[1] / 'deploy/offline/check-workers.py')
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


def container(worker, running=True, restart_count=0):
    return worker, {
        'Running': running, 'Paused': False, 'Restarting': False,
        'StartedAt': 'start', 'ExitCode': 0 if running else 137, 'OOMKilled': False,
    }, 'current-image', restart_count


class WorkerRecoveryTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(folder)
        (self.root / 'updates').mkdir()
        self.enterContext(patch.object(checker, 'ROOT', self.root))
        health = self.enterContext(patch.object(checker, 'urlopen'))
        health.return_value.__enter__.return_value.read.return_value = b'{"status":"ok"}'
        self.enterContext(patch.object(checker.time, 'sleep'))

    def report(self):
        return json.loads((self.root / 'updates' / checker.STATUS_FILE).read_text())

    def test_stopped_worker_recovers_and_optional_services_stay_disabled(self):
        worker = 'inspection-reminder-worker'
        with patch.object(checker, 'output', return_value=worker) as command, \
                patch.object(checker, 'inspect_service',
                             side_effect=[container('api'), container(worker, False),
                                          container(worker), container(worker)]):
            self.assertEqual(checker.check(after_update=False), 0)
        command.assert_any_call(['docker', 'start', worker])
        self.assertEqual(self.report()['workers']['push-worker']['state'], 'disabled')
        self.assertEqual(self.report()['workers'][worker]['state'], 'running')

    def test_missing_worker_is_not_created_with_an_unverified_image(self):
        worker = 'inspection-reminder-worker'
        with patch.object(checker, 'output', side_effect=[worker, 'candidate-image']) as command, \
                patch.object(checker, 'inspect_service', side_effect=[container('api'), None]):
            self.assertEqual(checker.check(after_update=False), 1)
        self.assertEqual(command.call_count, 2)
        self.assertEqual(self.report()['workers'][worker]['state'], 'image_mismatch')

    def test_installer_detects_a_restart_after_initial_start(self):
        worker = 'inspection-reminder-worker'
        with patch.object(checker, 'output', return_value=worker) as command, \
                patch.object(checker, 'inspect_service',
                             side_effect=[container('api'), container(worker),
                                          container(worker, restart_count=1)]):
            self.assertEqual(checker.check(after_update=True), 1)
        self.assertEqual(command.call_count, 1)
        self.assertEqual(self.report()['workers'][worker]['state'], 'restarting')

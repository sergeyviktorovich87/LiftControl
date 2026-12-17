import importlib.util
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location('update_space',
    Path(__file__).resolve().parents[1] / 'deploy/offline/check-update-space.py')
space = importlib.util.module_from_spec(spec)
spec.loader.exec_module(space)


class UpdateSpaceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.media, self.rollback, self.archives = (root / name for name in ('media', 'rollback', 'archives'))
        for folder in (self.media, self.rollback, self.archives):
            folder.mkdir()
        (self.media / 'photo.jpg').write_bytes(b'x' * 100)

    def test_existing_media_and_backups_on_one_disk_share_one_reserve(self):
        budgets = dict((tuple(paths), amount) for paths, amount in
                       space.filesystem_budgets(self.media, self.media, self.rollback, self.archives, 17))
        self.assertEqual(budgets, {(self.rollback, self.archives): space.RESERVE + 251})

    def test_media_relocation_includes_room_for_copy(self):
        destination = self.media.parent / 'destination'
        destination.mkdir()
        [(paths, amount)] = space.filesystem_budgets(self.media, destination, self.rollback, self.archives, 17)
        self.assertIn(destination, paths)
        self.assertEqual(amount, space.RESERVE + 551)

    def test_separate_archive_disk_is_checked_even_if_root_has_room(self):
        original_stat = Path.stat

        def stat(path, **kwargs):
            if path == self.archives:
                return SimpleNamespace(st_dev=-1)
            return original_stat(path, **kwargs)

        def disk_usage(path):
            return SimpleNamespace(free=space.RESERVE + (10 if path == self.archives else 600))

        with patch.object(Path, 'stat', stat), patch.object(space.shutil, 'disk_usage', disk_usage):
            with self.assertRaisesRegex(SystemExit, 'UPDATE_SPACE_LOW.*archives'):
                space.check(self.media, self.media, self.rollback, self.archives, 17)

    def test_installer_checks_before_loading_and_before_stopping(self):
        installer = (Path(__file__).resolve().parents[1] / 'deploy/offline/update-panel.sh').read_text()
        prechecks = [index for index, line in enumerate(installer.splitlines()) if line == 'check_update_space']
        self.assertEqual(len(prechecks), 2)
        load = next(index for index, line in enumerate(installer.splitlines()) if 'python3 "$release_dir/load-release-image.py"' in line)
        stop = next(index for index, line in enumerate(installer.splitlines()) if line.startswith('"${base[@]}" stop api'))
        self.assertTrue(prechecks[0] < load < prechecks[1] < stop)

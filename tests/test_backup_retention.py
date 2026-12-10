import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

spec = importlib.util.spec_from_file_location('backup_media',
    Path(__file__).resolve().parents[1] / 'deploy/offline/backup-media.py')
backup_media = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backup_media)


class BackupRetentionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.backups = root / 'backups'
        self.backups.mkdir()
        media = root / 'media'
        media.mkdir()
        database = root / 'database.dump'
        database.write_bytes(b'example snapshot')
        self.archives = []
        for day in range(1, 10):
            archive = self.backups / f'liftcontrol-2026120{day}-000000.tar.gz'
            backup_media.archive_files(database, media, archive)
            self.archives.append(archive)

    def test_retains_seven_and_ignores_unrelated_files(self):
        unrelated = self.backups / 'manual.tar.gz'
        unrelated.touch()
        backup_media.retire_local_archives(self.backups)
        self.assertEqual(list(filter(Path.exists, self.archives)), self.archives[-7:])
        self.assertTrue(unrelated.exists())

    def test_corrupt_retained_archive_blocks_all_deletions(self):
        self.archives[-2].write_bytes(b'corrupt')
        with self.assertRaises(backup_media.tarfile.TarError):
            backup_media.retire_local_archives(self.backups)
        self.assertTrue(all(path.exists() for path in self.archives))

from pathlib import Path
from types import SimpleNamespace
import re
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "deploy/offline/update-panel.sh"
TEXT = SCRIPT.read_text()
PREFLIGHT = re.search(
    r"<<'UPDATE_SPACE_PREFLIGHT_PY'\n(.*?)\nUPDATE_SPACE_PREFLIGHT_PY\n", TEXT, re.S
).group(1)
NAMESPACE = {"__name__": "update_preflight_test"}
exec(compile(PREFLIGHT, str(SCRIPT), "exec"), NAMESPACE)
GIB = NAMESPACE["GIB"]
check_space = NAMESPACE["check_space"]


class UpdatePreflightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.media = self.root / "media"
        self.media.mkdir()
        (self.media / "attachment").write_bytes(b"x" * 10)
        self.rollback = self.root / "rollback"
        self.archive = self.root / "archive"

    def test_shared_filesystem_budgets_media_and_database_together(self):
        with patch("shutil.disk_usage", return_value=SimpleNamespace(free=GIB + 99)):
            with self.assertRaisesRegex(SystemExit, "UPDATE_SPACE_BEFORE_STOP"):
                check_space(self.media, self.media, self.rollback, self.archive, 20)
        with patch("shutil.disk_usage", return_value=SimpleNamespace(free=GIB + 100)) as usage:
            check_space(self.media, self.media, self.rollback, self.archive, 20)
            usage.assert_called_once()

    def test_media_relocation_retains_larger_reserve(self):
        with patch("shutil.disk_usage", return_value=SimpleNamespace(free=GIB + 139)):
            with self.assertRaisesRegex(SystemExit, "UPDATE_SPACE_BEFORE_STOP"):
                check_space(self.media, self.root / "new-media", self.rollback, self.archive, 20)

    def simulate_filesystems(self, capacities):
        real_stat = Path.stat

        def stat(path, *args, **kwargs):
            if path in capacities:
                return SimpleNamespace(st_dev=capacities[path][0])
            return real_stat(path, *args, **kwargs)

        self.enterContext(patch.object(Path, "stat", stat))
        return self.enterContext(patch(
            "shutil.disk_usage",
            side_effect=lambda path: SimpleNamespace(free=capacities[path][1]),
        ))

    def test_low_space_on_archive_disk_is_not_covered_by_spare_rollback_space(self):
        self.rollback.mkdir()
        self.archive.mkdir()
        usage = self.simulate_filesystems({
            self.rollback: (1, GIB + 500),
            self.archive: (2, GIB + 79),
        })
        with self.assertRaisesRegex(SystemExit, "UPDATE_SPACE_BEFORE_STOP: .*archive:"):
            check_space(self.media, self.media, self.rollback, self.archive, 20)
        self.assertEqual(usage.call_count, 2)

    def test_relocation_with_three_disks_reserves_each_disk_independently(self):
        self.rollback.mkdir()
        self.archive.mkdir()
        destination = self.root / "new-media"
        destination.mkdir()
        usage = self.simulate_filesystems({
            self.rollback: (1, GIB + 20),
            self.archive: (2, GIB + 100),
            destination: (3, GIB + 20),
        })
        check_space(self.media, destination, self.rollback, self.archive, 20)
        self.assertCountEqual([c.args[0] for c in usage.call_args_list],
                              [self.rollback, self.archive, destination])

    def test_install_checks_after_loading_but_before_stopping_or_creating_backup(self):
        prepare = TEXT.index('load-release-image.py" "$release_dir"')
        check = TEXT.index("<<'UPDATE_SPACE_PREFLIGHT_PY'")
        backup = TEXT.index('mkdir -p "$backup"')
        stop = TEXT.index('"${base[@]}" stop api')
        self.assertLess(prepare, check)
        self.assertLess(check, backup)
        self.assertLess(backup, stop)
        self.assertLess(TEXT.index("PREBUILT_IMAGE_REQUIRED:"), TEXT.index("docker build --pull=false"))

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
        self.backup = self.root / "backup"

    def test_shared_filesystem_budgets_media_and_database_together(self):
        with patch("shutil.disk_usage", return_value=SimpleNamespace(free=GIB + 99)):
            with self.assertRaisesRegex(SystemExit, "UPDATE_SPACE_BEFORE_STOP"):
                check_space(self.media, self.media, self.backup, 20)
        with patch("shutil.disk_usage", return_value=SimpleNamespace(free=GIB + 100)) as usage:
            check_space(self.media, self.media, self.backup, 20)
            usage.assert_called_once()

    def test_media_relocation_retains_larger_reserve(self):
        with patch("shutil.disk_usage", return_value=SimpleNamespace(free=GIB + 129)):
            with self.assertRaisesRegex(SystemExit, "UPDATE_SPACE_BEFORE_STOP"):
                check_space(self.media, self.root / "new-media", self.backup, 20)

    def test_separate_filesystems_have_independent_budgets(self):
        real_stat = Path.stat

        def stat(path, *args, **kwargs):
            if path == self.root:
                return SimpleNamespace(st_dev=-1)
            return real_stat(path, *args, **kwargs)

        with patch.object(Path, "stat", stat), patch(
            "shutil.disk_usage",
            side_effect=lambda path: SimpleNamespace(free=GIB + (20 if path == self.media else 80)),
        ) as usage:
            check_space(self.media, self.media, self.backup, 20)
            self.assertEqual(usage.call_count, 2)

    def test_install_checks_after_loading_but_before_stopping_or_creating_backup(self):
        prepare = TEXT.index('load-release-image.py" "$release_dir"')
        check = TEXT.index("<<'UPDATE_SPACE_PREFLIGHT_PY'")
        backup = TEXT.index('mkdir -p "$backup"')
        stop = TEXT.index('"${base[@]}" stop api')
        self.assertLess(prepare, check)
        self.assertLess(check, backup)
        self.assertLess(backup, stop)
        self.assertLess(TEXT.index("PREBUILT_IMAGE_REQUIRED:"), TEXT.index("docker build --pull=false"))

    def test_entrapment_check_precedes_downtime_and_cannot_be_bypassed(self):
        stop = TEXT.index('"${base[@]}" stop api')
        self.assertIn('require_no_open_entrapment\nstopped=1', TEXT[:stop])
        self.assertIn("sys.exit(75 if open_alarm.exists() else 0)", TEXT[:stop])
        self.assertIn("ENTRAPMENT_CHECK_FAILED", TEXT[:stop])

"""The copy whose `taos` was called answers a folder no copy knows; a linked folder still finds its own copy."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOME = Path(__file__).resolve().parents[1]
if str(HOME) not in sys.path:
    sys.path.insert(0, str(HOME))

from taos_core.paths import Paths  # noqa: E402


class CalledCopy(unittest.TestCase):
    def setUp(self):
        self.saved = os.environ.pop("TAOS_HOME", None)

    def tearDown(self):
        if self.saved is not None:
            os.environ["TAOS_HOME"] = self.saved

    def test_a_folder_no_copy_knows_is_answered_by_the_copy_that_was_called(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(Paths.discover(Path(folder)).home.resolve(), HOME)

    def test_a_folder_linked_to_another_copy_still_finds_that_copy(self):
        with tempfile.TemporaryDirectory() as folder:
            other, work = Path(folder) / "other-copy", Path(folder) / "work"
            (other / "taos_core").mkdir(parents=True)
            (other / "taos").write_text("", encoding="utf-8")
            work.mkdir()
            (work / ".taos-link.json").write_text(json.dumps({"taos_home": str(other)}), encoding="utf-8")
            self.assertEqual(Paths.discover(work).home.resolve(), other.resolve())

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_selftest_fixtures_cannot_inherit_the_enclosing_checkout(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            scratch = root / "scratch"
            scratch.mkdir()
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / ".gitignore").write_text("scratch/\n", encoding="utf-8")
            tests = root / "tests"
            tests.mkdir()
            (tests / "test_discovery.py").write_text(
                "import subprocess, tempfile, unittest\n"
                "from pathlib import Path\n"
                "class Discovery(unittest.TestCase):\n"
                "    def test_project_boundary(self):\n"
                "        with tempfile.TemporaryDirectory() as project:\n"
                "            self.assertNotIn(Path.home().resolve(), Path(project).resolve().parents)\n"
                "            git = ['git', '-C', project]\n"
                "            self.assertNotEqual(subprocess.run(git + ['rev-parse', '--git-dir'], capture_output=True).returncode, 0)\n"
                "            subprocess.run(git + ['init', '-q'], check=True)\n"
                "            found = subprocess.check_output(git + ['rev-parse', '--show-toplevel'], text=True).strip()\n"
                "            self.assertEqual(Path(found).resolve(), Path(project).resolve())\n", encoding="utf-8")
            result = subprocess.run([sys.executable, str(HOME / "taos"), "--home", str(root), "selftest"],
                                    env=dict(os.environ, TMPDIR=str(scratch), TEMP=str(scratch), TMP=str(scratch)),
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Ran 1 test", result.stderr)


if __name__ == "__main__":
    unittest.main()

"""`evals/history_returns.py` counts how often a real repository goes back. Here it reads one made for the test."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "evals") not in sys.path:
    sys.path.insert(0, str(REPO / "evals"))

import history_returns  # noqa: E402


@unittest.skipIf(shutil.which("git") is None, "git is not installed")
class TestHistoryReturns(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="taos-history-"))
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
                        GIT_AUTHOR_NAME="A Test", GIT_AUTHOR_EMAIL="test@example.invalid",
                        GIT_COMMITTER_NAME="A Test", GIT_COMMITTER_EMAIL="test@example.invalid")
        self.git("init", "--quiet", "--initial-branch=main")

    def tearDown(self) -> None:
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.tmp)] + list(args), env=self.env, capture_output=True, text=True, check=True).stdout.strip()

    def commit(self, **files: str) -> str:
        for name, text in files.items():
            (self.tmp / name).write_text(text, encoding="utf-8")
        self.git("add", "--", *sorted(files))
        self.git("commit", "--quiet", "-m", "change")
        return self.git("rev-parse", "HEAD")

    def test_a_file_and_a_whole_project_that_go_back_are_counted(self) -> None:
        self.commit(fit="one", notes="first")
        second = self.commit(fit="two")
        self.commit(fit="one")                             # the file is what it was, and so is the whole project
        self.commit(notes="second")
        found = history_returns.committed(str(self.tmp))
        self.assertEqual(found["commits_on_the_main_line"], 4)
        self.assertEqual(found["file_changes"], 5)
        self.assertEqual(found["file_changes_that_restore_an_earlier_content"], 1)
        self.assertEqual(found["commits_with_at_least_one_such_change"], 1)
        self.assertEqual(found["paths_that_ever_went_back"], 1)
        self.assertEqual(found["changes_of_the_path_between_a_content_and_its_return"], {"median": 2, "undone_at_the_next_change": 1})
        self.assertEqual(found["commits_whose_whole_tree_equals_an_earlier_commit"], 1)

        before = history_returns.working_tree(str(self.tmp))
        self.assertEqual(before["moves_to_a_tree_seen_before"], 1)          # the third commit, and nothing else yet
        self.git("checkout", "--quiet", second)                             # an earlier state is checked out
        self.git("checkout", "--quiet", "main")                             # and left again
        after = history_returns.working_tree(str(self.tmp))
        self.assertEqual(after["moves_to_a_tree_seen_before"], 3)
        self.assertEqual(after["by_kind_of_move"], {"checkout": 2, "commit": 1})
        self.assertEqual(history_returns.committed(str(self.tmp)), found)   # committed history shows neither checkout

    def test_a_history_that_never_goes_back_counts_nothing(self) -> None:
        self.commit(fit="one")
        self.commit(fit="two")
        self.commit(fit="three")
        found = history_returns.measure(str(self.tmp))
        self.assertEqual(found["committed_history"]["file_changes_that_restore_an_earlier_content"], 0)
        self.assertEqual(found["committed_history"]["commits_whose_whole_tree_equals_an_earlier_commit"], 0)
        self.assertEqual(found["working_tree"]["moves_to_a_tree_seen_before"], 0)
        self.assertEqual(len(found["limits"]), 3)


if __name__ == "__main__":
    unittest.main()

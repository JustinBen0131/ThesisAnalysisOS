"""A check the runner stopped at its time limit, or could not start, has no outcome: it reads unknown, never fails.

The runner knows when its own timer ended a check and when it never started one, and the record says so. A command
that finishes by itself with exit status 124 or 125 gave its answer, and that is a failure like any other. These
tests ask the ordinary commands what they say in each case, for a check run in the open and for one run in
isolation."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import REPO, cleanup, construct_example, make_home  # noqa: E402

from taos_core import gates  # noqa: E402

SLOW = '"{0}" -c "import time; time.sleep(6)"'.format(sys.executable)
OWN_124 = '"{0}" -c "import sys; print(\'timed out after 1s\'); sys.exit(124)"'.format(sys.executable)
OWN_125 = '"{0}" -c "import sys; print(\'cannot isolate: so it says\'); sys.exit(125)"'.format(sys.executable)
BRIEF = '"{0}" -c "import time; time.sleep(2)"'.format(sys.executable)
QUICK = '"{0}" -c "print(1)"'.format(sys.executable)


class Project(unittest.TestCase):
    def setUp(self):
        self.tmp, self.paths = make_home()
        self.addCleanup(cleanup, self.tmp)

    def project(self, command, isolated=False):
        gate = {"name": "slow", "command": command, "depends_on": ["work"]}
        if isolated:
            gate["isolated"] = isolated
        construct_example(self.tmp, self.paths, gates=[gate])
        self.work = self.tmp / "ws"
        (self.work / "input.txt").write_text("one\n", encoding="utf-8")
        config = json.loads(self.paths.config_file.read_text(encoding="utf-8"))
        config["basis"] = {"domains": {"work": ["input.txt"]}}
        self.paths.config_file.write_text(json.dumps(config, indent=2), encoding="utf-8")
        self.task = self.new_task("Measure the slow thing")

    def new_task(self, title):
        made = self.cli("task", "create", "--agent", "system", "--title", title, "--json")
        self.assertEqual(made.returncode, 0, made.stderr)
        return json.loads(made.stdout)["id"]

    def cli(self, *arguments):
        import subprocess
        return subprocess.run([sys.executable, str(REPO / "taos"), "--home", str(self.paths.home), *arguments],
                              text=True, capture_output=True)

    def run_gate(self, seconds, task=None):
        done = self.cli("gate", "run", "--task", task or self.task, "--agent", "system", "--timeout", str(seconds))
        return done.returncode, done.stdout + done.stderr

    def reading(self, task=None):
        shown = self.cli("gate", "show", "--task", task or self.task)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        line = next(line for line in shown.stdout.splitlines() if " slow " in line + " ")
        return line.split()[0], line

    def receipt(self):
        newest = sorted((self.paths.state / "gates").glob(self.task + "_*.json"))[-1]
        return newest, json.loads(newest.read_text(encoding="utf-8"))

    def as_written_before(self, mark):
        """Take the mark out of the newest receipt and out of any stored copy, as the earlier runner wrote them."""
        path, record = self.receipt()
        del record["results"][0][mark]
        path.write_text(json.dumps(record, indent=2), encoding="utf-8")
        known = self.paths.state / "gate_results.json"
        stored = json.loads(known.read_text(encoding="utf-8"))
        for entry in stored.values():
            self.assertNotIn("tail", entry)             # a stored copy never kept what the run printed
            entry.pop(mark, None)
        known.write_text(json.dumps(stored, indent=2), encoding="utf-8")
        return path, known, stored


class StoppedAtTheTimeLimit(Project):
    def stopped(self, isolated):
        self.project(SLOW, isolated=isolated)
        code, said = self.run_gate(1)
        self.assertEqual(code, 1, said)
        self.assertIn("unknown", said)
        self.assertIn("ran now and did not finish: stopped at its time limit of 1s", said)
        self.assertIn("That is not a failed test.", said)
        self.assertNotIn("ran now and failed", said)
        self.assertNotIn("did not pass", said)
        _, record = self.receipt()
        result = record["results"][0]
        self.assertEqual(result["unfinished"], "time limit of 1s")
        self.assertEqual(result["exit"], 124)
        self.assertFalse(record["ok"])
        state, line = self.reading()
        self.assertEqual(state, "unknown", line)
        self.assertIn("stopped at its time limit of 1s before it finished, so it has no outcome", line)
        why = self.cli("why", self.task).stdout
        self.assertIn("time limit of 1s", why)
        self.assertNotIn("exit 124", why)
        return said, result

    def test_in_the_open_it_reads_unknown_through_run_show_and_why(self):
        self.stopped(isolated=False)

    def test_in_isolation_it_reads_unknown_and_is_not_told_a_file_was_missing(self):
        said, result = self.stopped(isolated=True)
        self.assertTrue(result["isolated"])
        self.assertNotIn("A file it could not find", said)
        self.assertNotIn("A file it could not find", result["tail"])

    def test_a_later_change_to_what_it_reads_does_not_turn_no_outcome_into_stale(self):
        self.project(SLOW)
        self.run_gate(1)
        (self.work / "input.txt").write_text("two\n", encoding="utf-8")
        state, line = self.reading()
        self.assertEqual(state, "unknown", line)
        self.assertIn("so it has no outcome", line)

    def test_the_task_cannot_be_closed_on_it(self):
        self.project(SLOW)
        self.run_gate(1)
        closed = self.cli("task", "transition", self.task, "--agent", "system", "--to", "done", "--reason", "measured")
        self.assertEqual(closed.returncode, 1, closed.stdout + closed.stderr)
        self.assertIn("cannot move to done: slow is unknown (its last run was stopped at its time limit of 1s",
                      closed.stdout + closed.stderr)


class WhatIsReused(Project):
    def test_an_unfinished_run_answers_for_no_other_task(self):
        self.project(SLOW)
        self.run_gate(1)
        other = self.new_task("Ask the same check of the same files")
        state, line = self.reading(other)
        self.assertEqual(state, "unknown", line)
        self.assertIn("never run for this task", line)
        known = self.paths.state / "gate_results.json"      # where a result is kept for any task that asks the same
        self.assertEqual(json.loads(known.read_text(encoding="utf-8")), {})

    def test_given_longer_it_runs_again_and_its_pass_is_then_reused(self):
        self.project(BRIEF)
        self.assertEqual(self.run_gate(1)[0], 1)
        self.assertEqual(self.reading()[0], "unknown")
        code, said = self.run_gate(30)
        self.assertEqual(code, 0, said)
        self.assertIn("ran now and passed", said)
        self.assertEqual(self.reading()[0], "holds")
        code, said = self.run_gate(30)
        self.assertEqual(code, 0, said)
        self.assertIn("not run again", said)


class WhatWasAlreadyEstablished(Project):
    """A run that did not finish adds nothing and takes nothing away: what these exact files were shown to do stands."""

    def test_a_failure_on_these_files_is_not_erased_by_a_rerun_that_did_not_finish(self):
        flag = self.tmp / "now_slow"            # outside the workspace: the files the check is filed under stay the same
        self.project('"{0}" -c "import os, sys, time; time.sleep(6) if os.path.exists(\'../now_slow\') else sys.exit(1)"'.format(
            sys.executable))
        code, said = self.run_gate(30)
        self.assertEqual(code, 1, said)
        self.assertIn("ran now and failed (exit 1)", said)
        _, record = self.receipt()
        self.assertFalse({"finished", "unfinished"} & set(record["results"][0]))    # any other exit is recorded as before
        flag.write_text("", encoding="utf-8")
        code, said = self.run_gate(1)
        self.assertEqual(code, 1, said)
        self.assertIn("ran now and did not finish", said)
        state, line = self.reading()
        self.assertEqual(state, "fails", line)
        self.assertIn("exit 1 on the files as they are now", line)

    def test_a_pass_on_these_files_is_not_erased_by_a_forced_rerun_that_did_not_finish(self):
        self.project(BRIEF)
        self.assertEqual(self.run_gate(30)[0], 0)
        forced = self.cli("gate", "run", "--task", self.task, "--agent", "system", "--timeout", "1", "--force")
        self.assertEqual(forced.returncode, 1, forced.stdout + forced.stderr)
        self.assertIn("ran now and did not finish", forced.stdout)
        state, line = self.reading()
        self.assertEqual(state, "holds", line)
        self.assertIn("nothing it tested has changed", line)


class WhatStaysAFailure(Project):
    def test_a_command_that_finishes_with_124_by_itself_failed(self):
        self.project(OWN_124)
        code, said = self.run_gate(30)
        self.assertEqual(code, 1, said)
        self.assertIn("ran now and failed (exit 124)", said)
        _, record = self.receipt()
        self.assertNotIn("unfinished", record["results"][0])
        self.assertIs(record["results"][0].get("finished"), True)       # the record says the command gave this answer
        state, line = self.reading()
        self.assertEqual(state, "fails", line)
        self.assertIn("exit 124", line)
        state, line = self.reading(self.new_task("Ask the same check of the same files"))
        self.assertEqual(state, "fails", line)                          # and its stored copy says so to any task
        self.assertIn("exit 124 on the files as they are now", line)


class WhatAnOlderRecordCannotSay(Project):
    """Before the runner recorded how a run ended, a stopped check and a command's own 124 were written alike.

    Such a record cannot say which it was. It reads unknown, with that reason, and it is never rewritten."""

    UNTOLD = "which it was cannot be reconstructed, so it has no outcome; run it again"

    def test_an_older_receipt_reads_unknown_and_is_left_as_it_was_written(self):
        self.project(SLOW)
        self.run_gate(1)
        path, _, _ = self.as_written_before("unfinished")
        before = path.read_bytes()
        state, line = self.reading()
        self.assertEqual(state, "unknown", line)
        self.assertIn("recorded with exit status 124 before the runner said whether a check had finished", line)
        self.assertIn(self.UNTOLD, line)
        self.assertIn(self.UNTOLD, " ".join(self.cli("why", self.task).stdout.split()))
        closed = self.cli("task", "transition", self.task, "--agent", "system", "--to", "done", "--reason", "measured")
        self.assertEqual(closed.returncode, 1, closed.stdout + closed.stderr)
        self.assertEqual(path.read_bytes(), before)     # read differently, never rewritten
        self.assertEqual(json.loads(before.decode("utf-8"))["results"][0]["exit"], 124)

    def test_an_older_stored_copy_is_no_failure_for_a_task_that_never_ran_the_check(self):
        self.project(OWN_124)
        self.run_gate(30)
        _, known, stored = self.as_written_before("finished")
        self.assertEqual([entry["exit"] for entry in stored.values()], [124])
        before = known.read_bytes()
        state, line = self.reading(self.new_task("Ask the same check of the same files"))
        self.assertEqual(state, "unknown", line)        # it used to read: fails, exit 124 on the files as they are now
        self.assertIn(self.UNTOLD, line)
        state, line = self.reading()
        self.assertEqual(state, "unknown", line)
        self.assertIn(self.UNTOLD, line)
        self.assertEqual(known.read_bytes(), before)

    def test_a_run_stopped_now_says_so_over_an_older_stored_copy(self):
        flag = self.tmp / "now_slow"
        self.project('"{0}" -c "import os, sys, time; time.sleep(6) if os.path.exists(\'../now_slow\') else sys.exit(124)"'.format(
            sys.executable))
        self.run_gate(30)
        _, known, _ = self.as_written_before("finished")
        before = known.read_bytes()
        flag.write_text("", encoding="utf-8")
        self.assertEqual(self.run_gate(1)[0], 1)
        state, line = self.reading()
        self.assertEqual(state, "unknown", line)
        self.assertIn("stopped at its time limit of 1s before it finished", line)
        self.assertEqual(json.loads(known.read_text(encoding="utf-8")), json.loads(before.decode("utf-8")))

    def test_run_again_to_the_end_it_is_read_by_what_it_then_did(self):
        self.project(OWN_124)
        self.run_gate(30)
        self.as_written_before("finished")
        self.assertEqual(self.reading()[0], "unknown")
        code, said = self.run_gate(30)
        self.assertEqual(code, 1, said)
        self.assertIn("ran now and failed (exit 124)", said)
        state, line = self.reading()
        self.assertEqual(state, "fails", line)
        self.assertIn("exit 124 on the files as they are now", line)


class NeverStarted(Project):
    """An isolated check the runner could not start tested nothing. The record keeps the number and gives the reason."""

    def refused(self):
        """Ask for a strictly isolated check as on a machine with no way to close the network: nothing is started."""
        self.project(QUICK, isolated="strict")
        said = io.StringIO()
        asked = argparse.Namespace(task=self.task, agent="system", workspace=None, timeout=30, force=False)
        with patch.object(gates, "closes", return_value=False), patch.object(gates, "_execute") as started, \
                contextlib.redirect_stdout(said):
            code = gates._cmd_run(asked, self.paths)
        started.assert_not_called()
        return code, said.getvalue()

    def test_it_reads_unknown_with_the_reason_and_answers_for_nobody(self):
        code, said = self.refused()
        self.assertEqual(code, 1, said)                             # nothing passed, so the run is still not a pass
        self.assertIn("not started: cannot isolate strictly: this machine has no way to close the network", said)
        self.assertIn("1 of 1 checks could not be started: slow. That is not a failed test.", said)
        self.assertNotIn("ran now and failed", said)
        self.assertNotIn("did not pass", said)
        _, record = self.receipt()
        result = record["results"][0]
        self.assertEqual(result["exit"], 125)                       # the number stays as the runner wrote it
        self.assertEqual(result["not_started"], result["tail"])     # and the reason is beside it, in words
        self.assertTrue(result["not_started"].startswith("cannot isolate strictly"), result["not_started"])
        self.assertNotIn("finished", result)
        self.assertFalse(record["ok"])
        state, line = self.reading()
        self.assertEqual(state, "unknown", line)
        self.assertIn("its last run never started the command (cannot isolate strictly", line)
        self.assertIn("so it has no outcome", line)
        self.assertIn("never started the command", " ".join(self.cli("why", self.task).stdout.split()))
        self.assertEqual(json.loads((self.paths.state / "gate_results.json").read_text(encoding="utf-8")), {})
        state, line = self.reading(self.new_task("Ask the same check of the same files"))
        self.assertEqual(state, "unknown", line)
        self.assertIn("never run for this task", line)

    def test_the_task_still_cannot_be_closed_on_it(self):
        self.refused()
        closed = self.cli("task", "transition", self.task, "--agent", "system", "--to", "done", "--reason", "measured")
        self.assertEqual(closed.returncode, 1, closed.stdout + closed.stderr)
        self.assertIn("cannot move to done: slow is unknown (its last run never started the command",
                      closed.stdout + closed.stderr)

    def test_a_pass_on_these_files_is_not_erased_by_a_rerun_that_could_not_start(self):
        self.project(QUICK, isolated=True)
        self.assertEqual(self.run_gate(30)[0], 0)
        cause = gates._Refused("cannot isolate: an input changed while preparing the check: input.txt")
        with patch.object(gates, "_isolated", return_value=(gates.REFUSED_EXIT, cause, [])):
            record = gates.run(self.paths, task_id=self.task, agent="system", force=True)
        self.assertFalse(record["ok"])
        self.assertEqual(record["results"][0]["not_started"], str(cause))
        state, line = self.reading()
        self.assertEqual(state, "holds", line)
        self.assertIn("nothing it tested has changed", line)


class WhatStaysAFailureOf125(Project):
    def own(self, isolated):
        self.project(OWN_125, isolated=isolated)
        code, said = self.run_gate(30)
        self.assertEqual(code, 1, said)
        self.assertIn("ran now and failed (exit 125)", said)
        _, record = self.receipt()
        result = record["results"][0]
        self.assertIs(result.get("finished"), True)                 # the command's own answer, whatever it printed
        self.assertNotIn("not_started", result)
        state, line = self.reading()
        self.assertEqual(state, "fails", line)
        self.assertIn("exit 125 on the files as they are now", line)

    def test_a_command_that_ends_with_125_by_itself_in_isolation_failed(self):
        self.own(isolated=True)
        state, line = self.reading(self.new_task("Ask the same check of the same files"))
        self.assertEqual(state, "fails", line)

    def test_a_command_that_ends_with_125_by_itself_in_the_open_failed(self):
        self.own(isolated=False)

    def test_an_older_isolated_125_cannot_say_which_it_was_and_reads_unknown(self):
        self.own(isolated=True)
        path, known, _ = self.as_written_before("finished")
        before = path.read_bytes(), known.read_bytes()
        told = ("recorded with exit status 125 before the runner said whether a check had finished or never been "
                "started; which it was cannot be reconstructed, so it has no outcome; run it again")
        state, line = self.reading()
        self.assertEqual(state, "unknown", line)
        self.assertIn(told, line)
        state, line = self.reading(self.new_task("Ask the same check of the same files"))
        self.assertEqual(state, "unknown", line)                    # it used to read: fails, for a task that ran nothing
        self.assertIn(told, line)
        self.assertEqual((path.read_bytes(), known.read_bytes()), before)

    def test_an_older_125_from_a_check_run_in_the_open_still_failed(self):
        self.own(isolated=False)
        self.as_written_before("finished")          # the runner never wrote 125 for a check run in the open
        state, line = self.reading()
        self.assertEqual(state, "fails", line)
        self.assertIn("exit 125 on the files as they are now", line)


if __name__ == "__main__":
    unittest.main()

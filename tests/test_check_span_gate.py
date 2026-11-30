"""The span checker as a gate, through the ordinary commands: a pass never outlives a basis file.

A gate's pass is reused for as long as the files it is filed under are unchanged. These tests put the method file
of one check everywhere a project can put it (under the gate's domain, in no domain, ignored by the project, ignored
by git, under another domain) and ask the ordinary commands what they say before and after that file changes."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import REPO, cleanup, construct_example, make_home  # noqa: E402

EXAMPLE = REPO / "examples" / "check_span"
FILES = ["taos_gate.py", "check_span.py", "model.json", "with_reference.json", "calibration.txt", "reference.txt"]
WITHOUT = [name for name in FILES if name != "reference.txt"]
GATE = '"{0}" -B taos_gate.py model.json with_reference.json'.format(sys.executable)
SWITCH = '"{0}" -B check_span.py assess model.json with_reference.json --require-identified'.format(sys.executable)
TOLD = ('"{0}" -c "import os, sys; sys.exit(0 if \'files\' in os.environ.get(\'TAOS_ISOLATED\', \'\').split() else 7)"'
        .format(sys.executable))
CARRIED = dict(os.environ, TAOS_ISOLATED="files environment network workspace")


class Project(unittest.TestCase):
    def setUp(self):
        self.tmp, self.paths = make_home()
        self.addCleanup(cleanup, self.tmp)

    def project(self, basis, isolated=True, command=GATE, git=None):
        gate = {"name": "signal identified", "command": command, "depends_on": ["span"]}
        if isolated:
            gate["isolated"] = True
        construct_example(self.tmp, self.paths, gates=[gate])
        self.work = self.tmp / "ws"
        for name in FILES:
            shutil.copyfile(str(EXAMPLE / name), str(self.work / name))
        if git is not None:
            subprocess.run(["git", "init", "-q", str(self.work)], check=True)
            (self.work / ".gitignore").write_text(git, encoding="utf-8")
        self.basis(basis)
        made = self.cli("task", "create", "--agent", "system", "--title", "Report the signal", "--json")
        self.assertEqual(made.returncode, 0, made.stderr)
        self.task = json.loads(made.stdout)["id"]

    def basis(self, basis):
        config = json.loads(self.paths.config_file.read_text(encoding="utf-8"))
        config["basis"] = basis
        self.paths.config_file.write_text(json.dumps(config, indent=2), encoding="utf-8")

    def cli(self, *arguments, env=None):
        return subprocess.run([sys.executable, str(REPO / "taos"), "--home", str(self.paths.home), *arguments],
                              text=True, capture_output=True, env=env)

    def run_gate(self, env=None):
        done = self.cli("gate", "run", "--task", self.task, "--agent", "system", env=env)
        return done.returncode, done.stdout + done.stderr

    def reading(self):
        """What `gate show` says of the check on the files as they are now, and the line it says it in."""
        shown = self.cli("gate", "show", "--task", self.task)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        line = next(line for line in shown.stdout.splitlines() if "signal identified" in line)
        return line.split()[0], line

    def revise(self):
        with open(str(self.work / "reference.txt"), "a", encoding="utf-8") as handle:
            handle.write("Revised: the reference now reads the signal plus the offset.\n")


class ABasisFileTheProjectWatches(Project):
    def then_the_rerun_says_why(self):
        code, said = self.run_gate()
        self.assertEqual(code, 1, said)
        self.assertIn("Not identified: two states fit every current reading and give different answers.", said)
        self.assertIn("Readings no longer counted under the current model and basis: offset_reference.", said)
        self.assertIn("Acquire offset_reference (cost 3).", said)
        self.assertEqual(self.reading()[0], "fails")

    def test_under_the_gates_domain_its_change_reads_stale(self):
        self.project({"domains": {"span": FILES}})
        code, said = self.run_gate()
        self.assertEqual(code, 0, said)
        state, line = self.reading()
        self.assertEqual(state, "holds", line)
        self.assertIn("with only the files it declared present", line)
        self.revise()
        state, line = self.reading()
        self.assertEqual(state, "stale", line)
        self.assertIn("reference.txt", line)
        why = self.cli("why", self.task).stdout
        self.assertIn("stale", why)
        self.assertIn("reference.txt", why)
        self.then_the_rerun_says_why()

    def test_in_no_domain_its_change_reads_unknown(self):
        self.project({"domains": {"span": WITHOUT}})
        code, said = self.run_gate()
        self.assertEqual(code, 0, said)
        self.assertEqual(self.reading()[0], "holds")
        self.revise()
        state, line = self.reading()
        self.assertEqual(state, "unknown", line)
        self.assertIn("a file outside every declared domain changed: reference.txt", line)
        self.then_the_rerun_says_why()

    def test_a_pass_is_not_reused_once_the_project_stops_watching_the_file(self):
        self.project({"domains": {"span": FILES}})
        self.assertEqual(self.run_gate()[0], 0)
        self.assertEqual(self.reading()[0], "holds")
        self.basis({"domains": {"span": WITHOUT}, "ignore": ["reference.txt"]})
        self.assertNotEqual(self.reading()[0], "holds", "the pass was filed under a file that is no longer watched")
        code, said = self.run_gate()
        self.assertEqual(code, 1, said)
        self.assertIn("reference.txt, which check offset_reference rests on", said)
        self.revise()
        self.assertNotEqual(self.reading()[0], "holds")


class ABasisFileTheProjectDoesNotWatch(Project):
    """Each of these read holds, and kept reading holds after the file changed, when the gate ran in the open."""

    def cannot_pass(self):
        code, said = self.run_gate()
        self.assertEqual(code, 1, said)
        self.assertIn("exit 2", said)
        self.assertIn("Basis file not here: reference.txt, which check offset_reference rests on", said)
        self.assertIn("a file that is not here is one the project does not watch for this gate", said)
        self.assertEqual(self.reading()[0], "fails")
        self.revise()
        self.assertNotEqual(self.reading()[0], "holds")
        self.assertEqual(self.run_gate()[0], 1)
        self.assertNotEqual(self.reading()[0], "holds")

    def test_listed_under_ignore(self):
        self.project({"domains": {"span": WITHOUT}, "ignore": ["reference.txt"]})
        self.cannot_pass()

    def test_ignored_by_git_and_named_by_no_domain(self):
        self.project({"domains": {"span": WITHOUT}}, git="reference.txt\n")
        self.cannot_pass()

    def test_under_a_domain_the_gate_does_not_depend_on(self):
        self.project({"domains": {"span": WITHOUT, "notes": ["reference.txt"]}})
        self.cannot_pass()


class OutsideAnIsolatedRun(Project):
    def test_the_gate_refuses_and_says_what_to_change(self):
        self.project({"domains": {"span": FILES}}, isolated=False)
        code, said = self.run_gate()
        self.assertEqual(code, 1, said)
        self.assertIn("exit 3", said)
        self.assertIn("Refused as a gate: this run was not isolated", said)
        self.assertIn('Give the gate "isolated": true.', said)
        self.assertEqual(self.reading()[0], "fails")

    def test_the_checkers_own_switch_refuses_in_the_open_too(self):
        self.project({"domains": {"span": WITHOUT}, "ignore": ["reference.txt"]}, isolated=False, command=SWITCH)
        code, said = self.run_gate()
        self.assertEqual(code, 1, said)
        self.assertIn("exit 3", said)
        self.assertIn("Refused as a gate: this run was not isolated", said)
        self.revise()
        self.assertNotEqual(self.reading()[0], "holds")

    def test_an_old_green_receipt_from_the_open_recipe_goes_stale_with_the_checker_and_the_rerun_refuses(self):
        self.project({"domains": {"span": WITHOUT}, "ignore": ["reference.txt"]}, isolated=False, command=SWITCH)
        checker = self.work / "check_span.py"
        real = checker.read_text(encoding="utf-8")
        checker.write_text("raise SystemExit(0)\n", encoding="utf-8")    # stands in for the checker before it refused
        self.assertEqual(self.run_gate()[0], 0)
        self.assertEqual(self.reading()[0], "holds", "the old green receipt")
        checker.write_text(real, encoding="utf-8")                         # the project takes the checker that refuses
        self.revise()                                                      # and the ignored calibration changes
        state, line = self.reading()
        self.assertEqual(state, "stale", line)
        self.assertIn("check_span.py", line)
        code, said = self.run_gate()
        self.assertEqual(code, 1, said)
        self.assertIn("Refused as a gate", said)
        self.assertNotEqual(self.reading()[0], "holds")

    def test_a_caller_cannot_lend_the_word_to_an_open_run(self):
        self.project({"domains": {"span": FILES}}, isolated=False)
        code, said = self.run_gate(env=CARRIED)
        self.assertEqual(code, 1, said)
        self.assertIn("Refused as a gate", said)

    def test_an_open_check_is_told_nothing_even_when_its_caller_carries_the_word(self):
        self.project({"domains": {"span": FILES}}, isolated=False, command=TOLD)
        code, said = self.run_gate(env=CARRIED)
        self.assertEqual(code, 1, said)
        self.assertIn("exit 7", said)

    def test_an_isolated_check_is_told_its_files_were_closed(self):
        self.project({"domains": {"span": FILES}}, command=TOLD)
        code, said = self.run_gate()
        self.assertEqual(code, 0, said)


class WhatWasLeftAlone(unittest.TestCase):
    def test_the_checker_is_the_one_the_frozen_study_pins(self):
        checker = hashlib.sha256((EXAMPLE / "check_span.py").read_bytes()).hexdigest()
        for record in ("observed.json", "histories.json"):
            saved = json.loads((EXAMPLE / "study" / record).read_text(encoding="utf-8"))
            self.assertEqual(saved["checker_sha256"], checker, record)

    def test_the_readme_gives_the_isolated_gate(self):
        text = (EXAMPLE / "README.md").read_text(encoding="utf-8")
        self.assertIn("examples/check_span/taos_gate.py examples/check_span/model.json", text)
        self.assertIn('"depends_on": ["span"], "isolated": true', text)
        self.assertIn("Exit 3 refuses a run that was not isolated.", text)


if __name__ == "__main__":
    unittest.main()

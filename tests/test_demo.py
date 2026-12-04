"""The demo is the first thing a reader runs, so it is tested like anything else."""

from __future__ import annotations

import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from helpers import REPO

from taos_core import demo, opener, page
from taos_core.util import TaosError

EXAMPLE = REPO / "examples" / "measurement"
IDEAS = ["standing", "reuse", "instructions", "acceptance", "reminder", "isolation"]


def played(**how) -> str:
    out = io.StringIO()
    with mock.patch.object(demo, "launcher", return_value="./taos"):   # as a reader who typed ./taos sees it
        assert demo.run(out=out, **how) == 0
    return out.getvalue()


class Terminal(io.StringIO):
    """A stream with a person at it."""

    def isatty(self) -> bool:
        return True


def screen(written: str) -> str:
    """What a terminal is left showing after this was written to it: the words in their places, without shades."""
    written = re.sub(r"\x1b\]8;;[^\x1b]*\x1b\\|\x1b\[\?\d+[hl]|\x1b\[[\d;]*m", "", written)   # links, modes and shades move nothing
    rows, down, along = [[]], 0, 0                                              # type: ignore[var-annotated]
    for piece in re.findall(r"\x1b\[\d*[AK]|[\s\S]", written):
        if piece == "\n":
            down, along = down + 1, 0
            if down == len(rows):
                rows.append([])
        elif piece == "\r":
            along = 0
        elif len(piece) > 1 and piece.endswith("A"):                            # up this many rows
            down -= int(piece[2:-1] or 1)
        elif len(piece) > 1:                                                    # clear from here to the end of the row
            del rows[down][along:]
        else:
            rows[down][along:along + 1] = [piece]
            along += 1
    return "\n".join("".join(row) for row in rows)


class TestDemo(unittest.TestCase):
    def test_it_runs_from_a_clean_copy_and_shows_each_idea_with_real_output(self) -> None:
        text = played(full=True)
        for phrase in (
            "g = 9.82 +/- 0.02 m/s^2 from 6 swings",                            # the number the task closes on
            "stale    check fit: analysis changed: data/swings.csv",            # the file that changed is named
            "g = 9.75 +/- 0.02 m/s^2 from 6 swings",                            # and the flag was right: g moved
            "not run again: nothing it tested has changed",                     # asked by two tasks, executed once
            "\"Use the tape-measured lengths\"",                                # what governed on the earlier date
            "\"Use the laser-measured lengths\"",                               # and on the later one
            "stale    acceptance:",                                             # a person's acceptance is of one version
            "told:      \"Quote g with its uncertainty, never alone\"",         # delivered to the next agent
            "0 repeated, 0 followed, 1 not judged, of 1 times shown",           # shown is not repeated
            "fails    style        ran now and failed (exit 2)",                # it read a file it did not declare
            "A file it could not find is one it did not declare.",              # and the answer says so
            "holds    style        ran now and passed (exit 0)",                # declared, the same check passes
        ):
            self.assertIn(phrase, text)
        self.assertEqual(text.count("PEN-1 stands as recorded."), 2)            # the style edit left the result standing
        self.assertEqual([line[:2] for line in text.splitlines() if re.match(r"\d\. ", line)],
                         ["{0}.".format(number) for number in range(1, 7)])     # six ideas, in order

    def test_a_terminal_gets_one_screen_led_by_the_answers_the_record_gave(self) -> None:
        lines = played(full=False).splitlines()
        self.assertLessEqual(len(lines), 36)                                    # it fits a 40-row window
        self.assertLessEqual(max(len(line) for line in lines), 80)
        for answer, about in (("holds", "the plot style is edited"), ("stale", "one swing is measured again"),
                              ("holds", "not run twice"), ("stale", "the acceptance was of the old version"),
                              ("fails", "declared only the analysis"), ("holds", "the same check passes")):
            self.assertTrue(any(line.split()[0] == answer and about in line for line in lines if line.strip()), about)
        shaded = played(full=False, color=True)
        self.assertIn("\x1b[33mstale", shaded)                                  # the answer is shaded, the words are not
        timed = re.compile(r"\d+\.\d s")
        self.assertEqual(timed.sub("", re.sub(r"\x1b\[\d+m", "", shaded)), timed.sub("", "\n".join(lines) + "\n"))
        readme = (REPO / "README.md").read_text(encoding="utf-8")                # and the front page shows this page
        for line in lines:
            self.assertIn(timed.split(line)[0].rstrip(), readme)

    def test_the_opener_draws_the_name_in_a_box_and_falls_back_to_plain_letters(self) -> None:
        lines = played(full=False).splitlines()
        self.assertEqual([len(line) for line in lines[:5]], [80] * 5)           # a box, closed on every side
        self.assertEqual((lines[0][0], lines[0][-1], lines[4][0], lines[4][-1]), ("┌", "┐", "└", "┘"))
        self.assertEqual([line[3:18] for line in lines[1:4]], list(page.MARK))  # the mark, three rows high
        self.assertIn("holds, stale, fails or unknown", lines[3])               # beside the four answers it stands for
        shaded = played(full=False, color=True).splitlines()[1]
        self.assertEqual(re.findall(r"\x1b\[(\d+)m[╺┏]", shaded), ["32", "33", "31", "2"])   # one shade for each letter
        narrow = played(full=False, width=60).splitlines()                      # a narrow window gets it without the box
        self.assertEqual((narrow[0], max(len(line) for line in narrow) <= 60), (page.MARK[0], True))
        plain = io.TextIOWrapper(io.BytesIO(), encoding="ascii")                # a stream that cannot draw the box
        self.assertEqual(demo.run(out=plain, full=False), 0)
        plain.flush()
        self.assertIn("|  [+] [~] [x] [?]", plain.buffer.getvalue().decode("ascii"))

    def test_at_a_terminal_the_page_arrives_and_what_is_left_is_the_page_a_pipe_gets(self) -> None:
        class FrameClock:
            elapsed = 0.0

            def monotonic(self):
                return self.elapsed

            def sleep(self, seconds):
                self.elapsed += seconds

        timed, out = re.compile(r"\d+\.\d s"), Terminal()
        quiet = {name: value for name, value in os.environ.items() if name not in ("NO_COLOR", "FORCE_COLOR", "CI", "TAOS_MOTION")}
        with mock.patch.dict(os.environ, dict(quiet, TERM="xterm-256color"), clear=True), \
                mock.patch.object(page, "moves", return_value=True), mock.patch.object(page, "MOTION_S", 0.2), \
                mock.patch.object(page, "time", FrameClock()), \
                mock.patch.object(demo, "launcher", return_value="./taos"):
            self.assertEqual(demo.run(out=out, full=False, width=80), 0)
        written = out.getvalue()
        self.assertEqual(timed.sub("", screen(written)), timed.sub("", played(full=False, width=80, color=False)))
        self.assertGreater(written.count("\x1b[5A"), 2)                         # the box was redrawn in place
        for verdict in ("The saved fit passed.", "Recheck the saved fit.", "The fit passed on the revised timing."):
            self.assertIn(verdict, written)
        self.assertIn("$ python3 analysis/fit.py", written)                     # a command was shown while it ran
        self.assertNotIn("$ python3", screen(written))                          # and taken away when it had answered
        self.assertLess(written.rfind("\x1b[?25l"), written.rfind("\x1b[?25h"))  # the cursor was put away and given back
        self.assertIn("\x1b]8;;https://" + page.HOME, written)                  # at a terminal the address is a link

    def test_terminal_replay_shows_the_changed_reading_and_the_recheck_in_five_rows(self) -> None:
        plain = lambda style, word: word
        saved, stale, checked = [opener.frame(at, plain) for at in (0.1, 0.5, 0.85)]
        for frame, state, timing, gravity in ((saved, "holds", "2.19 s", "9.82"), (stale, "stale", "2.19 → 2.21 s", "9.82"),
                                               (checked, "holds", "2.21 s", "9.75")):
            self.assertIn("Pendulum replay", frame[0])
            self.assertIn(timing, frame[2])
            self.assertIn(gravity + " ± 0.02 m/s²", frame[2])
            self.assertIn(state, frame[3])
        for i in range(100):
            self.assertEqual([len(row) for row in opener.frame(i / 100, plain)], [80] * 5)
        self.assertNotEqual(saved[2][1:18], opener.frame(0.2, plain)[2][1:18])
        piped = played(full=False, color=True)
        self.assertNotIn("Pendulum replay", piped)
        self.assertEqual((piped.count("\x1b[?"), piped.count("\x1b]8")), (0, 0))
        with mock.patch.dict(os.environ, {"TAOS_MOTION": "0"}):
            self.assertFalse(page.moves(Terminal()))

    def test_the_same_run_is_a_record_a_program_can_read(self) -> None:
        record = json.loads(played(as_json=True))
        self.assertEqual(record["schema"], "TAOS_DEMO_V1")
        self.assertEqual([moment["id"] for moment in record["moments"]], IDEAS)
        runs = [step for moment in record["moments"] for step in moment["steps"] if step["kind"] == "run"]
        named = {step["id"]: step for step in runs if "id" in step}
        self.assertEqual([named[name]["answer"] for name in ("baseline", "style-only", "timing-edited")],
                         ["holds", "holds", "stale"])
        fits = [step["measured"] for step in runs if "measured" in step]
        self.assertEqual([(fit["g"], fit["standard_error"], fit["swings"]) for fit in fits], [(9.82, 0.02, 6), (9.75, 0.02, 6)])
        self.assertEqual([fit["rows"][-1] for fit in fits],
                         [{"length_m": 1.2, "period_s": 2.19}, {"length_m": 1.2, "period_s": 2.21}])
        self.assertEqual((record["commands"], record["checked"]), (len(runs), sum(len(step["expected"]) for step in runs)))
        for step in runs:                                                       # nothing is expected that was not printed
            for words in step["expected"]:
                self.assertIn(words, "\n".join(step["printed"]))

    def test_it_stops_when_the_record_answers_differently(self) -> None:
        script = demo.script

        def hoping_for_another_number(paths, work):
            moments = script(paths, work)
            moments[0].steps[0] = demo.ask("python3", "analysis/fit.py", expect=("g = 9.81",))
            return moments

        with mock.patch.object(demo, "script", hoping_for_another_number), self.assertRaises(TaosError) as stopped:
            played()
        self.assertIn("was expected to answer 'g = 9.81'", str(stopped.exception))
        self.assertIn("g = 9.82 +/- 0.02 m/s^2 from 6 swings", str(stopped.exception))

    def test_the_example_measurement_gives_the_number_the_demo_quotes(self) -> None:
        fit = subprocess.run([sys.executable, str(EXAMPLE / "analysis" / "fit.py")], capture_output=True, text=True)
        self.assertEqual(fit.stdout.strip(), "g = 9.82 +/- 0.02 m/s^2 from 6 swings")
        check = subprocess.run([sys.executable, str(EXAMPLE / "analysis" / "check.py")], capture_output=True, text=True)
        self.assertEqual(check.returncode, 0)

    def test_kept_it_ends_with_lines_a_reader_can_paste_and_each_shows_what_it_says(self) -> None:
        text = played(keep=True, width=80, color=False)
        printed = [line[2:] for line in text.split("\n\n")[-1].splitlines()]    # the block the reader is told to paste
        kept = Path(shlex.split(printed[0])[1])
        self.addCleanup(shutil.rmtree, str(kept.parent), ignore_errors=True)
        self.assertEqual((printed[0].split()[0], printed[1:]), ("cd", [command for command, _ in demo.BY_HAND]),
                         "bare lines: pasting one, or all of them, runs exactly what is shown")
        said = []
        for command in printed[1:]:                                             # each line as printed, through a shell
            self.assertLessEqual(len(command) + 2, 80, "a line to paste fits the screen")
            done = subprocess.run(command, shell=True, cwd=str(kept), capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            said.append(done.stdout + done.stderr)
        fit = [re.search(r"^\s+(\w+)\s+fit\s", output, re.M) for output in said]      # the answer leads the row
        self.assertEqual((fit[0].group(1), fit[2].group(1)), ("holds", "stale"), "one swing by hand turns the fit stale")
        self.assertRegex(said[3], r"holds\s+fit\s+ran now and passed", "run by hand, the fit passes again")
        self.assertEqual(subprocess.run("../os/taos gate show --task PEN-2", shell=True, cwd=str(kept), capture_output=True,
                                        text=True).stdout.count("holds"), 2, "run again, both checks hold on the new data")
        self.assertIn("PEN-1 does not stand as recorded", said[4])


PARTS = ["question", "contract", "evidence", "verification", "acceptance", "invalidation", "continuity"]


class TestMethodScene(unittest.TestCase):
    """The second scene: one question about a finished batch, from open to tested, accepted and stale."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.record = json.loads(played(as_json=True, scene="method"))
        cls.runs = [step for moment in cls.record["moments"] for step in moment["steps"] if step["kind"] == "run"]
        cls.named = {step["id"]: step for step in cls.runs if "id" in step}

    def test_one_question_goes_from_open_to_tested_accepted_and_stale(self) -> None:
        self.assertEqual((self.record["schema"], self.record["scene"]), ("TAOS_DEMO_V1", "method"))
        self.assertEqual([moment["id"] for moment in self.record["moments"]], ["open", "sealed", "receipt", "changed"])
        answers = {name: step.get("answer", "") for name, step in self.named.items()}
        self.assertEqual(answers, {
            "finished": "holds",                    # every job finished and the check passes
            "question": "unknown",                  # and that does not say whether the zeros are a result
            "contract": "",                         # a test is chosen and sealed: nothing is answered yet
            "evidence": "stale",                    # it runs: the zeros are not a result
            "verification": "",                     # another reader reaches the same reading
            "closed": "holds",                      # the task closes on the finding
            "acceptance": "",                       # a person accepts it
            "invalidation": "stale",                # the question changes: finding and acceptance were of the earlier one
            "continuity": "",                       # a new agent is pointed at what no longer stands
            "next-test": "unknown",                 # and the question is open again, with its next test composed
        })
        for step in self.runs:                                                  # nothing is expected that was not printed
            for words in step["expected"]:
                self.assertIn(words, "\n".join(step["printed"]))

    def test_every_part_of_the_method_is_a_row_that_names_it(self) -> None:
        briefs = {name: step.get("brief", "") for name, step in self.named.items()}
        for part in PARTS:
            self.assertIn(part, briefs[part].split(":")[0], part)
        self.assertTrue(briefs["question"].startswith("question and hypotheses:"))
        self.assertTrue(briefs["evidence"].startswith("execution and evidence:"))
        self.assertTrue(briefs["invalidation"].startswith("challenge and invalidation:"))

    def test_the_finding_and_the_acceptance_go_stale_together_and_each_says_why(self) -> None:
        printed = "\n".join(self.named["invalidation"]["printed"])
        self.assertIn("stale    finding cases/receipt.json: The case changed after this receipt was written", printed)
        self.assertIn("stale    acceptance: human accepted it on", printed)
        self.assertIn("cases changed: cases/range-change.json", printed)
        self.assertIn("next: read the test again on the case as it is now: taos hpc pilot plan cases/range-change.json", printed)

    def test_the_next_test_is_composed_because_none_on_offer_can_settle_the_amended_case(self) -> None:
        printed = "\n".join(self.named["next-test"]["printed"])
        self.assertIn("A test composed from", printed)
        self.assertIn("handed straight to a worker", printed)                   # the observation the reviewer named
        self.assertIn("Nothing under 15 worker-minutes can settle it.", printed)
        before = "\n".join(self.named["contract"]["printed"])
        self.assertIn("Nothing under 14 worker-minutes can settle it.", before)
        self.assertNotEqual(before.split("Seal SHA-256: ")[1][:64], printed.split("Seal SHA-256: ")[1][:64])

    def test_it_fits_one_screen_and_a_narrow_window(self) -> None:
        lines = played(full=False, scene="method").splitlines()
        self.assertLessEqual(len(lines), 36)                                    # it fits a 40-row window
        self.assertLessEqual(max(len(line) for line in lines), 80)
        self.assertIn("Each row is a real command and its answer: ./taos demo method --full", lines)
        narrow = played(full=False, width=60, scene="method").splitlines()
        self.assertLessEqual(max(len(line) for line in narrow), 60)
        full = played(full=True, scene="method")
        self.assertEqual([line[:2] for line in full.splitlines() if re.match(r"\d\. ", line)], ["1.", "2.", "3.", "4."])

    def test_the_first_scene_is_the_default_and_says_nothing_of_the_second(self) -> None:
        record = json.loads(played(as_json=True))
        self.assertNotIn("scene", record)
        self.assertEqual([moment["id"] for moment in record["moments"]], IDEAS)

    def test_kept_it_leaves_the_case_the_returns_and_the_receipt(self) -> None:
        text = played(full=False, keep=True, scene="method")
        folder = Path(shlex.split(next(line for line in text.splitlines() if line.startswith("  cd ")))[1])
        try:
            self.assertEqual(sorted(path.name for path in (folder / "cases").iterdir()),
                             ["range-change.json", "receipt.json", "returned.json"])
            self.assertIn("  ../os/taos why SUR-1", text.splitlines())
        finally:
            shutil.rmtree(str(folder.parent), ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

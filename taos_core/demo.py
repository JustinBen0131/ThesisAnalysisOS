"""`taos demo`: the idea in about a minute, on a small measurement, with nothing of yours touched.

It builds a throwaway TAOS home and a copy of `examples/measurement` in a
temporary folder and runs real commands against them. A line that starts
with `$` is a command that was run; the lines under it are what it printed,
or the lines of that which matter. Any other line says what the demo did to
the files or the record in between.

The script is data: six ideas, each a few steps. A command carries the words
the record should answer with, and the demo stops if the record answers
differently, so the demo is a check as well as a show.

One run, three readers. Left to itself it prints one screen, to a terminal
and to a pipe alike: a line for each thing that happened, led by the answer
the record gave. `--full` gets every command and what it printed. `--json`
gets the same run as a record a program can read. How a page is drawn is `taos_core/page.py`.

A person at a terminal watches the one-screen page happen: each idea is
written when its commands have answered, under the command now running. The
words on the screen at the end are the words a pipe gets.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import bootstrap as bootstrap_mod
from . import kernels as kernels_mod
from . import lessons as lessons_mod
from . import rules as rules_mod
from . import use as use_mod
from .page import PROMISE, SHADE, Arriving, launcher, write
from .paths import Paths
from .util import TaosError

REPO = Path(__file__).resolve().parents[1]
OS_PARTS = ("taos", "taos_core", "hooks", "kernels", "atoms", "policies", "bootstrap", "AGENTS.md", "CLAUDE.md",
            ".claude", ".codex", ".agents")
STATES = ("holds", "fails", "stale", "unknown")
SCHEMA = "TAOS_DEMO_V1"
EXAMPLE = "Here: six pendulum swings, a fit for g, and a check that g is 9.6 to 10.0."
FIT = re.compile(r"g = (\S+) \+/- (\S+) (\S+) from (\d+) swings")


def scratch_home(tmp: Path, *, workspace: Path, project: str, prefix: str, gates: List[Any], tasks: List[Any]) -> Paths:
    """A constructed TAOS home under `tmp`, pointed at one workspace. The demo and the evaluations both start here."""
    home = tmp / "os"
    home.mkdir()
    for name in OS_PARTS:
        source = REPO / name
        if source.is_dir():
            shutil.copytree(str(source), str(home / name), ignore=shutil.ignore_patterns(".taos", "__pycache__", ".git"))
        elif source.is_file():
            shutil.copy2(str(source), str(home / name))
    paths = Paths(home)
    bootstrap_mod.construct(paths, use_mod.answers(paths, workspace, project=project, prefix=prefix, gates=gates,
                                                   tasks=tasks), actor="system")
    return paths


def configure(paths: Paths, **changes: Any) -> None:
    """Set top-level keys of the home's config, the way a person would by editing the file."""
    config = json.loads(paths.config_file.read_text(encoding="utf-8"))
    config.update(changes)
    paths.config_file.write_text(json.dumps(config, indent=2), encoding="utf-8")


def build(tmp: Path) -> Paths:
    """The demo's home: a copy of the example measurement, with a check that says what it reads."""
    work = tmp / "pendulum"
    shutil.copytree(str(REPO / "examples" / "measurement"), str(work), ignore=shutil.ignore_patterns("__pycache__"))
    paths = scratch_home(
        tmp, workspace=work, project="Pendulum", prefix="PEN",
        gates=[{"name": "fit", "command": "\"{0}\" analysis/check.py".format(sys.executable)}],
        tasks=[
            {"title": "Measure g from the six swings", "goal": "a value of g with an honest uncertainty",
             "next_action": "run analysis/fit.py", "done_when": "the fit passes its check and g is quoted with its error"},
            {"title": "Plot period against length", "goal": "a figure for the write-up",
             "next_action": "draw T^2 against L with the fitted line"},
        ],
    )
    configure(
        paths,
        basis={"domains": {"analysis": ["analysis/*", "data/*"], "figures": ["figures/*"]},
               "ignore": ["README.md", "AGENTS.md", "CLAUDE.md", ".taos-link.json"]},
        gates=[{"name": "fit", "command": "\"{0}\" analysis/check.py".format(sys.executable), "depends_on": ["analysis"]}],
    )
    for name in ("PROJECT_KERNEL", "PRINCIPAL_KERNEL"):             # setting up is done: the summaries are of this project
        kernels_mod.index_refresh(paths, name, "taos")
    return paths


@dataclass
class Step(object):
    """One line of the script: words the demo says, a change it makes, a command it runs, or the first two together."""
    say: str = ""                                    # what a person reads
    do: Optional[Callable[[], Any]] = None           # a change to the files or the record, made before anything is run
    argv: Tuple[str, ...] = ()                       # a real command: `taos ...`, or the example's own python3
    keep: Optional[Callable[[str], bool]] = None     # which printed lines to show; every line when None
    expect: Tuple[str, ...] = ()                     # words the shown lines must contain
    brief: str = ""                                  # the one line this answer gets on the short page
    id: str = ""                                     # a stable name a program can find this answer by


@dataclass
class Moment(object):
    """One idea: a name a program can rely on, the idea in a line, what the record answered, and the steps that show it."""
    id: str
    idea: str
    answered: str
    steps: List[Step]


def say(text: str) -> Step:
    return Step(say=text)


def change(text: str, action: Callable[[], Any]) -> Step:
    return Step(say=text, do=action)


def ask(*argv: str, keep: Optional[Callable[[str], bool]] = None, expect: Tuple[str, ...] = (), brief: str = "",
        id: str = "") -> Step:
    return Step(argv=argv, keep=keep, expect=expect, brief=brief, id=id)


def _has(*words: str) -> Callable[[str], bool]:
    return lambda line: any(word in line for word in words)


def _starts(*words: str) -> Callable[[str], bool]:
    return lambda line: line.strip().startswith(words)


def _verdicts(line: str) -> bool:
    words = line.split()
    return bool(words) and (words[0] in STATES or "as recorded" in line)


def script(paths: Paths, work: Path) -> List[Moment]:
    """The six ideas, in the order they are shown."""
    data, source, style = work / "data" / "swings.csv", work / "analysis" / "fit.py", work / "figures" / "style.txt"
    checks = json.loads(paths.config_file.read_text(encoding="utf-8"))["gates"]
    undeclared = {"name": "style", "command": "grep -c pt figures/style.txt", "depends_on": ["analysis"], "isolated": True}
    fit, why = ("python3", "analysis/fit.py"), ("why", "PEN-1")
    fit_check = _has("check fit", "as recorded")

    def check(task: str, agent: str) -> Tuple[str, ...]:
        return ("gate", "run", "--task", task, "--agent", agent)

    def restyle() -> None:
        style.write_text("line: blue, 1.2 pt\nmarkers: open circles\nfont: 10 pt\n", encoding="utf-8")

    def remeasure() -> None:
        data.write_text(data.read_text(encoding="utf-8").replace("1.20,2.19", "1.20,2.21"), encoding="utf-8")

    def instruct() -> None:
        first = rules_mod.add(paths, quote="Use the tape-measured lengths", said_on="2026-01-05", scope="PEN-1")
        rules_mod.add(paths, quote="Use the laser-measured lengths", said_on="2026-03-01", scope="PEN-1",
                      supersedes=first["id"])

    def comment() -> None:
        with source.open("a", encoding="utf-8") as handle:
            handle.write("\n# the stand was moved before swing 6\n")

    def teach() -> None:
        rules_mod.add(paths, quote="Quote g with its uncertainty, never alone", said_on="2026-01-05", scope="*")
        lessons_mod.add(paths, title="Drop the swing that hit the stand", words="you fitted the swing that hit the stand again",
                        said_on="2026-02-03", mistake="fitted a disturbed swing", why="it moved g by more than its error",
                        moments=["join"], scope="PEN")

    return [
        Moment("standing", "A result holds until what it stood on changes", "holds, holds, stale", [
            ask(*fit, expect=("g = 9.82 +/- 0.02 m/s^2 from 6 swings",)),
            ask(*check("PEN-1", "codex"), keep=_has("exit"), expect=("holds    fit          ran now and passed",)),
            ask("task", "transition", "PEN-1", "--to", "done", "--agent", "codex", "--reason", "g = 9.82 +/- 0.02",
                expect=("PEN-1 -> done",)),
            ask(*why, keep=_verdicts, expect=("holds    check fit", "PEN-1 stands as recorded."), id="baseline",
                brief="the fit passes its check and the task closes: g = 9.82 +/- 0.02"),
            change("The plot style is edited. The check never read it.", restyle),
            ask(*why, keep=fit_check, expect=("holds    check fit", "PEN-1 stands as recorded."), id="style-only",
                brief="the plot style is edited, which the check never read"),
            change("One swing is measured again, and data/swings.csv changes.", remeasure),
            ask(*why, keep=fit_check, id="timing-edited", brief="one swing is measured again: data/swings.csv changed",
                expect=("stale    check fit: analysis changed: data/swings.csv", "PEN-1 does not stand as recorded: stale.")),
        ]),
        Moment("reuse", "A pass belongs to the files, not to the task", "ran once, shared once", [
            say("The flag was right. On the new swing the same fit gives a different g."),
            ask(*fit, expect=("g = 9.75 +/- 0.02 m/s^2 from 6 swings",)),
            ask(*check("PEN-1", "codex"), keep=_has("exit"), expect=("holds    fit          ran now and passed",), id="rerun",
                brief="the check runs again on the new swing: g = 9.75 +/- 0.02"),
            say("Another task needs the same check on the same files. It is not run twice."),
            ask(*check("PEN-2", "claude"), keep=_has("not run again"), id="shared",
                brief="a second task asks the same check of the same files: not run twice",
                expect=("holds    fit", "not run again: nothing it tested has changed")),
        ]),
        Moment("instructions", "An instruction keeps its date", "February tape, March laser", [
            change("On January 5 the person says to use the tape-measured lengths. On March 1, the laser-measured ones.",
                   instruct),
            ask("rule", "governing", "PEN-1", "--on", "2026-02-10", keep=_starts("\""), id="february",
                expect=("\"Use the tape-measured lengths\"",), brief="February 10: \"Use the tape-measured lengths\" is in force"),
            ask("rule", "governing", "PEN-1", "--on", "2026-03-02", keep=_starts("\""), id="march",
                expect=("\"Use the laser-measured lengths\"",), brief="March 2: \"Use the laser-measured lengths\" is in force"),
            say("PEN-1 was closed with neither instruction on record, and its closure says so."),
            ask(*why, keep=_has("closure:", "as recorded"), id="closure",
                brief="the task closed with neither on record, and its closure says so",
                expect=("stale    closure:", "the instructions have changed since")),
        ]),
        Moment("acceptance", "Acceptance is of one version", "stale after one comment", [
            ask("task", "accept", "PEN-1", "--by", "human", "--note", "read the fit and the residuals",
                expect=("PEN-1 accepted by human",),
                id="accepted", brief="a person reads the fit and accepts the result"),
            change("A comment is added to analysis/fit.py after the person looked.", comment),
            ask(*why, keep=_has("acceptance:"), expect=("stale    acceptance:", "analysis changed: analysis/fit.py"),
                id="edited-after", brief="the code is edited afterwards: the acceptance was of the old version"),
        ]),
        Moment("reminder", "A reminder shown is not a mistake repeated", "shown 1, repeated 0", [
            change("A different agent starts the second task. It is told what governs and what was learned, "
                   "in the words the person used.", teach),
            ask("start", "--agent", "claude", "--task", "PEN-2", "--session", "PEN-2 | figure", keep=_starts("told:", "lesson:"),
                id="told", brief="a new agent starts and is told the lesson in the person's own words",
                expect=("told:      \"Quote g with its uncertainty, never alone\"", "lesson:    Drop the swing that hit the stand")),
            ask("lesson", "repeats", expect=("0 repeated, 0 followed, 1 not judged, of 1 times shown",), id="repeats",
                brief="asked later: 0 repeated, 0 followed, 1 not judged, of 1 times shown"),
            say("The reminder was shown once and nobody has judged that case yet: one exposure, no repeat. "
                "Unknown stays unknown."),
        ]),
        Moment("isolation", "A check passes only on what it declared", "fails, then holds", [
            change("A second check reads figures/style.txt but declares only the analysis. It runs isolated: "
                   "in an empty folder that holds only the files it declared.",
                   lambda: configure(paths, gates=checks + [undeclared])),
            ask(*check("PEN-2", "claude"), keep=_has("style", "isolated:"), id="undeclared",
                brief="a check reads figures/style.txt but declared only the analysis",
                expect=("fails    style        ran now and failed (exit 2)", "A file it could not find is one it did not declare.")),
            change("The declaration is corrected to name the figures, and the same check passes.",
                   lambda: configure(paths, gates=checks + [dict(undeclared, depends_on=["figures"])])),
            ask(*check("PEN-2", "claude"), keep=_has("style", "isolated:"), expect=("holds    style        ran now and passed (exit 0)",),
                id="declared", brief="the declaration is corrected and the same check passes"),
        ]),
    ]


METHOD_EXAMPLE = "Here: six batch jobs that finished cleanly and counted nothing in a new range."
CASE, RETURNED, RECEIPT = "cases/range-change.json", "cases/returned.json", "cases/receipt.json"


def build_method(tmp: Path) -> Paths:
    """The second scene's home: six finished jobs, a check on their counts, and a case that asks about the zeros."""
    work = tmp / "survey"
    shutil.copytree(str(REPO / "examples" / "hpc" / "batch"), str(work), ignore=shutil.ignore_patterns("__pycache__"))
    (work / "cases").mkdir()
    shutil.copyfile(str(REPO / "examples" / "hpc" / "pilot" / "range-change.json"), str(work / CASE))
    gate = {"name": "finished", "command": "\"{0}\" checks/finished.py".format(sys.executable)}
    paths = scratch_home(
        tmp, workspace=work, project="Survey", prefix="SUR", gates=[gate],
        tasks=[{"title": "Decide whether the added-range zeros are a result",
                "goal": "know whether the six jobs' zeros can be reported",
                "next_action": "plan the least test that can tell the explanations apart",
                "done_when": "a test fixed before it ran has settled which recipe the workers used"}],
    )
    configure(paths, gates=[dict(gate, depends_on=["jobs"])],
              basis={"domains": {"jobs": ["jobs/*", "checks/*"], "cases": ["cases/*"]},
                     "ignore": ["README.md", "AGENTS.md", "CLAUDE.md", ".taos-link.json"]})
    for name in ("PROJECT_KERNEL", "PRINCIPAL_KERNEL"):
        kernels_mod.index_refresh(paths, name, "taos")
    return paths


def method(paths: Paths, work: Path) -> List[Moment]:
    """One question, from open to tested, accepted and stale. Ten parts of a method, each a command and its answer."""
    from . import hpc_pilot as pilot_mod

    case = pilot_mod.read_json(work / CASE, "case")
    plan = pilot_mod.plan(case)
    why = ("why", "SUR-1")

    def save(name: str, value: Any) -> None:
        (work / name).write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def returned() -> None:
        members = pilot_mod.check_case(case)["pilots"][plan["choice"]]["probes"]
        save(RETURNED, {name: value for name, value in case["worlds"]["stale"]["observations"].items() if name in members})

    def receipt() -> None:
        save(RECEIPT, pilot_mod.read(case, plan["choice"], pilot_mod.read_json(work / RETURNED, "observations"), plan["seal"]))

    def amend() -> None:
        amended = pilot_mod.read_json(work / CASE, "case")
        amended["revision"] = str(amended["revision"]) + ", amended"
        amended["hypotheses"].append({"id": "filtered", "label": "The wider range ran, and a filter upstream dropped everything above 60",
                                      "action": "Remove the filter, then rerun the added ranges for the six files. "
                                                "Keep the original-range results."})
        for probe in amended["probes"]:                             # through the batch it predicts what the earlier recipe does
            probe["predict"]["filtered"] = "same" if probe["id"] == "witness-other-build" else probe["predict"]["stale"]
        for low, high in ((60, 70), (70, 80)):                      # and the reviewer names what would tell the two apart
            witness = next(probe for probe in amended["probes"] if probe["id"] == "witness-{0}-{1}".format(low, high))
            amended["probes"].append(dict(
                witness, id="direct-{0}-{1}".format(low, high), cost=6,
                label="Witness: range {0}–{1}, reference file handed straight to a worker".format(low, high),
                detail="The same reference file, given to a batch worker directly, so that no filter upstream can touch it.",
                predict={"effect": "same", "stale": "zero", "null": "same", "filtered": "same"}))
        for result in amended["prior_results"]:
            if result["id"] == "original-range":
                result["holds_under"].append("filtered")
        save(CASE, amended)

    return [
        Moment("open", "Finished and passing is not yet a result", "holds, unknown", [
            say("A survey widened its accepted range from 0–60 to 0–80 and reran six files. Every job finished, "
                "and the check on what they counted passes."),
            ask("gate", "run", "--task", "SUR-1", "--agent", "codex", keep=_has("exit"), id="finished",
                expect=("holds    finished     ran now and passed",),
                brief="six jobs finished, and the check on their counts passes"),
            say("The added ranges hold no records. No file says why. A case lists what could explain it, "
                "and what each explanation predicts."),
            ask("hpc", "pilot", "plan", CASE, keep=_has("Did the wider", "unknown  "), id="question",
                expect=("Six jobs finished. Did the wider range take effect?",
                        "unknown  Added-range zeros from the six jobs: they disagree about it"),
                brief="question and hypotheses: are the zeros a result? Two explanations fit everything seen, "
                      "and they disagree"),
        ]),
        Moment("sealed", "The test is fixed before it runs", "sealed, then stale", [
            say("The same plan names the least expensive test that can tell the two apart, shows why nothing cheaper can, "
                "and seals what each explanation predicts."),
            ask("hpc", "pilot", "plan", CASE, keep=_has("Nothing under", "Seal SHA-256"), id="contract",
                expect=("Nothing under 14 worker-minutes can settle it.", "Seal SHA-256: " + plan["seal"]),
                brief="contract: the least test that can settle it costs 14 worker-minutes, and its predictions are sealed"),
            change("That test runs on the batch recipe. Its control has not moved, and both inputs known to hold records "
                   "in the added ranges come back empty.", returned),
            ask("hpc", "pilot", "read", CASE, "--observed", RETURNED, "--seal", plan["seal"], id="evidence",
                keep=_has("Decided", "Every observation fits", "stale   "),
                expect=("Decided", "The earlier recipe ran, so nothing above 60 was ever counted",
                        "stale    Added-range zeros from the six jobs"),
                brief="execution and evidence: both known inputs come back empty. The earlier recipe ran, "
                      "so the zeros are not a result"),
        ]),
        Moment("receipt", "A finding is a receipt anyone can replay", "reproduced, holds, accepted", [
            change("The reading is saved as a receipt. A second reader replays it on their own copy of the case.", receipt),
            ask("hpc", "pilot", "verify", RECEIPT, "--case", CASE, keep=_has("same reading"), id="verification",
                expect=("This copy reaches the same reading from the same case and observations.",),
                brief="verification: a second reader replays the receipt and reaches the same reading"),
            ask("task", "evidence", "SUR-1", "--agent", "codex", "--ref", RECEIPT, "--finding-case", CASE,
                expect=("evidence added to SUR-1",)),
            ask("task", "transition", "SUR-1", "--to", "done", "--agent", "codex", "--reason", "the earlier recipe ran",
                expect=("SUR-1 -> done",)),
            ask(*why, keep=_verdicts, expect=("holds    check finished", "holds    finding", "SUR-1 stands as recorded."),
                id="closed", brief="the task closes on the finding, beside the check that passed"),
            ask("task", "accept", "SUR-1", "--by", "human", "--note", "read the sealed predictions and the receipt",
                expect=("SUR-1 accepted by human",), id="acceptance",
                brief="acceptance: a person reads the receipt and accepts the result"),
        ]),
        Moment("changed", "It stands until the question changes", "stale, stale, unknown", [
            change("A reviewer names an explanation the case left out, a filter upstream, and an observation that would "
                   "tell it from the others. The case is amended.", amend),
            ask(*why, keep=_has("finding", "acceptance:", "as recorded", "next:"), id="invalidation",
                expect=("stale    finding", "The case changed after this receipt was written", "stale    acceptance:",
                        "SUR-1 does not stand as recorded: stale.", "taos hpc pilot plan " + CASE),
                brief="challenge and invalidation: a reviewer names a fourth explanation. The finding and the "
                      "acceptance were of the earlier question"),
            say("Later a different agent arrives with no memory of any of this. It asks the record where things stand."),
            ask("status", keep=_has("no longer stands"), id="continuity",
                expect=("Closed work that no longer stands as recorded: SUR-1.",),
                brief="continuity: a new agent asks where things stand, and is pointed at what no longer does"),
            say("It asks the question again, as the record told it to. No test on offer can settle the amended case, "
                "so one is composed from the observations the case prices."),
            ask("hpc", "pilot", "plan", CASE, keep=_has("unknown  ", "Nothing under", "Seal SHA-256"), id="next-test",
                expect=("unknown  Added-range zeros from the six jobs", "A test composed from",
                        "Nothing under 15 worker-minutes can settle it."),
                brief="asked again, the zeros are unknown. The next test is composed, 15 worker-minutes, "
                      "and nothing cheaper can settle it"),
        ]),
    ]


# Each scene: the function that builds its home, the one that writes its script, and the line that says what it is about.
# They are named, not held, so that a test can stand in for either.
SCENES = {"record": ("build", "script", EXAMPLE), "method": ("build_method", "method", METHOD_EXAMPLE)}


# After `--keep`: the demo again, by the reader's own hand. Each line is a command to paste, and what it will show.
# The lines are printed bare, so that pasting one, or all of them, runs exactly what is shown.
BY_HAND_SAYS = ("They show both checks holding, add a swing of your own, show the fit gone stale, "
                "run it again, and read the closed task in full.")
BY_HAND = (("../os/taos gate show --task PEN-2", "both checks hold"),
           ('echo "0.90,1.90" >> data/swings.csv', "one more swing, by you"),
           ("../os/taos gate show --task PEN-2", "the fit went stale"),
           ("../os/taos gate run --agent human --task PEN-2", "run again: holds on new data"),
           ("../os/taos why PEN-1", "the closed task, in full"))


def _plain(word: str) -> bool:
    return word.replace("-", "").replace("_", "").replace("/", "").replace(".", "").isalnum()


def _typed(step: Step) -> str:
    """The command of a step as a person would type it."""
    command = " ".join(word if _plain(word) else json.dumps(word) for word in step.argv)
    return command if step.argv[0] == "python3" else "taos " + command


def _run(paths: Paths, work: Path, step: Step) -> Dict[str, Any]:
    """Run one real command, keep the lines the step shows, and stop if they lack the words it expects."""
    command = _typed(step)
    if step.argv[0] == "python3":
        done = subprocess.run([sys.executable] + list(step.argv[1:]), cwd=str(work), capture_output=True, text=True)
        code, text = done.returncode, done.stdout
    else:
        from .cli import main

        printed, before = io.StringIO(), os.getcwd()
        os.chdir(str(work))                                         # typed from the workspace, as the python3 steps are
        try:
            with contextlib.redirect_stdout(printed):
                code = main(["--home", str(paths.home)] + list(step.argv))
        finally:
            os.chdir(before)
        text = printed.getvalue()
    if code not in (0, 1):
        raise TaosError("the demo stopped: `{0}` exited {1}".format(command, code))
    shown = [line.strip() for line in text.splitlines() if line.strip() and (step.keep is None or step.keep(line))]
    for words in step.expect:
        if words not in "\n".join(shown):
            raise TaosError("the demo stopped: `{0}` was expected to answer {1!r} and printed:\n{2}".format(
                command, words, text.rstrip() or "(nothing)"))
    ran = {"kind": "run", "command": command, "printed": shown, "expected": list(step.expect)}
    answer = next((line.split()[0] for line in shown if line.split()[0] in SHADE), "")
    for name, value in (("id", step.id), ("brief", step.brief), ("answer", answer)):
        if value:
            ran[name] = value
    measured = FIT.search(text)
    if measured:
        with (work / "data" / "swings.csv").open(newline="", encoding="utf-8") as handle:
            rows = [{name: float(value) for name, value in row.items()} for row in csv.DictReader(handle)]
        ran["measured"] = {"g": float(measured.group(1)), "standard_error": float(measured.group(2)),
                           "unit": measured.group(3), "swings": int(measured.group(4)), "rows": rows}
    return ran


def play(paths: Paths, watched: Optional[Arriving] = None, scene: str = "record") -> Dict[str, Any]:
    """Run a scene's script against its built home. The run comes back as a record: what was said, run, printed and
    expected. A person watching is shown each command as it starts and each idea as soon as its commands have answered."""
    work = Path(json.loads(paths.config_file.read_text(encoding="utf-8"))["workspaces"][0]["path"])
    _, written, example = SCENES[scene]
    moments = []
    for number, moment in enumerate(globals()[written](paths, work), 1):
        steps: List[Dict[str, Any]] = []
        for step in moment.steps:
            if step.do:
                step.do()
            if step.say:
                steps.append({"kind": "say", "text": step.say})
            if step.argv:
                if watched:
                    watched.running(_typed(step))
                steps.append(_run(paths, work, step))
        moments.append({"number": number, "id": moment.id, "idea": moment.idea, "answered": moment.answered, "steps": steps})
        if watched:
            watched.idea(moments[-1])
    runs = [step for moment in moments for step in moment["steps"] if step["kind"] == "run"]
    record = {"schema": SCHEMA, "example": example, "promise": " ".join(PROMISE), "moments": moments,
              "commands": len(runs), "checked": sum(len(step["expected"]) for step in runs)}
    return record if scene == "record" else dict(record, scene=scene)


def run(out: Any = None, keep: bool = False, as_json: bool = False, full: Optional[bool] = None,
        width: Optional[int] = None, color: Optional[bool] = None, scene: str = "record") -> int:
    """Play the demo. Left to itself it writes the one-screen page, to a terminal and to a pipe alike. `full` is the transcript."""
    out = out or sys.stdout
    full, me = bool(full), launcher()
    made, _, example = SCENES[scene]
    again = "demo" if scene == "record" else "demo " + scene
    tmp = Path(tempfile.mkdtemp(prefix="taos-demo-"))
    watched = None if as_json or full else Arriving.at(out, example, width, color, replay=scene == "record")
    try:
        paths = globals()[made](tmp)
        began = time.perf_counter()
        record = play(paths, watched, scene)
        seconds = time.perf_counter() - began
        if as_json:
            out.write(json.dumps(dict(record, kept=str(tmp) if keep else None), indent=2) + "\n")
            return 0
        closing = ("{0} commands ran in {1:.1f} s, and the record gave all {2} answers expected of it.".format(
            record["commands"], seconds, record["checked"]),)
        if not full and scene == "record":
            closing += ("Each row is a real command and its answer. See them all: {0} demo --full".format(me),)
        elif not full:
            closing += ("Each row is a real command and its answer: {0} {1} --full".format(me, again),)
        if keep and scene == "record":
            closing += ("Kept. Do by hand what you just watched, one line at a time. " + BY_HAND_SAYS, "",
                        "  cd {0}".format(shlex.quote(str(tmp / "pendulum"))))
            closing += tuple("  " + command for command, _ in BY_HAND)
        elif keep:
            closing += ("Kept. The folder holds the jobs, the case, what the test returned and its receipt.", "",
                        "  cd {0}".format(shlex.quote(str(tmp / "survey"))), "  ../os/taos why SUR-1")
        elif scene == "record":
            closing += ("Nothing of yours was touched. `{0} demo --keep` leaves the folder in place.".format(me),)
        else:
            closing += ("Nothing of yours was touched. `{0} {1} --keep` keeps the folder.".format(me, again),)
        if watched:
            watched.end(closing)
        else:
            write(record, out, full=full, width=width, color=color, closing=closing, replay=scene == "record")
        return 0
    finally:
        if watched:
            watched.settle()
        if not keep:
            shutil.rmtree(str(tmp), ignore_errors=True)


def _cmd_demo(args: argparse.Namespace, paths: Paths) -> int:
    return run(keep=args.keep, as_json=args.json, full=True if args.full else False if args.brief else None,
               scene=args.scene)


def register(subparsers: Any) -> None:
    demo = subparsers.add_parser("demo", help="see the idea in a minute, on a small example, touching nothing")
    demo.add_argument("scene", nargs="?", default="record", choices=sorted(SCENES),
                      help="record (the default): six ideas on a pendulum fit. "
                           "method: one question about a finished batch, from open to tested, accepted and stale")
    demo.add_argument("--keep", action="store_true", help="leave the temporary folder in place afterwards")
    view = demo.add_mutually_exclusive_group()
    view.add_argument("--full", action="store_true", help="every command and what it printed")
    view.add_argument("--brief", action="store_true", help="one line per answer, on one screen (the default)")
    view.add_argument("--json", action="store_true", help="the run as a record a program can read")
    demo.set_defaults(func=_cmd_demo)

#!/usr/bin/env python3
"""Every short history of a very small project, read against laws that name no rule.

The long lab (`standing_futures.py`) compares the tool with a reference written by the same author, and more than
once the two shared a wrong rule. This file does not ask what either of them takes a record to mean. It keeps its
own plain account of what happened (which bytes were where, who recorded what, what was doubted and when) and
checks five statements at every step of every history up to a given length:

  L1 sound       a derived file that reads holds is what rebuilding from the present source gives
                 (checked where every record is made of a file really built from the inputs then present)
  L4 returning   when every file is again what it was at an earlier step, and nothing was doubted in between,
                 what read holds then reads holds now
  L5 doubt       after a version of a file is doubted, no task reads holds on a record of that version made before
                 the doubt, and nothing built from that version reads holds until someone records it again
  exact          a derived file reads holds exactly when the records give a finite derivation of the bytes now
                 there from the source now there: a least fixed point, written here a third way
  shape          a reading is holds, unknown or stale, and a task that recorded nothing has none

The project: one source file with three versions (a, a with a comment added, b); `mid`, built from the source up
to the comment; and `top`, built from `mid`. Tasks P and R record `mid`. Task Q records `top`. A step writes one
version of one file (as an edit, a rebuild or a checkout would), records a file for a task, or doubts a task's
file. A doubt is about the version the task's reading is about: the version the file is now when the task
recorded it, and otherwise the version it recorded last.

Two things are read this way: the reference (`standing_reference.World`, through its public `view`), and the tool's
own reading code (`taos_core.standing`), driven in memory with records shaped as the tool writes them.

    python3 evals/standing_exhaustive.py         every history of up to 6 steps, from three starting points
    python3 evals/standing_exhaustive.py 7       deeper (minutes)

A violation prints the shortest history that shows it, and the command exits 1.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
for entry in (str(REPO), str(REPO / "evals")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import standing_reference as reference  # noqa: E402

from taos_core import gates as gates_mod  # noqa: E402
from taos_core import standing as standing_mod  # noqa: E402
from taos_core import tasks as tasks_mod  # noqa: E402
from taos_core.store import TS_FORMAT  # noqa: E402

S, M, T = "src/s", "out/m", "out/t"
SOURCE = ("a", "a#note", "b")
OWNER = {"P": M, "R": M, "Q": T}                 # the file each task records
INPUT = {M: S, T: M}                             # the one file each derived file is built from
HOLDS = "holds"
LAWS = ("L1 sound", "L4 returning", "L5 doubt", "exact", "shape")
STARTS = {
    "nothing built": [],
    "built and recorded": [("set", M, "a"), ("rec", "P"), ("set", T, "a"), ("rec", "Q")],
    "two versions recorded": [("set", M, "a"), ("rec", "P"), ("set", T, "a"), ("rec", "Q"), ("set", S, "b"),
                              ("set", M, "b"), ("rec", "P"), ("set", T, "b"), ("rec", "Q")],
}


def mid(source: str) -> str:
    return "mid of " + source.split("#", 1)[0]


def top(middle: str) -> str:
    return "top of " + middle


MIDS = sorted({mid(text) for text in SOURCE})
TOPS = sorted(top(text) for text in MIDS)


def built(files: Dict[str, Optional[str]], name: str) -> Optional[str]:
    """What building this file from the input that is there now would write."""
    below = files[INPUT[name]]
    return None if below is None else mid(below) if name == M else top(below)


def current(files: Dict[str, Optional[str]], name: str) -> bool:
    """Truth: the file is what a rebuild of everything from the present source gives."""
    return files[name] is not None and files[name] == (mid(files[S]) if name == M else top(mid(files[S])))


class Reference:
    """The reference evaluator, asked only through `view`."""

    name = "reference"

    def __init__(self) -> None:
        self.world = reference.World({M: {"reads": [S], "parts": ["body"], "declared": [S]},
                                      T: {"reads": [M], "parts": ["all"], "declared": [M]}})
        self.world.sources = ["src/*"]
        for task in OWNER:
            self.world.task(task)

    def put(self, files: Dict[str, Optional[str]]) -> None:
        self.world.files = {name: text for name, text in files.items() if text is not None}

    def record(self, task: str, step: int) -> None:
        self.world.tick = step
        self.world.log_record(task, OWNER[task])

    def doubt(self, task: str, step: int) -> None:
        self.world.tick = step
        self.world.log_invalidation(task, OWNER[task])

    def read(self, task: str) -> Optional[str]:
        return self.world.view(task)["parts"].get("artifact:" + OWNER[task])

    def keep(self) -> Any:
        return [dict(record) for record in self.world.records]

    def back(self, kept: Any) -> None:
        self.world.records = [dict(record) for record in kept]


class Tool:
    """The tool's own reading code, with records shaped as `TaskStore.add_evidence` writes them and the file
    fingerprints supplied from memory. The store and the disk are not exercised here; the lab plays those."""

    name = "tool"

    def __init__(self) -> None:
        self.tasks: Dict[str, Dict[str, Any]] = {task: {"id": task, "evidence": []} for task in OWNER}
        self.files: Dict[str, Optional[str]] = {}

    @staticmethod
    def stamp(step: int) -> str:
        return (datetime(2031, 1, 1, tzinfo=timezone.utc) + timedelta(hours=step)).strftime(TS_FORMAT)

    def put(self, files: Dict[str, Optional[str]]) -> None:
        self.files = dict(files)

    def record(self, task: str, step: int) -> None:
        name = OWNER[task]
        self.tasks[task]["evidence"].append({"ts": self.stamp(step), "agent": "someone", "ref": name, "note": "", "artifact": {
            "dependencies_known": True, "valid": True, "producer": task, "root": ".",
            "basis": {INPUT[name]: self.files[INPUT[name]]}, "product": self.files[name]}})

    def doubt(self, task: str, step: int) -> None:
        rows = [row for row in self.tasks[task]["evidence"] if row["ref"] == OWNER[task]]
        hit = tasks_mod.doubted(rows, self.files[OWNER[task]])
        hit["artifact"]["invalidated"] = {"ts": self.stamp(step), "agent": "someone", "reason": "doubted"}

    def read(self, task: str) -> Optional[str]:
        products = standing_mod.Products(None, self.tasks)          # type: ignore[arg-type]
        products.hashes = dict(self.files)                          # every file's fingerprint, so the disk is never read
        parts = standing_mod._artifacts(self.tasks[task], products)
        return parts[0]["state"] if parts else None

    def keep(self) -> Any:
        return {task: [(row, row["artifact"].get("invalidated")) for row in owner["evidence"]] for task, owner in self.tasks.items()}

    def back(self, kept: Any) -> None:
        for task, rows in kept.items():
            self.tasks[task]["evidence"] = [row for row, _ in rows]
            for row, doubted in rows:
                row["artifact"].pop("invalidated", None)
                if doubted is not None:
                    row["artifact"]["invalidated"] = doubted


class Account:
    """What happened, kept plainly: every record and every doubt, with the step it was made at."""

    def __init__(self) -> None:
        self.records: List[Tuple[str, str, str, str, int]] = []     # task, file, its bytes, its input's bytes, step
        self.doubts: List[Tuple[str, str, int]] = []                # file, the version doubted, step

    def version_in_question(self, task: str, files: Dict[str, Optional[str]]) -> str:
        name = OWNER[task]
        mine = [row for row in self.records if row[0] == task and row[1] == name]
        return files[name] if any(row[2] == files[name] for row in mine) else mine[-1][2]

    def doubted_at(self, name: str, version: str) -> int:
        return max([step for file, text, step in self.doubts if file == name and text == version] or [-1])

    def word(self, task: str, name: str, version: Optional[str]) -> List[Tuple[str, str, str, str, int]]:
        """A task's records of one version of a file that no doubt reaches."""
        if version is None:
            return []
        cut = self.doubted_at(name, version)
        return [row for row in self.records if row[0] == task and row[1] == name and row[2] == version and row[4] > cut]

    def derived(self, name: str, version: Optional[str], files: Dict[str, Optional[str]]) -> bool:
        """Do the records give a derivation of this version, as the files are, by some task?"""
        return any(self.stands(row, files) for task in OWNER if OWNER[task] == name for row in self.word(task, name, version))

    def stands(self, row: Tuple[str, str, str, str, int], files: Dict[str, Optional[str]]) -> bool:
        _, name, version, below, _ = row
        if files[name] != version or files[INPUT[name]] != below:
            return False
        return INPUT[name] == S or self.derived(INPUT[name], below, files)

    def may_hold(self, task: str, files: Dict[str, Optional[str]]) -> bool:
        name = OWNER[task]
        return any(self.stands(row, files) for row in self.word(task, name, files[name]))


def steps(files: Dict[str, Optional[str]], account: Account, last: Any, honest: bool) -> List[Tuple[Any, ...]]:
    """Every step that can be taken now and changes something."""
    found: List[Tuple[Any, ...]] = [("set", S, text) for text in SOURCE if files[S] != text]
    found += [("set", M, text.split(" of ", 1)[1]) for text in MIDS if files[M] != text]
    found += [("set", T, text.split(" of ", 2)[2]) for text in TOPS if files[T] != text]
    for task, name in OWNER.items():
        if files[name] is not None and (not honest or files[name] == built(files, name)) and last != ("rec", task):
            found.append(("rec", task))
        if any(row[0] == task for row in account.records) and last != ("doubt", task):
            found.append(("doubt", task))
    return found


def said(step: Tuple[Any, ...]) -> str:
    if step[0] == "set":
        return "{0} becomes {1}".format(step[1], {S: step[2], M: mid(step[2]), T: top(mid(step[2]))}[step[1]])
    return "{0} records {1}".format(step[1], OWNER[step[1]]) if step[0] == "rec" else "{0}'s {1} is doubted".format(step[1], OWNER[step[1]])


def explore(depth: int, honest: bool = True, subjects: Optional[List[Any]] = None) -> Dict[str, Any]:
    """Play every history of up to `depth` steps from each starting point through each subject, and check the laws
    after every step. Returns the counts and, for each law a subject broke, the shortest history that shows it."""
    result: Dict[str, Any] = {"depth": depth, "records": "only of files really built" if honest else "of any file that is there",
                              "histories": 0, "readings": 0, "violations": {}, "shortest": {}}

    def broke(subject: Any, law: str, path: List[Tuple[Any, ...]], detail: str) -> None:
        key = "{0}: {1}".format(subject.name, law)
        result["violations"][key] = result["violations"].get(key, 0) + 1
        if key not in result["shortest"] or len(path) < len(result["shortest"][key]["history"]):
            result["shortest"][key] = {"history": [said(step) for step in path], "what": detail}

    def judge(files: Dict[str, Optional[str]], account: Account, past: List[Any], path: List[Tuple[Any, ...]], check: bool) -> None:
        now = {subject.name: {task: subject.read(task) for task in OWNER} for subject in group}
        if check:
            result["histories"] += 1
            for subject in group:
                reads = now[subject.name]
                result["readings"] += len(reads)
                for task, name in OWNER.items():
                    state, recorded = reads[task], any(row[0] == task for row in account.records)
                    if (state is None) == recorded or state not in (None, "holds", "unknown", "stale"):
                        broke(subject, "shape", path, "{0} reads {1}".format(task, state))
                    if honest and state == HOLDS and not current(files, name):
                        broke(subject, "L1 sound", path, "{0} reads holds and a rebuild would give other bytes".format(task))
                    if recorded and (state == HOLDS) != account.may_hold(task, files):
                        broke(subject, "exact", path, "{0} reads {1}; the records {2} a derivation".format(
                            task, state, "give" if account.may_hold(task, files) else "give no"))
                for then_files, then_doubts, then in past:
                    if then_files == files and then_doubts == len(account.doubts):
                        for task in OWNER:
                            if then[subject.name][task] == HOLDS and reads[task] != HOLDS:
                                broke(subject, "L4 returning", path, "{0} read holds when the files were last like this, and reads {1}".format(task, reads[task]))
                for name in (M, T):
                    version = files[name]
                    cut = account.doubted_at(name, version) if version is not None else -1
                    if cut < 0:
                        continue
                    after = [row for row in account.records if row[1] == name and row[2] == version and row[4] > cut]
                    for task in OWNER:
                        mine = OWNER[task] == name and not any(row[0] == task for row in after)
                        above = INPUT.get(OWNER[task]) == name and not after
                        if (mine or above) and reads[task] == HOLDS:
                            broke(subject, "L5 doubt", path, "{0} reads holds; {1} as it is was doubted and {2}".format(
                                task, name, "this task has not recorded it since" if mine else "nobody has recorded it since"))
        past.append((dict(files), len(account.doubts), now))

    def take(step: Tuple[Any, ...], files: Dict[str, Optional[str]], account: Account, number: int) -> None:
        if step[0] == "set":
            files[step[1]] = {S: step[2], M: mid(step[2]), T: top(mid(step[2]))}[step[1]]
            for subject in group:
                subject.put(files)
        elif step[0] == "rec":
            account.records.append((step[1], OWNER[step[1]], files[OWNER[step[1]]], files[INPUT[OWNER[step[1]]]], number))
            for subject in group:
                subject.record(step[1], number)
        else:
            account.doubts.append((OWNER[step[1]], account.version_in_question(step[1], files), number))
            for subject in group:
                subject.doubt(step[1], number)

    def walk(files: Dict[str, Optional[str]], account: Account, past: List[Any], path: List[Tuple[Any, ...]], left: int) -> None:
        if not left:
            return
        for step in steps(files, account, path[-1] if path else None, honest):
            kept = [subject.keep() for subject in group]
            was, records, doubts, seen = dict(files), len(account.records), len(account.doubts), len(past)
            take(step, files, account, len(path) + 1)
            path.append(step)
            judge(files, account, past, path, True)
            walk(files, account, past, path, left - 1)
            path.pop()
            files.clear()
            files.update(was)
            del account.records[records:], account.doubts[doubts:], past[seen:]
            for subject, state in zip(group, kept):
                subject.put(files)
                subject.back(state)

    with patch.object(gates_mod, "_settings", lambda paths: {"sources": ["src/*"]}):
        for start in STARTS.values():
            group = subjects if subjects is not None else [Reference(), Tool()]
            if subjects is not None:
                group = [type(subject)() for subject in subjects]
            files: Dict[str, Optional[str]] = {S: "a", M: None, T: None}
            account, past, path = Account(), [], []
            for subject in group:
                subject.put(files)
            judge(files, account, past, path, False)
            for step in start:
                take(step, files, account, len(path) + 1)
                path.append(step)
                judge(files, account, past, path, False)
            walk(files, account, past, path, depth)
    return result


def text(result: Dict[str, Any]) -> str:
    out = ["Every history of up to {0} steps from {1} starting points; records {2}.".format(result["depth"], len(STARTS), result["records"]),
           "{0} histories, {1} readings checked.".format(result["histories"], result["readings"])]
    if not result["violations"]:
        out.append("No law broken by the reference or by the tool.")
    for key in sorted(result["violations"]):
        entry = result["shortest"][key]
        out += ["", "{0}: broken {1} times. Shortest history:".format(key, result["violations"][key])]
        out += ["  {0}. {1}".format(index + 1, line) for index, line in enumerate(entry["history"])] + ["  then: " + entry["what"]]
    return "\n".join(out)


def main(argv: Optional[List[str]] = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    depth, failed = int(args[0]) if args else 6, False
    for honest in (True, False):
        result = explore(depth if honest else max(1, depth - 1), honest)
        print(text(result) + "\n")
        failed = failed or bool(result["violations"])
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

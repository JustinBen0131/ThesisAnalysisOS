#!/usr/bin/env python3
"""Does the tool ever say "holds" for something that could not be reproduced, over years of simulated work?

This is a model, not a measurement. No real project ran, and nothing here is evidence of use by anyone.

Each simulated project has source files, derived files made from them by hidden recipes (some made from other
derived files, so conclusions sit several steps from the sources), checks that really read particular files, and
tasks. A seeded history then plays years of ordinary and awkward events against it: sources edited, derived files
rebuilt and recorded, a derived file edited by hand, records invalidated, checks run, tasks closed, reopened and
accepted by a person, checks weakened, replaced, added and removed, and the grouping of files redrawn.

Every step is applied twice: to the real tool, through the same functions a person or an agent calls, in a
throwaway home with real files and real commands, on a simulated clock; and to the reference in
`standing_reference.py`, which shares no code with the tool. After every step, every part of every task is read
three ways (see the reference for the definitions):

  tool        what `taos why` says now
  reference   what the best reading from the declared and recorded information is
  truth       what rebuilding everything from the sources and rerunning every check shows

and each disagreement is counted under one of these names. The first three must be zero for the laws to hold.

  false_holds    the tool says holds; the truth is that it cannot be reproduced           (laws L1, L2)
  false_stands   a closed task reads holds as a whole; it does not truly stand            (law L2)
  false_fails    the tool says a check fails; rerun on these files, it passes
  needless       the tool says not-holds; the reference and the truth both say holds      (law L3)
  lenient        the tool says holds; the reference, from the same records, does not      (law L5)
  moved          a reading changed at a step that only gave files some group already
                 claims one more name; counted for the tool and for the reference          (law L3)

Each false reading is filed by cause. "tool": the reference, with the same information, did not make the mistake,
so the rules are at fault. "declaration": the reference made it too, so no reading of the declared information can
avoid it; a recipe or a check read a file it never declared. The careful regime declares everything, so there the
"declaration" counts must be zero and any "tool" count is a defect. The loose regime leaves declarations out at set
rates and shows what incomplete declarations cost.

A history that produces a disagreement is cut down, step by step, to the shortest one that still produces it, and
stored with its seed so anyone can replay it.

  python3 evals/standing_futures.py              run and print
  python3 evals/standing_futures.py --verify     recompute and require the stored result
  python3 evals/standing_futures.py --write      store the result
  python3 evals/standing_futures.py --case 3     print one history
"""

from __future__ import annotations

import argparse
import contextlib
import fnmatch
import hashlib
import json
import random
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

REPO = Path(__file__).resolve().parents[1]
for entry in (str(REPO), str(Path(__file__).resolve().parent)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import standing_reference as reference  # noqa: E402

from taos_core import basis as basis_mod  # noqa: E402
from taos_core import gates as gates_mod  # noqa: E402
from taos_core import standing as standing_mod  # noqa: E402
from taos_core import store as store_mod  # noqa: E402
from taos_core import tasks as tasks_mod  # noqa: E402
from taos_core.paths import Paths  # noqa: E402
from taos_core.util import TaosError  # noqa: E402

SCHEMA = "taos.lab.standing_futures.v1"
RESULT = Path(__file__).resolve().parent / "results" / "standing_futures.json"
PARAMETERS = {"seed": 20261129, "histories": 24, "steps": 160, "shrink_plays": 160}
REGIMES = {
    # careful: every recipe and check declares everything it reads, the project says which files are its sources,
    # and nothing is recorded as built that was not just built. Some rebuilds are still never recorded.
    "careful": {"undeclared_read": 0.0, "undeclared_domain": 0.0, "record_after_build": 0.8, "sources": True, "claims": False},
    # loose: a share of recipes and checks leave one thing out, sources are not declared, rebuilds go unrecorded,
    # and now and then an agent records a derived file as built from the present inputs without rebuilding it
    "loose": {"undeclared_read": 0.35, "undeclared_domain": 0.35, "record_after_build": 0.7, "sources": False, "claims": True},
    # returning: careful, and now and then every file goes back to what it was some steps ago, as when an earlier
    # version of a project is checked out again. The records stay as they are.
    "returning": {"undeclared_read": 0.0, "undeclared_domain": 0.0, "record_after_build": 0.8, "sources": True, "claims": False,
                  "restore": 10},
}
SOURCES = ["data/*", "src/*", "notes/*"]
DOMAINS = {"data": ["data/*"], "src": ["src/*"], "out": ["out/*"]}       # notes/* belongs to no domain
WEIGHTS = (("edit", 20), ("comment", 6), ("spoil", 4), ("mend", 6), ("build", 16), ("record", 3), ("tamper", 3),
           ("invalidate", 2), ("finish", 12), ("run", 6), ("accept", 5), ("reopen", 3), ("task", 3), ("delete", 1),
           ("gate_weaken", 3), ("gate_replace", 2), ("gate_add", 2), ("gate_drop", 2), ("domain", 4))
HOURS = (1, 6, 24, 72, 240, 720)
FALSE = ("false_holds", "false_stands", "false_fails")
START = datetime(2027, 1, 1, tzinfo=timezone.utc)


# --------------------------------------------------------------------------------------------------------------
# A seeded project and its history
# --------------------------------------------------------------------------------------------------------------


def project(seed: int, regime: str, steps: int) -> Dict[str, Any]:
    """One project and one history, rebuilt exactly from the seed. The history is plain data: a list of steps."""
    rng, rates = random.Random("{0}:{1}".format(seed, regime)), REGIMES[regime]
    raws = ["data/r{0}.txt".format(n) for n in range(rng.randint(3, 5))]
    sources = ["src/s{0}.txt".format(n) for n in range(rng.randint(2, 3))]
    notes = ["notes/n0.txt"]
    recipes: Dict[str, Dict[str, Any]] = {}
    products: List[str] = []
    for n in range(rng.randint(3, 6)):
        pool = raws + sources + products                       # only earlier derived files: no loops
        reads = rng.sample(pool, rng.randint(1, min(3, len(pool))))
        if products and rng.random() < 0.6 and products[-1] not in reads:
            reads[0] = products[-1]                            # chains, so a conclusion sits several steps from a source
        declared = list(reads)
        if len(reads) > 1 and rng.random() < rates["undeclared_read"]:
            declared.remove(rng.choice(reads))
        name = "out/p{0}.txt".format(n)
        recipes[name] = {"reads": reads, "parts": [rng.choice(("all", "all", "body")) for _ in reads], "declared": declared}
        products.append(name)
    files = raws + sources + notes

    def gate(n: int) -> Dict[str, Any]:
        reads = rng.sample(sources + raws + products, rng.randint(1, 2))
        depends = None
        if rng.random() < 0.5:
            depends = sorted({path.split("/")[0] for path in reads})
            if len(depends) > 1 and rng.random() < rates["undeclared_domain"]:
                depends.remove(rng.choice(depends))
        return {"op": "gate", "name": "g{0}".format(n), "reads": reads, "depends_on": depends}

    history: List[Dict[str, Any]] = [{"op": "domain", "name": name, "patterns": patterns} for name, patterns in DOMAINS.items()]
    if rates["sources"]:
        history.append({"op": "sources", "patterns": SOURCES})
    history += [{"op": "write", "path": path, "text": "{0} v0#c0".format(path)} for path in files]
    gates = [gate(n) for n in range(rng.randint(1, 3))]
    history += gates
    tasks = ["T{0}".format(n) for n in range(rng.randint(2, 4))]
    history += [{"op": "task", "name": name} for name in tasks]
    live_gates, extra = {item["name"]: item for item in gates}, 0
    kinds, weights = [name for name, _ in WEIGHTS], [weight for _, weight in WEIGHTS]
    if rates.get("restore"):                                   # only this regime draws it, so the others replay as before
        kinds, weights = kinds + ["restore"], weights + [rates["restore"]]
    body = {path: "{0} v0".format(path) for path in files}
    for step in range(1, steps + 1):
        kind, hours = rng.choices(kinds, weights)[0], rng.choice(HOURS)
        add = lambda **fields: history.append(dict(fields, hours=hours))  # noqa: E731
        if kind in ("edit", "spoil", "mend"):
            path = rng.choice(files)
            body[path] = "{0} v{1}{2}".format(path, step, " " + reference.BAD if kind == "spoil" else "")
            add(op="write", path=path, text="{0}#c{1}".format(body[path], step))
        elif kind == "comment":                                # the bytes change; the part a "body" recipe reads does not
            path = rng.choice(files)
            add(op="write", path=path, text="{0}#c{1}".format(body[path], step))
        elif kind == "build":
            product = rng.choice(products)
            add(op="build", product=product)
            if rng.random() < rates["record_after_build"]:        # recorded only if the build really wrote it
                # where files go back, each derived file has one task that records its rebuilds, so a task meets
                # an earlier version of its own product again
                owner = tasks[products.index(product) % len(tasks)] if rates.get("restore") else rng.choice(tasks)
                history.append({"op": "record", "task": owner, "product": product, "honest": True})
        elif kind == "record":
            if rates["claims"]:                                # a claim nobody checked: recorded whatever is on disk
                add(op="record", task=rng.choice(tasks), product=rng.choice(products), honest=False)
        elif kind == "restore":
            add(op="restore", back=rng.randint(1, 60))
        elif kind == "tamper":
            add(op="tamper", product=rng.choice(products), text="edited by hand at step {0}".format(step))
        elif kind == "invalidate":
            add(op="invalidate", task=rng.choice(tasks), product=rng.choice(products))
        elif kind == "finish":
            task = rng.choice(tasks)
            add(op="run", task=task)
            history.append({"op": "close", "task": task})
        elif kind in ("run", "accept", "reopen"):
            add(op=kind, task=rng.choice(tasks))
        elif kind == "task":
            tasks.append("T{0}".format(len(tasks)))
            add(op="task", name=tasks[-1])
        elif kind == "delete":
            add(op="delete", path=rng.choice(raws + notes))
        elif kind == "gate_weaken" and live_gates:             # the same name, reading less: an empty check always passes
            name = rng.choice(sorted(live_gates))
            live_gates[name] = dict(live_gates[name], reads=live_gates[name]["reads"][:-1])
            add(**live_gates[name])
        elif kind == "gate_replace" and live_gates:
            name = rng.choice(sorted(live_gates))
            live_gates[name] = dict(gate(0), name=name)
            add(**live_gates[name])
        elif kind == "gate_add":
            new = gate(len(live_gates) + step)
            live_gates[new["name"]] = new
            add(**new)
        elif kind == "gate_drop" and live_gates:
            name = rng.choice(sorted(live_gates))
            del live_gates[name]
            add(op="gate", name=name, reads=None, depends_on=None)
        elif kind == "domain":                                  # redraw the grouping: sometimes of files already claimed
            extra += 1
            add(op="domain", name="extra{0}".format(extra), patterns=[rng.choice(("out/p0*", "src/s0*", "notes/*", "none/*"))])
    return {"seed": seed, "regime": regime, "recipes": recipes, "history": history}


# --------------------------------------------------------------------------------------------------------------
# The real tool, in a throwaway home, on a simulated clock
# --------------------------------------------------------------------------------------------------------------


def command(reads: List[str]) -> str:
    """A check that really reads its files: it fails when one is missing or contains the word BAD."""
    names = " ".join(shlex.quote(path) for path in reads)
    return 'for f in {0}; do [ -f "$f" ] || exit 1; grep -q {1} "$f" && exit 1; done; exit 0'.format(names, reference.BAD) \
        if reads else "exit 0"


class Clock:
    """Time for taos_core while a history plays: every record is stamped by it, so a few hundred steps span years."""

    def __init__(self) -> None:
        self.moment = START

    def advance(self, hours: float) -> None:
        self.moment += timedelta(hours=hours, seconds=1)

    @contextlib.contextmanager
    def installed(self) -> Iterator[None]:
        clock = self

        class Simulated(datetime):
            @classmethod
            def now(cls, tz: Any = None) -> datetime:  # type: ignore[override]
                return clock.moment if tz is None else clock.moment.astimezone(tz)

        kept = (store_mod.datetime, basis_mod.datetime)
        store_mod.datetime = basis_mod.datetime = Simulated  # type: ignore[misc]
        try:
            yield
        finally:
            store_mod.datetime, basis_mod.datetime = kept  # type: ignore[misc]


class Subject:
    def __init__(self, folder: Path) -> None:
        self.ws, home = folder / "ws", folder / "home"
        self.ws.mkdir()
        (home / ".taos").mkdir(parents=True)
        self.paths = Paths(home)
        self.store = tasks_mod.TaskStore(self.paths)
        self.ids: Dict[str, str] = {}
        self.configure({}, {})

    def configure(self, gates: Dict[str, Dict[str, Any]], domains: Dict[str, List[str]],
                  sources: Optional[List[str]] = None) -> None:
        listed = [dict({"name": name, "command": command(gate["reads"])},
                       **({"depends_on": gate["depends_on"]} if gate["depends_on"] is not None else {}))
                  for name, gate in sorted(gates.items())]
        self.paths.config_file.write_text(json.dumps({
            "schema": "TAOS_CONFIG_V1", "agents": ["codex", "claude"], "project": {"prefix": "LAB", "name": "lab"},
            "workspaces": [{"name": "ws", "path": str(self.ws), "primary": True, "agent": "any"}],
            "gates": listed, "basis": dict({"domains": domains} if domains else {},
                                           **({"sources": sources} if sources is not None else {}))}), encoding="utf-8")

    def put(self, path: str, text: Optional[str]) -> None:
        target = self.ws / path
        if text is None:
            target.unlink()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")

    def task(self, name: str) -> None:
        self.ids[name] = self.store.create(title=name, actor="codex")["id"]

    def does(self, kind: str, task: str, product: Optional[str] = None, declared: Optional[List[str]] = None) -> bool:
        """One recorded act. False when the tool refuses it in its own words; any other error is a crash and is raised."""
        key = self.ids[task]
        try:
            if kind == "run":
                gates_mod.run(self.paths, task_id=key, agent="codex")
            elif kind == "record":
                self.store.add_evidence(key, str(product), "codex", depends_on=declared)
            elif kind == "invalidate":
                self.store.invalidate_artifact(key, str(product), "a person doubts it", "claude")
            elif kind == "close":
                self.store.transition(key, "done", "the work is finished", "codex", evidence="the simulated work")
            elif kind == "reopen":
                self.store.transition(key, "next", "it is taken up again", "claude", reopen=True)
            elif kind == "accept":
                self.store.accept(key, "human")
        except TaosError:
            return False
        return True

    def view(self, task: str, snaps: Dict[str, Any]) -> Dict[str, Any]:
        found = standing_mod.of_task(self.paths, self.ids[task], snaps)
        parts: Dict[str, str] = {}
        reasons: Dict[str, str] = {}
        for part in found["parts"]:
            key = part["kind"] if part["kind"] in ("closure", "acceptance") else "{0}:{1}".format(part["kind"], part["name"])
            state = reference.worst([parts[key], part["state"]]) if key in parts else part["state"]
            if key not in parts or state != parts[key] or state == part["state"]:
                reasons[key] = part["reason"]
            parts[key] = state
        return {"closed": found["closed"], "state": found["state"], "parts": parts, "reasons": reasons}


# --------------------------------------------------------------------------------------------------------------
# Playing a history through both, and judging every step
# --------------------------------------------------------------------------------------------------------------


def apply(op: Dict[str, Any], world: reference.World, subject: Subject) -> None:
    """One step, applied to the reference and to the tool. A step that cannot apply (its file or task is not there)
    does nothing in either, so a history with steps removed is still a history."""
    kind = op["op"]
    if kind == "write":
        world.files[op["path"]] = op["text"]
        subject.put(op["path"], op["text"])
    elif kind == "delete":
        if op["path"] in world.files:
            del world.files[op["path"]]
            subject.put(op["path"], None)
    elif kind in ("build", "tamper"):
        text = world.build(op["product"]) if kind == "build" else (op["text"] if op["product"] in world.files else None)
        if text is not None:
            world.files[op["product"]] = text
            subject.put(op["product"], text)
    elif kind == "restore":                                    # the files go back; nothing is rebuilt or recorded
        then = world.earlier(op["back"])
        for path in sorted(set(world.files) | set(then)) if then is not None else []:
            if world.files.get(path) != then.get(path):
                if path in then:
                    world.files[path] = then[path]
                else:
                    del world.files[path]
                subject.put(path, then.get(path))
    elif kind == "gate":
        if op["reads"] is None:
            world.gates.pop(op["name"], None)
        else:
            world.gates[op["name"]] = {"reads": list(op["reads"]), "depends_on": op["depends_on"]}
        subject.configure(world.gates, world.domains, world.sources)
    elif kind == "domain":
        world.domains[op["name"]] = list(op["patterns"])
        subject.configure(world.gates, world.domains, world.sources)
    elif kind == "sources":
        world.sources = list(op["patterns"])
        subject.configure(world.gates, world.domains, world.sources)
    elif kind == "task":
        if op["name"] not in world.tasks:
            world.task(op["name"])
            subject.task(op["name"])
    elif op.get("task") in world.tasks:
        task, product = op["task"], op.get("product")
        if kind == "record":
            true = world.files.get(product) is not None and world.files.get(product) == world.build(product)
            if (true or (not op.get("honest", True) and product in world.files)) and \
                    subject.does("record", task, product, world.recipes[product]["declared"]):
                world.log_record(task, product)
        elif kind == "invalidate":
            if product in world.refs(task) and subject.does("invalidate", task, product):
                world.log_invalidation(task, product)
        elif subject.does(kind, task):
            {"run": world.log_run, "close": world.log_closure, "reopen": world.log_reopen,
             "accept": world.log_acceptance}[kind](task)


def judge(world: reference.World, subject: Subject) -> List[Dict[str, Any]]:
    """Every part of every task, read three ways. One row for each disagreement that matters."""
    rows: List[Dict[str, Any]] = []
    snaps: Dict[str, Any] = {}

    def row(kind: str, task: str, part: str, tool: str, ref: str, reason: str) -> None:
        cause = "" if kind == "needless" else "tool" if ref != tool else "declaration"
        rows.append({"kind": kind, "cause": cause, "task": task, "part": part, "tool": tool, "reference": ref, "reason": reason})

    for task in sorted(world.tasks):
        tool, ref, truth = subject.view(task, snaps), world.view(task), world.truth(task)
        for part in sorted(set(tool["parts"]) | set(ref["parts"])):
            said, should, real = tool["parts"].get(part), ref["parts"].get(part), truth["parts"].get(part)
            reason = tool["reasons"].get(part, "")
            if said is None or should is None:
                rows.append({"kind": "shape", "cause": "tool", "task": task, "part": part, "tool": str(said),
                             "reference": str(should), "reason": reason})
            elif said == reference.HOLDS and real is False:
                row("false_holds", task, part, said, should, reason)
            elif said == reference.FAILS and real is True:
                row("false_fails", task, part, said, should, reason)
            elif said != reference.HOLDS and should == reference.HOLDS and real is True:
                row("needless", task, part, said, should, reason)
            elif said == reference.HOLDS and should != reference.HOLDS:
                row("lenient", task, part, said, should, reason)
        if tool["closed"] and tool["state"] == reference.HOLDS and not truth["stands"]:
            row("false_stands", task, "task", tool["state"], ref["state"], "")
    return rows


def regroups(op: Dict[str, Any], world: reference.World) -> bool:
    """Does this step only give files that some group already claims one more name? Then no byte changes, and
    neither does the set of files anything was filed under, so by L3 no reading may move."""
    if op["op"] != "domain" or op["name"] in world.domains:
        return False
    unclaimed = [path for path in world.files if not any(world.inside(path, name) for name in world.domains)]
    return not any(fnmatch.fnmatchcase(path, pattern) for path in unclaimed for pattern in op["patterns"])


def readings(world: reference.World, subject: Subject) -> Dict[str, Tuple[Dict[str, str], Dict[str, str]]]:
    snaps: Dict[str, Any] = {}
    return {task: (subject.view(task, snaps)["parts"], world.view(task)["parts"]) for task in sorted(world.tasks)}


def moved(before: Dict[str, Any], after: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Every reading that is not what it was one step ago, for the tool and for the reference."""
    rows: List[Dict[str, Any]] = []
    for task in sorted(before):
        for index, who in enumerate(("tool", "reference")):
            for part, was in sorted(before[task][index].items()):
                if after[task][index].get(part) != was:
                    rows.append({"kind": "moved", "cause": who, "task": task, "part": part,
                                 "tool": str(after[task][0].get(part)), "reference": str(after[task][1].get(part)),
                                 "reason": "the {0} read {1} before the files were regrouped".format(who, was)})
    return rows


def name_of(row: Dict[str, Any]) -> str:
    """The class a disagreement is counted under: what kind, why, and on which sort of part."""
    return "/".join(item for item in (row["kind"], row["cause"], row["part"].split(":")[0]) if item)


def play(case: Dict[str, Any], history: Optional[List[Dict[str, Any]]] = None, only_last: bool = False) -> List[Dict[str, Any]]:
    """Play a history through the tool and the reference. Returns every disagreement, each with the step it was
    seen at. A disagreement that persists is reported at every step it persists and marked `new` on its first."""
    history = case["history"] if history is None else history
    folder = Path(tempfile.mkdtemp(prefix="taos-futures-"))
    world, clock, found, before = reference.World(case["recipes"]), Clock(), [], set()
    try:
        subject = Subject(folder)
        with clock.installed():
            for index, op in enumerate(history):
                clock.advance(op.get("hours", 1))
                world.step()
                try:
                    read = not only_last or index == len(history) - 1
                    before_it = readings(world, subject) if read and regroups(op, world) else None
                    apply(op, world, subject)
                    world.remember()
                    rows = judge(world, subject) if read else []
                    if before_it is not None:
                        rows += moved(before_it, readings(world, subject))
                except Exception as error:  # noqa: BLE001  (the tool raising anything but its own refusal is a finding)
                    rows = [{"kind": "crash", "cause": "tool", "task": str(op.get("task", "")), "part": "crash",
                             "tool": type(error).__name__, "reference": "", "reason": str(error)[:200]}]
                seen = {(name_of(item), item["task"], item["part"]) for item in rows}
                for item in rows:
                    found.append(dict(item, step=index, new=(name_of(item), item["task"], item["part"]) not in before))
                before = seen
                if any(item["kind"] == "crash" for item in rows):
                    break
    finally:
        shutil.rmtree(str(folder), ignore_errors=True)
    return found


def shrink(case: Dict[str, Any], wanted: str, step: int, plays: int) -> Dict[str, Any]:
    """The shortest history that still ends in a disagreement of this class: cut after its first sighting, then
    remove ever smaller runs of steps while it still appears on the last step. `plays` bounds the work."""
    history, used = case["history"][:step + 1], 0

    def still(candidate: List[Dict[str, Any]]) -> bool:
        nonlocal used
        used += 1
        return any(name_of(item) == wanted for item in play(case, candidate, only_last=True))

    size = max(1, (len(history) - 1) // 2)
    while size >= 1 and used < plays:
        start, removed = 0, False
        while start < len(history) - 1 and used < plays:      # the last step is the one the disagreement is read after
            candidate = history[:start] + history[min(start + size, len(history) - 1):]
            if len(candidate) < len(history) and still(candidate):
                history, removed = candidate, True
            else:
                start += size
        size = size // 2 if not removed or size > 1 else (1 if removed else 0)
        if size == 1 and not removed:
            break
    last = [item for item in play(case, history, only_last=True) if name_of(item) == wanted]
    used_files = {path for op in history for path in [op.get("path"), op.get("product")] + list(op.get("reads") or []) if path}
    recipes = {name: recipe for name, recipe in case["recipes"].items()
               if name in used_files or any(name in case["recipes"][other]["reads"] for other in used_files if other in case["recipes"])}
    return {"seed": case["seed"], "regime": case["regime"], "steps": len(history), "plays": used, "minimal": used < plays,
            "history": [{key: value for key, value in op.items() if key != "hours"} for op in history],
            "recipes": recipes, "sighting": last[0] if last else None}


# --------------------------------------------------------------------------------------------------------------
# The run
# --------------------------------------------------------------------------------------------------------------


def revision() -> Dict[str, Any]:
    """The exact code that was tested: the commit, a mark of the tool's files as they are on disk, and a mark of
    the bench itself, so that a stored result goes out of date when either the tool or the bench changes."""
    def git(*args: str) -> str:
        try:
            return subprocess.run(["git", "-C", str(REPO)] + list(args), capture_output=True, text=True, timeout=30).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""
    digest = hashlib.sha256()
    for path in sorted((REPO / "taos_core").glob("*.py")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes())
    lab = hashlib.sha256()                    # the bench is part of what was tested: this file and its reference
    for path in sorted((Path(__file__).resolve(), Path(reference.__file__).resolve())):
        lab.update(path.name.encode() + b"\0" + path.read_bytes())
    return {"commit": git("rev-parse", "HEAD"), "taos_core_sha256": digest.hexdigest(), "lab_sha256": lab.hexdigest(),
            "uncommitted_taos_core": bool(git("status", "--porcelain", "--", "taos_core"))}


def build(parameters: Dict[str, Any], say: Any = None) -> Dict[str, Any]:
    regimes: Dict[str, Any] = {}
    examples: Dict[str, Dict[str, Any]] = {}
    began = time.time()
    for regime in sorted(REGIMES):
        counts: Dict[str, int] = {}
        starts: Dict[str, int] = {}
        hit = set()
        steps = judged = 0
        for number in range(parameters["histories"]):
            case = project(parameters["seed"] + number, regime, parameters["steps"])
            found = play(case)
            steps += len(case["history"])
            for item in found:
                name = name_of(item)
                counts[name] = counts.get(name, 0) + 1
                starts[name] = starts.get(name, 0) + (1 if item["new"] else 0)
                hit.add((name, number))
                key = "{0}:{1}".format(regime, name)
                if key not in examples:
                    examples[key] = {"case": case, "name": name, "step": item["step"]}
            if say:
                say("  {0} {1:>3}/{2}  {3} disagreement(s)".format(regime, number + 1, parameters["histories"], len(found)))
        regimes[regime] = {"histories": parameters["histories"], "steps": steps,
                           "readings": {name: {"task_steps": counts[name], "times_it_began": starts[name],
                                               "histories": len({n for label, n in hit if label == name})} for name in sorted(counts)}}
    shrunk = {}
    for key in sorted(examples):
        entry = examples[key]
        if say:
            say("  shrinking {0}".format(key))
        shrunk[key] = shrink(entry["case"], entry["name"], entry["step"], parameters["shrink_plays"])
    careful = regimes["careful"]["readings"]
    laws = {
        "L1 reproducible: a derived file that reads holds is current (careful regime)":
            sum(row["task_steps"] for name, row in careful.items() if name.startswith("false_holds") and name.endswith("artifact")),
        "L2 criteria-bound: a closed task that reads holds truly stands (careful regime)":
            sum(row["task_steps"] for name, row in careful.items() if name.startswith(("false_stands", "false_holds"))
                and not name.endswith("artifact")),
        "L3 stable: nothing reads worse than the reference while the truth holds, or moves on a regrouping (careful regime)":
            sum(row["task_steps"] for name, row in careful.items() if name.startswith(("needless", "moved"))),
        "L4 returning: a project that goes back to an earlier state reads as that state read (returning regime)":
            sum(row["task_steps"] for row in regimes["returning"]["readings"].values()),
        "L5 doubt binds: the tool never reads holds where the reference does not (every regime)":
            sum(row["task_steps"] for regime in regimes.values() for name, row in regime["readings"].items() if name.startswith("lenient")),
        "no crash, no missing part, no false failure (every regime)":
            sum(row["task_steps"] for regime in regimes.values() for name, row in regime["readings"].items()
                if name.startswith(("crash", "shape", "false_fails"))),
    }
    return {"schema": SCHEMA, "note": "A model, not a measurement: seeded synthetic histories against the real tool.",
            "parameters": dict(parameters), "regimes_tested": REGIMES, "revision": revision(), "violations": laws,
            "regimes": regimes, "shortest_histories": shrunk, "seconds": round(time.time() - began, 1)}


def comparable(result: Dict[str, Any]) -> Dict[str, Any]:
    """What must be identical when the same code replays the same seeds: everything but the clock and the commit name."""
    kept = {key: value for key, value in result.items() if key not in ("seconds", "revision")}
    kept["taos_core_sha256"] = result["revision"]["taos_core_sha256"]
    kept["lab_sha256"] = result["revision"].get("lab_sha256")
    kept["shortest_histories"] = {key: {name: value for name, value in entry.items() if name != "plays"}
                                  for key, entry in result["shortest_histories"].items()}
    return kept


def text(result: Dict[str, Any]) -> str:
    out = ["Standing over simulated futures: a model, not a measurement.",
           "{0} histories of {1} steps per regime, seed {2}, taos_core {3}{4}".format(
               result["parameters"]["histories"], result["parameters"]["steps"], result["parameters"]["seed"],
               result["revision"]["commit"][:8] or "?", " with uncommitted changes" if result["revision"]["uncommitted_taos_core"] else ""), ""]
    out += ["  {0:>6}  {1}".format(count, law) for law, count in result["violations"].items()]
    for regime, found in sorted(result["regimes"].items()):
        out += ["", "{0}: {1} steps".format(regime, found["steps"])]
        out += ["  {0:<34} {1:>6} task-steps, began {2:>4} times, in {3:>3} histories".format(
            name, row["task_steps"], row["times_it_began"], row["histories"]) for name, row in found["readings"].items()] or ["  no disagreement"]
    for key, entry in sorted(result["shortest_histories"].items()):
        out += ["", "{0}: shortest history found, {1} steps (seed {2}{3})".format(
            key, entry["steps"], entry["seed"], "" if entry["minimal"] else "; the search was cut off")]
        out += ["    " + json.dumps(op, sort_keys=True) for op in entry["history"]]
        if entry["sighting"]:
            seen = entry["sighting"]
            out.append("    -> {0} {1}: the tool says {2}, the reference says {3}. {4}".format(
                seen["task"], seen["part"], seen["tool"], seen["reference"] or "nothing", seen["reason"]))
    return "\n".join(out)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true", help="store the result")
    parser.add_argument("--verify", action="store_true", help="recompute and require the stored result, for the same tool code")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    parser.add_argument("--histories", type=int, default=PARAMETERS["histories"], help="histories per regime (default %(default)s)")
    parser.add_argument("--steps", type=int, default=PARAMETERS["steps"], help="steps per history (default %(default)s)")
    parser.add_argument("--seed", type=int, default=PARAMETERS["seed"], help="seed (default %(default)s)")
    parser.add_argument("--shrink-plays", type=int, default=PARAMETERS["shrink_plays"], help="replays allowed per shortest history")
    parser.add_argument("--result", type=Path, default=RESULT, help="the stored result (default results/%s)" % RESULT.name)
    parser.add_argument("--case", type=int, help="print one history, rebuilt from the seed")
    parser.add_argument("--regime", choices=sorted(REGIMES), default="careful", help="with --case: which regime")
    parser.add_argument("--quiet", action="store_true", help="no progress lines")
    args = parser.parse_args(argv)
    if args.case is not None:
        print(json.dumps(project(args.seed + args.case, args.regime, args.steps), indent=1, sort_keys=True))
        return 0
    parameters = {"seed": args.seed, "histories": args.histories, "steps": args.steps, "shrink_plays": args.shrink_plays}
    progress = None if args.quiet or args.json else (lambda line: print(line, file=sys.stderr, flush=True))
    result = build(parameters, progress)
    if args.verify:
        stored = json.loads(args.result.read_text(encoding="utf-8")) if args.result.is_file() else None
        if stored is None or comparable(stored) != comparable(result):
            print("The stored result at {0} is not what this code produces from these seeds.".format(args.result), file=sys.stderr)
            return 1
    if args.write:
        args.result.write_text(json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=1, sort_keys=True) if args.json else text(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())

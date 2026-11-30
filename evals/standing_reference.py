#!/usr/bin/env python3
"""The reference for standing: what every record should read, worked out from the definitions alone.

This file imports nothing from taos_core and shares no code with it. It is a deliberately plain evaluator: it keeps
the whole history in memory and recomputes every answer from the start each time it is asked. It is slow on purpose.
`standing_futures.py` drives it beside the real tool through the same seeded history and compares the two.

It answers two different questions about the same simulated project, and they are never merged.

TRUTH, which only a simulation can know. The simulation fixes how every derived file is really made (its recipe)
and what every check really reads. So it can do what no tool can do on real work: rebuild everything from the
sources as they are now, and rerun every check, and see.

  a derived file is CURRENT      its bytes are exactly what rebuilding from the present sources gives, where every
                                 derived input is rebuilt first
  a check PASSES                 its real command, run on the present files, exits 0
  a closed task TRULY STANDS     every check configured today passes, every check it was closed under passes,
                                 every derived file it recorded is current, and what a person accepted is unchanged

REFERENCE, which a tool could know. It uses only what was declared and recorded: the inputs a record named, the
bytes kept with it, the checks in force when a task was closed. It is the best answer available without the hidden
recipe, in the four words the tool prints: holds, unknown, stale, fails.

Five laws tie the two together. Each is stated with the assumptions it needs, and `standing_futures.py` counts
violations of each on every step of every history.

  L1  Reproducible.   A derived file whose record reads holds is current.
                      Needs: (A1) every file its recipe reads was declared; (A2) the record was true when made:
                      the file really was built from those inputs; (A3) origin: every input is either a true
                      source or a derived file that has been recorded as one. A3 cannot be seen in the files:
                      two histories with the same records differ only in whether an unrecorded input was itself
                      derived. A project that declares which files are its sources turns A3 into a rule: an
                      input that is neither a declared source nor a recorded derived file reads unknown.
  L2  Criteria-bound. A closed task that reads holds truly stands.
                      Needs: A1 for its derived files, and (A1c) every check reads only what it declared.
  L3  Stable.         A change that alters nothing a record was filed under (no byte of those files, and not
                      which files they are) and no check it names leaves its reading as it was. A check that names
                      its groups of files is filed under those files and under the files no group claims; a check
                      that names none is filed under every file. So giving files already claimed a second name
                      changes nothing, and claiming a file nobody claimed changes what the second set is.
  L4  Returning.      When every file is again what it was at an earlier step, and nothing was doubted in between,
                      every derived file that read holds then reads holds now. Records made in between take
                      nothing away.
  L5  Doubt binds.    After a version of a file is doubted, nothing reads holds on the strength of a record of
                      that version made before the doubt: not the task that was asked, not another task that
                      recorded the same bytes, not a file built from them. Each task's reading comes back when
                      that task records the version again.

The rules the reference applies, each one sentence:

  check      A result belongs to the bytes it tested and to the exact check that ran. It answers for any task
             that asks the same check of the same bytes. Otherwise the task's own last run says what moved:
             the check itself (stale), a file it declared (stale), or only a file nobody declared (unknown).
  product    A record of a derived file stands while the file is the bytes that were recorded, every declared
             input is the bytes it was built from, and every input that is itself a recorded derived file is
             vouched for by a record of those same bytes that stands. Followed all the way down.
  vouching   Any standing record of the same bytes vouches, so an input changed and changed back needs no rebuild,
             and a rebuild that produces the same bytes restores everything built on them. A record made no later
             than an invalidation of those bytes does not vouch. A derived file whose consumed bytes nobody
             recorded is a gap: unknown. So is an input of no recorded origin, once sources are declared.
             Support must end at a source: records that only vouch for each other vouch for nothing (unknown).
  word       A task's word on a version of a file is its records of those bytes that no doubt reaches. The latest
             of them says which inputs the version was built from; recording the same bytes with another list
             corrects the list. Its other records that name the same inputs are as good a witness, so the
             version stands for the task when any one of them stands. A task reads a file by its word on the
             version the file is now, so a file that goes back to a version the task recorded reads as that
             record reads. A version the task never recorded reads stale: the file has changed.
  doubt      A doubt is about a version of a file: the one the task's reading is about, which is the version the
             file is now when the task recorded it, and otherwise the version of its latest record. It reaches
             every record of that version made no later, whichever task made it.
  closure    A closed task was closed under particular checks. A check still configured answers for itself. A
             check since removed or changed still covers the closure while the bytes it passed on are the same;
             once they move, the closure is stale (a file it declared) or unknown (a file nobody declared).
  acceptance A person accepted one version: the same files with the same bytes, however they are grouped.

Nothing here is new logic. Rebuilding from sources as the meaning of "current" is the build-system definition of a
correct build (Mokhov, Mitchell and Peyton Jones, 2018); following support down to the sources is truth maintenance
(Doyle, 1979); several standing records for one set of bytes is a store of verifying traces.
"""

from __future__ import annotations

import fnmatch
import hashlib
from typing import Any, Dict, Iterable, List, Optional, Tuple

HOLDS, UNKNOWN, STALE, FAILS = "holds", "unknown", "stale", "fails"
ORDER = (HOLDS, UNKNOWN, STALE, FAILS)      # mildest first
BAD = "BAD"                                 # a file containing this word makes every check that reads it fail


def worst(states: Iterable[str]) -> str:
    found = list(states)
    return max(found, key=ORDER.index) if found else HOLDS


def best(states: Iterable[str]) -> str:
    return min(states, key=ORDER.index)


def mark(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def made(product: str, recipe: Dict[str, Any], texts: List[Optional[str]]) -> Optional[str]:
    """What a recipe makes from the texts of the files it reads. None when one of them is not there.

    A read marked "body" uses only what comes before the first '#', so an edit after it changes the input's bytes
    and not the product: the case where a careful tool must say stale and a rebuild then shows nothing moved.
    """
    if any(text is None for text in texts):
        return None
    used = [text.split("#", 1)[0] if part == "body" else text for text, part in zip(texts, recipe["parts"])]
    return "{0} <- {1}".format(product, " ".join(mark(text) for text in used))


class World:
    """One simulated project: its present files and settings, its hidden recipes, and every record ever made."""

    def __init__(self, recipes: Dict[str, Dict[str, Any]]):
        self.recipes = recipes                    # hidden truth: product -> {"reads", "parts", "declared"}
        self.files: Dict[str, str] = {}
        self.gates: Dict[str, Dict[str, Any]] = {}    # name -> {"reads": [...], "depends_on": [...] or None}
        self.domains: Dict[str, List[str]] = {}
        self.sources: Optional[List[str]] = None  # patterns of the files declared to be sources, when declared
        self.tasks: Dict[str, Dict[str, Any]] = {}
        self.runs: List[Dict[str, Any]] = []      # every check result, oldest first
        self.records: List[Dict[str, Any]] = []   # every record of a derived file, oldest first
        self.tick = 0
        self.batch = 0
        self.past: List[Dict[str, str]] = []      # the files as they stood after each step, oldest first

    # -- what happened -------------------------------------------------------------------------------------

    def step(self) -> None:
        self.tick += 1

    def task(self, name: str) -> None:
        self.tasks[name] = {"closure": None, "accepted": None}

    def remember(self) -> None:
        self.past.append(dict(self.files))

    def earlier(self, back: int) -> Optional[Dict[str, str]]:
        """The files as they stood `back` steps before the last one remembered. The records are not part of it."""
        return dict(self.past[max(0, len(self.past) - 1 - back)]) if self.past else None

    def build(self, product: str) -> Optional[str]:
        """The text a real rebuild writes now, from the files as they are (not from clean sources)."""
        recipe = self.recipes[product]
        return made(product, recipe, [self.files.get(path) for path in recipe["reads"]])

    def log_run(self, task: str) -> None:
        self.batch += 1
        for name, gate in sorted(self.gates.items()):
            self.runs.append({"task": task, "batch": self.batch, "name": name, "identity": identity(gate),
                              "scope": self.scope(gate["depends_on"]), "passed": self.passes(gate["reads"])})

    def log_record(self, task: str, product: str) -> None:
        declared = self.recipes[product]["declared"]
        self.records.append({"task": task, "ref": product, "at": self.tick, "product": self.files[product],
                             "inputs": {path: self.files.get(path) for path in declared}, "invalidated": None})

    def log_invalidation(self, task: str, product: str) -> None:
        mine = [record for record in self.records if record["task"] == task and record["ref"] == product]
        same = [record for record in mine if record["product"] == self.files.get(product)]
        (same or mine)[-1]["invalidated"] = self.tick

    def log_closure(self, task: str) -> None:
        self.tasks[task]["closure"] = {"at": self.tick, "criteria": {
            name: {"identity": identity(gate), "reads": list(gate["reads"]), "depends_on": gate["depends_on"],
                   "scope": self.scope(gate["depends_on"])} for name, gate in self.gates.items()}}

    def log_reopen(self, task: str) -> None:
        self.tasks[task]["closure"] = None

    def log_acceptance(self, task: str) -> None:
        self.tasks[task]["accepted"] = {"at": self.tick, "files": dict(self.files)}

    # -- truth: rebuild and rerun --------------------------------------------------------------------------

    def passes(self, reads: List[str]) -> bool:
        return all(self.files.get(path) is not None and BAD not in self.files[path] for path in reads)

    def clean(self, path: str) -> Optional[str]:
        """The bytes this file would have if everything derived were rebuilt from the present sources."""
        recipe = self.recipes.get(path)
        if recipe is None:
            return self.files.get(path)
        return made(path, recipe, [self.clean(read) for read in recipe["reads"]])

    def current(self, product: str) -> bool:
        return self.files.get(product) is not None and self.files.get(product) == self.clean(product)

    def truth(self, task: str) -> Dict[str, Any]:
        mine, parts = self.tasks[task], {}
        for name, gate in self.gates.items():
            parts["check:" + name] = self.passes(gate["reads"])
        for ref in self.refs(task):
            parts["artifact:" + ref] = self.current(ref)
        if mine["closure"]:                                        # a check still configured is its own part above
            asked = {identity(gate) for gate in self.gates.values()}
            parts["closure"] = all(self.passes(was["reads"]) for was in mine["closure"]["criteria"].values()
                                   if was["identity"] not in asked)
            if mine["accepted"]:
                parts["acceptance"] = self.files == mine["accepted"]["files"]
        return {"parts": parts, "stands": all(parts.values())}

    # -- reference: the best reading from what was declared and recorded -----------------------------------

    def inside(self, path: str, domain: str) -> bool:
        return any(fnmatch.fnmatchcase(path, pattern) for pattern in self.domains.get(domain, []))

    def scope(self, depends_on: Optional[List[str]]) -> Dict[str, Dict[str, str]]:
        """The bytes a check's result is filed under: the files of the domains it names, and separately the files
        no domain claims. A check that names no domain is filed under every file."""
        if depends_on is None:
            return {"own": dict(self.files), "outside": {}}
        own = {path: text for path, text in self.files.items() if any(self.inside(path, name) for name in depends_on)}
        outside = {path: text for path, text in self.files.items()
                   if not any(self.inside(path, name) for name in self.domains)}
        return {"own": own, "outside": outside}

    def moved(self, was: Dict[str, Dict[str, str]], depends_on: Optional[List[str]]) -> str:
        now = self.scope(depends_on)
        return HOLDS if now == was else STALE if now["own"] != was["own"] else UNKNOWN

    def check(self, task: str, name: str) -> str:
        gate = self.gates[name]
        if any(domain not in self.domains for domain in gate["depends_on"] or []):
            return UNKNOWN                                         # it names a group of files nobody has defined
        same, now = identity(gate), self.scope(gate["depends_on"])
        for run in reversed(self.runs):
            if run["identity"] == same and run["scope"] == now:
                return HOLDS if run["passed"] else FAILS
        mine = [run for run in self.runs if run["task"] == task]
        if not mine:
            return UNKNOWN
        last = [run for run in mine if run["batch"] == mine[-1]["batch"]]
        hit = ([run for run in last if run["name"] == name] or [run for run in last if run["identity"] == same] or [None])[0]
        if hit is None:
            return UNKNOWN
        if hit["identity"] != same:
            return STALE
        return self.moved(hit["scope"], gate["depends_on"])

    def refs(self, task: str) -> List[str]:
        seen: List[str] = []
        for record in self.records:
            if record["task"] == task and record["ref"] not in seen:
                seen.append(record["ref"])
        return seen

    def word(self, task: str, ref: str, text: Optional[str]) -> List[Dict[str, Any]]:
        """One task's word on one version of a file: its records of those bytes that no doubt reaches and that name
        the same inputs as the latest of them."""
        same = [record for record in self.records if record["ref"] == ref and record["product"] == text]
        cut = max([record["invalidated"] for record in same if record["invalidated"] is not None] or [-1])
        live = [record for record in same if record["task"] == task and record["invalidated"] is None and record["at"] > cut]
        return [record for record in live if sorted(record["inputs"]) == sorted(live[-1]["inputs"])]

    def own(self, task: str, ref: str) -> str:
        """What a task's records say of a file as it is now."""
        now = self.files.get(ref)
        if now is None or not any(record["task"] == task and record["ref"] == ref and record["product"] == now
                                  for record in self.records):
            return STALE                                           # gone, or a version this task never recorded
        word = self.word(task, ref, now)
        return best(self.product(record) for record in word) if word else STALE   # in doubt, and not recorded since

    def product(self, record: Dict[str, Any], above: Tuple[int, ...] = ()) -> str:
        if record["invalidated"] is not None:
            return STALE
        if self.files.get(record["ref"]) != record["product"]:
            return STALE                                           # the file is no longer the bytes that were recorded
        states = [HOLDS]
        for path, was in sorted(record["inputs"].items()):
            if was is None:
                states.append(UNKNOWN)                             # it could not be read when this was recorded
            elif self.files.get(path) != was:
                states.append(STALE)
            else:
                states.append(self.vouched(path, was, above + (id(record),)))
        return worst(states)

    def vouched(self, path: str, text: str, above: Tuple[int, ...]) -> str:
        known = [record for record in self.records if record["ref"] == path]
        if not known:                                              # nobody ever recorded this file as derived
            declared = self.sources is None or any(fnmatch.fnmatchcase(path, pattern) for pattern in self.sources)
            return HOLDS if declared else UNKNOWN                  # a source, or a file of no recorded origin
        same = [record for record in known if record["product"] == text]
        if not same:
            return UNKNOWN                                         # a derived file, and these bytes were never recorded
        words = [record for task in sorted({record["task"] for record in same}) for record in self.word(task, path, text)]
        if not words:
            return STALE                                           # this version is in doubt, and nobody recorded it since
        # A record met again while it is being judged rests on itself: it vouches for nothing on this path.
        return best(UNKNOWN if id(record) in above else self.product(record, above) for record in words)

    def closure(self, task: str) -> str:
        asked = {identity(gate) for gate in self.gates.values()}
        return worst(self.moved(was["scope"], was["depends_on"])
                     for was in self.tasks[task]["closure"]["criteria"].values() if was["identity"] not in asked)

    def view(self, task: str) -> Dict[str, Any]:
        mine, parts = self.tasks[task], {}
        for name in self.gates:
            parts["check:" + name] = self.check(task, name)
        for ref in self.refs(task):
            parts["artifact:" + ref] = self.own(task, ref)
        if mine["closure"]:
            parts["closure"] = self.closure(task)
            if mine["accepted"]:
                parts["acceptance"] = HOLDS if self.files == mine["accepted"]["files"] else STALE
        return {"closed": bool(mine["closure"]), "parts": parts, "state": worst(parts.values())}


def identity(gate: Dict[str, Any]) -> Tuple[Any, ...]:
    """What makes two checks the same check: what they run and what they say they read. Nothing else."""
    depends = gate["depends_on"]
    return (tuple(gate["reads"]), None if depends is None else tuple(sorted(depends)))

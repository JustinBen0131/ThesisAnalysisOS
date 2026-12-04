"""Standing: what a task's recorded results rest on, and whether each still holds.

A closed task is a statement: this work is finished. It was made on a basis:
checks that passed on particular files, the instructions in force that day,
work products built from particular inputs, and sometimes a person accepting
the result. `taos why` reads those records back against the present and
answers in the vocabulary of `basis`: holds, fails, stale, unknown.

    taos why AZ-7     one task, part by part, with the reason for each
    taos why          everything recorded that no longer holds

It only reads. Nothing here changes a task, runs a check or logs a lesson.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import basis, page, plain
from . import claims as claims_mod
from . import config as config_mod
from . import gates as gates_mod
from . import hpc_pilot as pilot_mod
from . import kernels as kernels_mod
from . import rules as rules_mod
from . import tasks as tasks_mod
from .paths import Paths
from .store import age_hours, parse_ts
from .util import TaosError

CLOSED = ("review", "done")
KERNEL_STATES = {"drifted": basis.STALE, "aged": basis.STALE, "missing": basis.UNKNOWN}


def _part(kind: str, name: Any, state: str, reason: str) -> Dict[str, Any]:
    return {"kind": kind, "name": str(name), "state": state, "reason": reason}


def _review_terms(task: Dict[str, Any], saved: Any) -> Tuple[str, str]:
    current = tasks_mod.decision_terms(task)
    recorded = saved if isinstance(saved, dict) else {}
    changes = []
    missing = []
    for field, label in tasks_mod.DECISION_FIELDS.items():
        if not isinstance(recorded.get(field), str) or not isinstance(current[field], str):
            missing.append(label)
        elif current[field] != recorded[field]:
            before = json.dumps(recorded[field], ensure_ascii=False)
            after = json.dumps(current[field], ensure_ascii=False)
            changes.append(f"the {label} changed from {before} to {after}")
    if changes:
        return basis.STALE, ". ".join(changes)
    if missing:
        return basis.UNKNOWN, "the recorded decision does not bind the " + ", ".join(missing)
    return basis.HOLDS, ""


def _closure(paths: Paths, task: Dict[str, Any], checks: List[Dict[str, Any]], snap: Dict[str, Any]) -> Dict[str, Any]:
    """The statement "this is finished": who made it, whether the instructions it was made under still govern,
    and whether the checks it was made under still cover it."""
    closure = (task.get("closures") or [None])[-1]
    if closure is None:
        return _part("closure", task["status"], basis.UNKNOWN,
                     "it was closed before closures were recorded, so nothing says what it stood on")
    who = "{0} moved it to {1} on {2}".format(closure.get("by"), closure.get("to"), str(closure.get("ts"))[:10])
    terms, why = _review_terms(task, closure.get("terms"))
    if terms == basis.STALE:
        return dict(_part("closure", closure.get("to"), terms, f"{who}. Since then {why}"), review_terms=True)
    waived = closure.get("waived")
    if waived and any(check["state"] != basis.HOLDS for check in checks):
        return _part("closure", closure.get("to"), basis.UNKNOWN,
                     "{0} without a holding check ({1})".format(who, waived.get("reason")))
    dropped = _dropped(paths, closure, snap)
    changed = rules_mod.changes_since(paths, task, closure.get("rules") or {})
    stale = [why for state, why in dropped if state == basis.STALE]
    if changed:
        stale.append("the instructions have changed since: {0}".format("; ".join(changed)))
    if stale:
        return _part("closure", closure.get("to"), basis.STALE, "{0}; {1}".format(who, "; ".join(stale)))
    if terms == basis.UNKNOWN:
        return dict(_part("closure", closure.get("to"), terms, f"{who}. Today {why}"), review_terms=True)
    unknown = [why for state, why in dropped if state == basis.UNKNOWN]
    if unknown:
        return _part("closure", closure.get("to"), basis.UNKNOWN, "{0}; {1}".format(who, "; ".join(unknown)))
    later = "; it was closed without a check, and the checks have passed since" if waived else ""
    covered = [why for state, why in dropped if state == basis.HOLDS]
    if covered:
        later += "; {0}".format("; ".join(covered))
    return _part("closure", closure.get("to"), basis.HOLDS, "{0}; the same instructions govern{1}".format(who, later))


def _dropped(paths: Paths, closure: Dict[str, Any], snap: Dict[str, Any]) -> List[Tuple[str, str]]:
    """The checks a task was closed under that are no longer asked, each against the bytes it passed on.

    A check still asked today answers for itself on its own line. One that was removed or changed since cannot
    be run again, so the only thing left to say is whether the files it passed on are still the same files. While
    they are, it still covers the closure. Once they are not, nothing shows the closure would be earned today."""
    kept = closure.get("criteria")
    if not isinstance(kept, list):
        return []                       # closed before closures kept their checks: read as it always was
    settings = gates_mod._settings(paths)
    asked = {one for gate in config_mod.gates(paths) for one in gates_mod.definitions(gate, settings)}
    out: List[Tuple[str, str]] = []
    for was in kept:
        if not isinstance(was, dict) or was.get("definition") in asked:
            continue
        name, depends = "{0}, a check it was closed under, is no longer asked".format(was.get("gate")), was.get("depends_on")
        now = gates_mod.filing(depends, snap) if snap.get("complete") else None
        if not was.get("held"):
            out.append((basis.UNKNOWN, "{0}, and it had not passed when the task was closed".format(name)))
        elif not isinstance(was.get("filed"), dict) or now is None:
            out.append((basis.UNKNOWN, "{0}, and the files it passed on cannot be compared with these".format(name)))
        elif now == was["filed"]:
            out.append((basis.HOLDS, "{0}, and the files it passed on are the same".format(name)))
        elif depends is None:
            state = basis.STALE if set(now) == set(was["filed"]) else basis.UNKNOWN
            out.append((state, "{0}, and the files it passed on {1}".format(
                name, "have changed" if state == basis.STALE else "cannot be compared with these")))
        else:
            verdict = basis.compare(was["filed"], snap, declared=True)
            out.append((basis.UNKNOWN if verdict["state"] == basis.HOLDS else verdict["state"],
                        "{0}, and since it passed {1}".format(name, verdict["reason"])))
    return out


def _acceptance(paths: Paths, task: Dict[str, Any], snap: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """A person's acceptance is of one version. It does not carry over to the next."""
    given = task.get("acceptance")
    if not isinstance(given, dict):
        return None
    who = "{0} accepted it on {1}".format(given.get("by"), str(given.get("ts"))[:10])
    name = given.get("receipt")
    receipt = {}
    readable = False
    if isinstance(name, str) and name and Path(name).name == name:
        try:
            raw = (paths.state / "acceptance" / name).read_bytes()
            candidate = json.loads(raw)
            digest = given.get("receipt_sha256")
            readable = isinstance(candidate, dict) and (digest is None or hashlib.sha256(raw).hexdigest() == digest)
            if readable:
                receipt = candidate
        except (OSError, ValueError):
            pass
    terms, why = _review_terms(task, receipt.get("terms") if given.get("receipt_sha256") else None)
    if terms == basis.STALE:
        return dict(_part("acceptance", given.get("by"), terms, f"{who}. Since then {why}"), review_terms=True)
    verdict = basis.compare(given.get("basis") or {}, snap, listed=receipt.get("snapshot"))
    if verdict["state"] != basis.HOLDS:
        return _part("acceptance", given.get("by"), verdict["state"], "{0}; since then {1}".format(who, verdict["reason"]))
    moved = _moved_uses(given.get("findings") or {}, finding_marks(task))
    if moved:
        return _part("acceptance", given.get("by"), basis.STALE,
                     "{0}; since then the tests it rests on are not the ones accepted: {1}".format(who, ", ".join(moved)))
    changed = rules_mod.changes_since(paths, task, given.get("rules") or {})
    if changed:
        return _part("acceptance", given.get("by"), basis.STALE,
                     "{0}; the instructions have changed since: {1}".format(who, "; ".join(changed)))
    if terms == basis.UNKNOWN:
        if not readable:
            why = "the original approval receipt is unavailable or its contents have changed"
        return dict(_part("acceptance", given.get("by"), terms, f"{who}. Today {why}"), review_terms=True)
    return _part("acceptance", given.get("by"), basis.HOLDS, "{0}; nothing has changed since".format(who))


def _file(root: Any, name: Any) -> str:
    """One file, named the same way whichever record names it."""
    path = Path(str(name)).expanduser()
    return os.path.normpath(str(path if path.is_absolute() else Path(str(root or ".")) / path))


def _when(stamp: Any) -> Optional[datetime]:
    try:
        return parse_ts(str(stamp))
    except TaosError:
        return None


def _after(row: Dict[str, Any], doubts: List[Optional[datetime]]) -> bool:
    """Was this record made after every doubt raised about the same bytes? A time that cannot be read is not later."""
    if not doubts:
        return True
    made = _when(row.get("ts"))
    return made is not None and all(doubt is not None and made > doubt for doubt in doubts)


def _list(row: Dict[str, Any]) -> Any:
    """What a record says its product was built from: the list of inputs, not their versions."""
    recorded = row["artifact"].get("basis")
    return bool(row["artifact"].get("dependencies_known")), sorted(recorded) if isinstance(recorded, dict) else None


class Products:
    """Every record of a work product in the home, by the file it is a record of.

    A work product is built from inputs, and an input may itself be a work product that some task recorded. So
    whether one record stands depends on records other tasks made. This reads them all once and follows each
    input down: to a file nobody built, or to a record of the very bytes that were used. Any standing record of
    those bytes vouches for them, whichever task made it, so an input changed and changed back needs no rebuild.

    Support has to end somewhere. Two records that only vouch for each other have nothing under them, so a
    record met again while it is still being judged vouches for nothing on that path; another record of the same
    bytes that does reach the sources still can. What holds is exactly what has a finite derivation.

    A doubt is about a version of a file, so it reaches every record of that version made no later, whichever
    task made it. What a task has left is its word on the version: see `word`.

    A record made before records kept the product's own bytes cannot be matched to a file, so it is judged as it
    always was, by its declared inputs alone, and it vouches for nothing."""

    def __init__(self, paths: Paths, tasks: Dict[str, Any]) -> None:
        declared = gates_mod._settings(paths).get("sources")
        self.sources = [str(item) for item in declared] if isinstance(declared, list) else None
        self.tasks = tasks
        self.records: Dict[str, List[Dict[str, Any]]] = {}
        self.hashes: Dict[str, Optional[str]] = {}
        self.known: Dict[int, Tuple[str, str]] = {}
        self.loops = 0
        for owner in tasks.values():
            for row in owner.get("evidence", []):
                contract = row.get("artifact")
                if isinstance(contract, dict) and contract.get("product"):
                    self.records.setdefault(_file(contract.get("root"), row.get("ref")), []).append(row)

    def fingerprint(self, root: Any, name: Any) -> Optional[str]:
        key = _file(root, name)
        if key not in self.hashes:
            self.hashes[key] = basis.fingerprint(Path(str(root or ".")), str(name))
        return self.hashes[key]

    def word(self, mine: List[Dict[str, Any]], same: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """One task's word on one version of a file. `mine` is its records of those bytes, oldest first, and `same`
        is every record of them, whichever task made it. A doubt reaches the doubted task's records up to the
        doubted one, and any other task's record not timed after it. Of what is left, the latest says which
        inputs the version was built from, and recording the same bytes with another list corrects the list. The
        task's other records that name the same inputs are as good a witness as the latest."""
        ours = {id(row) for row in mine}
        doubts = [_when(row["artifact"]["invalidated"].get("ts")) for row in same
                  if id(row) not in ours and row["artifact"].get("invalidated")]
        last = max([index for index, row in enumerate(mine) if row["artifact"].get("invalidated")] or [-1])
        live = [row for row in mine[last + 1:] if _after(row, doubts)]
        return [row for row in live if _list(row) == _list(live[-1])]

    def own(self, known: List[Dict[str, Any]]) -> Tuple[str, str]:
        """What one task's records of one file say of the file as it is now. `known` is oldest first.

        The task is read by its word on the version the file is now, so a file that goes back to a version the
        task recorded reads as that record reads. When the task never recorded these bytes, its latest record
        speaks, and it says the file has changed."""
        latest = known[-1]
        root, name = latest["artifact"].get("root") or ".", latest.get("ref")
        now = self.fingerprint(root, name) if latest["artifact"].get("product") else None
        mine = [row for row in known if now is not None and row["artifact"].get("product") == now
                and _file(row["artifact"].get("root"), row.get("ref")) == _file(root, name)]
        if not mine:
            return self.standing(latest)
        same = [row for row in self.records.get(_file(root, name), []) if row["artifact"].get("product") == now]
        word = self.word(mine, same)
        if word:
            found = [self.standing(row) for row in word]
            state = min((one for one, _ in found), key=basis.STATES.index)
            speaks, reason = [(row, why) for row, (one, why) in zip(word, found) if one == state][-1]
        elif mine[-1]["artifact"].get("invalidated"):
            speaks, (state, reason) = mine[-1], self.standing(mine[-1])
        else:
            speaks, state = mine[-1], basis.STALE
            reason = "another task's record of this version was invalidated, and this task has not recorded it again since"
        if speaks is not latest:
            reason += "; this is an earlier record of this task, of the version the file is now"
        return state, reason

    def standing(self, row: Dict[str, Any], above: Tuple[int, ...] = ()) -> Tuple[str, str]:
        """One record against the present: the product's own bytes, each input it named, and what stands behind each."""
        if id(row) in self.known:
            return self.known[id(row)]
        loops = self.loops
        found = self._standing(row, above)
        if self.loops == loops:             # an answer that leaned on a record still being judged is not kept
            self.known[id(row)] = found
        return found

    def _standing(self, row: Dict[str, Any], above: Tuple[int, ...]) -> Tuple[str, str]:
        contract = row["artifact"]
        gone, recorded, root = contract.get("invalidated"), contract.get("basis"), contract.get("root") or "."
        if gone:
            return basis.STALE, "{0} invalidated it: {1}".format(gone.get("agent"), gone.get("reason"))
        if not contract.get("dependencies_known"):
            return basis.UNKNOWN, "its inputs were never declared, so nothing can say whether it is current"
        if not isinstance(recorded, dict):
            return basis.UNKNOWN, "its inputs were named but not fingerprinted; record it again"
        if contract.get("product"):
            now = self.fingerprint(root, row.get("ref"))
            if now != contract["product"]:
                return basis.STALE, "it is gone" if now is None else "it has changed since it was recorded, so it is no longer what was built"
        moved, absent, behind = [], [], []
        for item in sorted(recorded):
            now = self.fingerprint(root, item)
            if recorded[item] is None:
                absent.append(item)
            elif now != recorded[item]:
                moved.append("{0} {1}".format(item, "is gone" if now is None else "changed"))
            else:
                behind.append(self.behind(root, item, now, above + (id(row),)))
        stale = moved + [why for state, why in behind if state == basis.STALE]
        if stale:
            return basis.STALE, "; ".join(stale)
        unknown = (["{0} could not be read when it was recorded".format(", ".join(absent))] if absent else []) + \
            [why for state, why in behind if state == basis.UNKNOWN]
        if unknown:
            return basis.UNKNOWN, "; ".join(unknown)
        built = sum(1 for _, why in behind if why)
        return basis.HOLDS, "its {0} declared input(s) are unchanged{1}".format(
            len(recorded), ", and the {0} that were themselves built still stand".format(built) if built else "")

    def behind(self, root: Any, item: str, text: str, above: Tuple[int, ...]) -> Tuple[str, str]:
        """What stands behind one unchanged input. Nothing has to, if nobody built it. If it is itself a recorded
        work product, a record of these very bytes has to stand, whichever task made it."""
        where = _file(root, item)
        known = self.records.get(where)
        if not known:
            relative = os.path.relpath(where, _file(root, ".")).replace(os.sep, "/")
            if self.sources is None or any(fnmatch.fnmatchcase(relative, pattern) for pattern in self.sources):
                return basis.HOLDS, ""
            return basis.UNKNOWN, "{0} is not one of the declared sources, and no record says what it was built from".format(item)
        same = [row for row in known if row["artifact"].get("product") == text]
        if not same:
            return basis.UNKNOWN, "{0} is a work product, and the version this was built from was never recorded".format(item)
        by: Dict[Any, List[Dict[str, Any]]] = {}
        for row in same:
            by.setdefault(row["artifact"].get("producer"), []).append(row)
        words = [row for mine in by.values() for row in self.word(mine, same)]   # each task's word on these bytes
        if not words:
            return basis.STALE, "{0}: this version of it was invalidated, and nobody has recorded it again since".format(item)
        found = []
        for row in words:
            if id(row) in above:            # this record is being judged above, so it rests on itself here
                self.loops += 1
                found.append((basis.UNKNOWN, "a record of it rests on this one, so nothing under the two reaches a file nobody built"))
            else:
                found.append(self.standing(row, above))
        state = min((one for one, _ in found), key=basis.STATES.index)
        if state == basis.HOLDS:
            return state, "built"
        whys = [why for index, (_, why) in enumerate(found) if why not in [other for _, other in found[:index]]]
        return state, "{0}, which it was built from, does not stand ({1})".format(item, "; ".join(whys))


def _artifacts(task: Dict[str, Any], products: Products) -> List[Dict[str, Any]]:
    """A work product is current while it is the file that was recorded, the inputs it was built from are the
    same bytes, and every input that is itself a recorded work product still stands. A task is read by its
    records of the version the file is now: see `Products.own`."""
    rows: Dict[str, List[Dict[str, Any]]] = {}
    for row in products.tasks.get(task.get("id"), task).get("evidence", []):   # the same rows the records were read from
        if isinstance(row.get("artifact"), dict):
            rows.setdefault(str(row.get("ref")), []).append(row)
    return [_part("artifact", name, *products.own(known)) for name, known in rows.items()]


FINDING_WORDS = {"reuse": basis.HOLDS, "rerun": basis.STALE, "check": basis.UNKNOWN}


def _uses(task: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Each distinct use a task makes of a test: a receipt, the case it was read from, and the earlier result
    relied on (None when the task rests on the finding itself). Citing the same use twice is one use."""
    seen, out = set(), []
    for row in task.get("evidence", []):
        link = row.get("finding")
        if not isinstance(link, dict):
            continue
        use = {"ref": str(row.get("ref")), "case": str(link.get("case")), "result": link.get("result") or None,
               "root": Path(link.get("root") or ".")}
        key = (use["ref"], use["case"], use["result"], str(use["root"]))
        if key not in seen:
            seen.add(key)
            out.append(use)
    return out


def _use_name(use: Dict[str, Any]) -> str:
    return use["ref"] + (" for {0}".format(use["result"]) if use["result"] else "")


def finding_marks(task: Dict[str, Any]) -> Dict[str, Optional[str]]:
    """What each use of a test reads today, by content: the case, the receipt and the result relied on.
    A person's acceptance keeps these marks, so it is of those uses as they were that day and of no others.
    A use is named by the folder it was cited from as well, so the same relative path in two worktrees is two
    uses. None marks a use that cannot be read."""
    marks: Dict[str, Optional[str]] = {}
    for use in _uses(task):
        key = pilot_mod.canonical([use["ref"], use["case"], use["result"], str(use["root"])])
        try:
            marks[key] = pilot_mod.digest([pilot_mod.read_json(use["root"] / use["case"], "case"),
                                           pilot_mod.read_json(use["root"] / use["ref"], "receipt"), use["result"]])
        except TaosError:
            marks[key] = None
    return marks


def _moved_uses(was: Dict[str, Any], now: Dict[str, Any]) -> List[str]:
    """The uses that differ between an acceptance and today, each named with what happened to it."""
    out = []
    for key in sorted(set(was) | set(now)):
        if was.get(key) == now.get(key) and key in was and key in now:
            continue
        try:
            ref, _, result, root = json.loads(key)
            name = str(ref) + (" for {0}".format(result) if result else "") + " in {0}".format(Path(root).name)
        except (ValueError, TypeError):
            name = str(key)
        out.append("{0} ({1})".format(name, "cited after the acceptance" if key not in was
                                      else "no longer cited" if key not in now else "its case or receipt changed"))
    return out


def _finding(use: Dict[str, Any]) -> Dict[str, Any]:
    name = _use_name(use)
    try:
        case = pilot_mod.read_json(use["root"] / use["case"], "case")
        receipt = pilot_mod.read_json(use["root"] / use["ref"], "receipt")
        report = pilot_mod.verify(receipt, case)
    except TaosError as error:
        return _part("finding", name, basis.UNKNOWN, "it cannot be read: {0}".format(error))
    if report["status"] == "changed":
        return _part("finding", name, basis.STALE, report["message"])
    if report["status"] != "reproduced":
        return _part("finding", name, basis.UNKNOWN, report["message"])
    if not use["result"]:
        decided = receipt.get("state") == "decided"
        return _part("finding", name, basis.HOLDS if decided else basis.UNKNOWN, str(receipt.get("reason", "")))
    words = {item["id"]: item["action"] for item in receipt.get("reuse", [])}
    labels = {item["id"]: item["label"] for item in case.get("prior_results", [])}
    if use["result"] not in words:
        return _part("finding", name, basis.UNKNOWN, "the case names no earlier result {0!r}".format(use["result"]))
    state = FINDING_WORDS[words[use["result"]]]
    return _part("finding", name, state, "{0} {1}. {2}".format(
        labels.get(use["result"], use["result"]), state, receipt.get("reason", "")).strip())


def _findings(task: Dict[str, Any]) -> List[Dict[str, Any]]:
    """A finding from a test stands while its receipt replays on the case as the case is now.

    The case holds the question, the explanations and what each predicted, so a changed case means the finding
    answered an earlier question. When the task rests on one earlier result named in the case, the part carries
    that result's word: it holds when every explanation still standing keeps it."""
    return [dict(_finding(use), case=use["case"]) for use in _uses(task)]


def _lease(store: claims_mod.ClaimStore, claim: Dict[str, Any]) -> Dict[str, Any]:
    """A lease is the one record whose basis is time: a promise that has to be renewed."""
    beat = claim.get("heartbeat_at") or claim.get("claimed_at")
    label = "{0} as {1!r}".format(claim.get("agent"), claim.get("session_label") or claim.get("id"))
    if store._is_fresh(claim, None):
        return _part("lease", label, basis.HOLDS, "last heartbeat {0}".format(beat))
    return _part("lease", label, basis.STALE, "no heartbeat for {0:.0f} h; the work may have stopped".format(age_hours(beat)))


def _leases(paths: Paths, task: Dict[str, Any]) -> List[Dict[str, Any]]:
    store = claims_mod.ClaimStore(paths)
    scope = "task:{0}".format(task["id"])
    return [_lease(store, claim) for claim in store.all()
            if claim.get("status") == "live" and scope in claim.get("scopes", [])]


def _next(task_id: str, parts: List[Dict[str, Any]]) -> List[str]:
    short = {part["kind"] for part in parts if part["state"] != basis.HOLDS}
    out = []
    if "check" in short:
        out.append("run the checks on the files as they are: {0}".format(gates_mod._again(task_id)))
    if "artifact" in short:
        out.append("rebuild the work products named above, or record them again with --depends-on")
    if "finding" in short:
        cases = sorted({part.get("case") or "<case>" for part in parts
                        if part["kind"] == "finding" and part["state"] != basis.HOLDS})
        out += ["read the test again on the case as it is now: taos hpc pilot plan {0}, then pilot read".format(case)
                for case in cases]
    if any(part["kind"] == "closure" and part.get("review_terms") for part in parts):
        out.append("review the evidence against the current goal, completion condition and verification method, then reopen and close the task under those terms")
    elif "closure" in short and "check" not in short:
        if any(part["kind"] == "closure" and "no longer asked" in part["reason"] for part in parts):
            out.append("ask that check again, or reopen the task and close it under the checks asked today")
        else:
            out.append("read the changed instructions and decide whether the work still satisfies them")
    if "acceptance" in short:
        out.append("ask the person to look at this version: taos task accept {0} --by human".format(task_id))
    if "lease" in short:
        out.append("take the work over with evidence, or release the claim")
    return out


def of_task(paths: Paths, task_id: str, snaps: Optional[Dict[str, Dict[str, Any]]] = None,
            products: Optional[Products] = None) -> Dict[str, Any]:
    """Every record this task's status rests on, each judged against the present, and the worst of them.

    `snaps` and `products` let a caller that reads many tasks at once hash each file and read each record once."""
    task = tasks_mod.TaskStore(paths).get(task_id)
    if products is None:
        products = Products(paths, tasks_mod.TaskStore(paths).load()["tasks"])
    root = str(gates_mod._where(paths, task, gates_mod.latest(paths, task["id"])))
    snaps = snaps if snaps is not None else {}
    if root not in snaps:
        snaps[root] = basis.snapshot(Path(root), gates_mod._settings(paths))
    closed = task.get("status") in CLOSED
    checks = [_part("check", verdict["gate"], verdict["state"], verdict["reason"])
              for verdict in gates_mod.standing(paths, task["id"], snaps[root])]
    parts = (([_closure(paths, task, checks, snaps[root])] if closed else []) + checks
             + _artifacts(task, products) + _findings(task))
    accepted = _acceptance(paths, task, snaps[root]) if closed else None
    if accepted:
        parts.append(accepted)
    parts += _leases(paths, task)
    return {
        "task": task["id"], "title": task.get("title", ""), "status": task.get("status"), "done_when": task.get("done_when", ""),
        "closed": closed, "accepted": accepted is not None, "state": basis.worst(part["state"] for part in parts),
        "parts": parts, "next": _next(task["id"], parts),
        "instructions": [{"id": rule["id"], "quote": rule["quote"], "said_on": rule["said_on"], "scope": rule["scope"],
                          "expires": rule.get("expires")} for rule in rules_mod.for_task(paths, task)],
    }


def everything(paths: Paths) -> Dict[str, Any]:
    """Across the whole home: which closed work, leases and distilled summaries no longer hold."""
    tasks = tasks_mod.TaskStore(paths).load()["tasks"]
    snaps: Dict[str, Dict[str, Any]] = {}
    products = Products(paths, tasks)
    views = [of_task(paths, task_id, snaps, products) for task_id in sorted(tasks) if tasks[task_id].get("status") in CLOSED]
    rows = [dict(part, task=view["task"]) for view in views for part in view["parts"] if part["state"] != basis.HOLDS]
    store = claims_mod.ClaimStore(paths)
    for claim in store.stale():
        if not any("task:{0}".format(view["task"]) in claim.get("scopes", []) for view in views):
            rows.append(dict(_lease(store, claim), task=None))
    for kernel in kernels_mod.freshness(paths):
        if kernel.get("status") != "fresh":
            rows.append(dict(_part("summary", kernel.get("name"), KERNEL_STATES.get(kernel.get("status"), basis.UNKNOWN),
                                   "; ".join(kernel.get("reasons") or []) or str(kernel.get("status"))), task=None))
    return {"closed": len(views), "standing": sum(1 for view in views if view["state"] == basis.HOLDS),
            "unaccepted": [view["task"] for view in views if not view["accepted"]], "rows": rows,
            "open": open_work(paths, tasks, snaps)}


def open_work(paths: Paths, tasks: Dict[str, Any], snaps: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Work not yet closed whose checks have been run: a row for each check that no longer holds, and a count of the rest.

    Nothing is claimed for open work, so none of this makes closed work fall; it answers "do my checks still hold?"."""
    rows, holding, checked = [], 0, []
    for task_id in sorted(tasks):
        task = tasks[task_id]
        record = None if task.get("status") in CLOSED + tasks_mod.TERMINAL else gates_mod.latest(paths, task_id)
        if record is None:
            continue
        root = str(gates_mod._where(paths, task, record))
        if root not in snaps:
            snaps[root] = basis.snapshot(Path(root), gates_mod._settings(paths))
        checked.append(task_id)
        for verdict in gates_mod.standing(paths, task_id, snaps[root]):
            if verdict["state"] == basis.HOLDS:
                holding += 1
            else:
                rows.append(dict(_part("check", verdict["gate"], verdict["state"], verdict["reason"]), task=task_id))
    return {"tasks": checked, "rows": rows, "holding": holding}


# --------------------------------------------------------------------------
# Words
# --------------------------------------------------------------------------


def _label(part: Dict[str, Any]) -> str:
    """What a part is about: its kind, then its name, and the kind word once when the name is that word ("check")."""
    if part["kind"] in ("closure", "acceptance") or str(part["name"]) == part["kind"]:
        return part["kind"]
    return "{0} {1}".format(part["kind"], part["name"])


def lines(view: Dict[str, Any]) -> List[str]:
    """One line per part: the state first, because that is the answer."""
    return ["{0:<8} {1}: {2}".format(part["state"], _label(part), part["reason"]) for part in view["parts"]]


def text(view: Dict[str, Any], ids: bool = True) -> str:
    out = ["{0}  {1}  {2}".format(view["task"], view["status"], view["title"])]
    if view.get("done_when"):
        out.append("  done when: {0}".format(view["done_when"]))
    out.append("")
    out += ["  " + line for line in lines(view)] or ["  nothing is recorded for this task yet"]
    if view["instructions"]:
        out += ["", "  instructions in force today, in the words they were given:"]
        for rule in view["instructions"]:
            until = ", until {0}".format(rule["expires"]) if rule.get("expires") else ""
            out.append("    {0}\"{1}\"  (said {2}, scope {3}{4})".format(
                rule["id"] + "  " if ids else "", rule["quote"], rule["said_on"], rule["scope"], until))
    out.append("")
    if not view["closed"]:
        out.append("{0} is {1}: nothing is claimed finished yet. The lines above are what closing it would rest on.".format(
            view["task"], view["status"]))
    elif view["state"] == basis.HOLDS:
        out.append("{0} stands as recorded.{1}".format(view["task"], "" if view["accepted"] else " No person has accepted it yet."))
    else:
        out.append("{0} does not stand as recorded: {1}.".format(view["task"], view["state"]))
    out += ["  next: " + step for step in view["next"]]
    return "\n".join(out)


def summary(found: Dict[str, Any], person: bool = False) -> str:
    """Everything that no longer holds. A person with nothing closed yet is not told "0 of 0": their open work leads."""
    work = found.get("open") or {}
    lead = not (person and not found["closed"] and work.get("tasks"))
    out = ["{0} of {1} closed task(s) stand as recorded.".format(found["standing"], found["closed"])] if lead else []
    if found["rows"] and out:
        out.append("")
    grouped: Dict[Any, List[str]] = {}   # one cause is one line, however many tasks rest on it
    for row in found["rows"]:
        grouped.setdefault((row["state"], _label(row), row["reason"]), []).extend([row["task"]] if row.get("task") else [])
    for (state, label, reason), tasks in grouped.items():
        out.append("  {0:<8} {1}: {2}{3}".format(state, label, reason, "  [{0}]".format(", ".join(tasks)) if tasks else ""))
    work = found.get("open") or {}
    if work.get("tasks"):                                          # open work: do its checks still hold?
        out += ([""] if out else []) + ["Open work, each check on the files as they are now:"]
        out += ["  {0:<8} {1}: {2}  [{3}]".format(row["state"], _label(row), row["reason"], row["task"]) for row in work["rows"]]
        if work["holding"]:
            out.append("  {0:<8} {1}{2} check(s)".format(basis.HOLDS, "the other " if work["rows"] else "all ", work["holding"]))
    if found["unaccepted"]:
        out += ["", "not accepted by a person: {0}".format(", ".join(found["unaccepted"]))]
    if found["rows"] or work.get("rows"):
        out += ["", "taos why <task> shows every part and what to do next."]
    return "\n".join(out)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


# --------------------------------------------------------------------------
# For a person at a terminal: the same parts, in the words people use
# --------------------------------------------------------------------------

RULE_ID = re.compile(r"\brule_[0-9a-f]{10}\b")
WAS = re.compile(r'\b(rule_[0-9a-f]{10}) no longer governs \("(.*?)"\)')
NOW = re.compile(r'\b(rule_[0-9a-f]{10}) governs now and is not one this was recorded under \("(.*?)", said ([^)]*)\)')


def _plainly(reason: str, words: Dict[str, str], stamp: Any = None) -> str:
    """A reason as a person reads it: an instruction by its words rather than its id, and dates on the local clock."""
    reason = WAS.sub(r'"\2" no longer governs', reason)
    reason = NOW.sub(r'"\2" (said \3) governs now, and was not in force when this was recorded', reason)
    reason = RULE_ID.sub(lambda found: '"{0}"'.format(words[found.group(0)]) if found.group(0) in words else found.group(0), reason)
    if stamp:                                                      # "moved it to done on <UTC date>": the reader's own date
        reason = reason.replace(" on {0}".format(str(stamp)[:10]), " on {0}".format(plain.day(stamp)), 1)
    return plain.local(reason)


def _stamp(task: Optional[Dict[str, Any]], kind: str) -> Any:
    if not task:
        return None
    if kind == "closure":
        return ((task.get("closures") or [None])[-1] or {}).get("ts")
    return (task.get("acceptance") or {}).get("ts") if kind == "acceptance" else None


def for_person(paths: Paths, found: Dict[str, Any], key: str) -> Dict[str, Any]:
    """A copy of a view (key "parts") or of the summary (key "rows") whose reasons read in plain words."""
    words = {rule["id"]: rule["quote"] for rule in rules_mod._load(paths).get("rules", [])}
    tasks = tasks_mod.TaskStore(paths).load()["tasks"]
    owner = found.get("task")
    def plainly(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return [dict(row, reason=_plainly(row["reason"], words, _stamp(tasks.get(row.get("task") or owner), row["kind"])))
                for row in rows]
    out = dict(found, **{key: plainly(found[key])}, next=[plain.local(step) for step in found.get("next", [])])
    if found.get("open"):
        out["open"] = dict(found["open"], rows=plainly(found["open"]["rows"]))
    return out


def _cmd_why(args: argparse.Namespace, paths: Paths) -> int:
    person = not args.json and not args.full and page.terminal(sys.stdout)
    if args.task_id:
        view = of_task(paths, args.task_id)
        if args.json:
            print(json.dumps(view, indent=2, sort_keys=True))
        else:
            print(plain.fold(text(for_person(paths, view, "parts"), ids=False)) if person else text(view))
        return 1 if args.check and view["state"] != basis.HOLDS else 0
    found = everything(paths)
    if args.json:
        print(json.dumps(found, indent=2, sort_keys=True))
    else:
        print(plain.fold(summary(for_person(paths, found, "rows"), person=True)) if person else summary(found))
    return 1 if args.check and found["rows"] else 0


def register(subparsers: Any) -> None:
    why = subparsers.add_parser("why", help="what a result rests on, and whether it still holds")
    why.add_argument("task_id", nargs="?", metavar="TASK", help="one task; leave out to list everything that no longer holds")
    why.add_argument("--json", action="store_true")
    why.add_argument("--full", action="store_true", help="every id and recorded UTC time, as an agent reads it")
    why.add_argument("--check", action="store_true", help="exit 1 when something does not hold, for scripts")
    why.set_defaults(func=_cmd_why)

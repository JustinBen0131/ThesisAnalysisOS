"""Registered changes: say what a change will do before making it, then score it.

A change to the system is an experiment. Before it is made, a record names the
cost it targets (with a unit and a baseline), the predicted effect as a range,
a control that must not move, a canary and a rollback. Sealing freezes that
record by hash. After the window, a grader who is not the builder scores the
prediction, and the verdict is kept whether or not it flatters the change.
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from . import _science as sci
from . import config as config_mod
from . import events as events_mod
from .paths import Paths
from .store import append_jsonl, canonical_json, iter_jsonl, locked, sha256_text, utc_now
from .util import TaosError, short_id

SEALED_FIELDS = ("title", "builder", "target", "prediction", "control", "canary", "rollback")
VERDICTS = ("CONFIRMED", "REFUTED", "CONTROL_MOVED")


def _digest(change: Dict[str, Any]) -> str:
    return sha256_text(canonical_json({key: change[key] for key in SEALED_FIELDS}))


def _stored_changes(paths: Paths) -> List[Dict[str, Any]]:
    return list(sci.load(paths, "changes", "changes")["changes"])


def _receipt_log(paths: Paths) -> Path:
    return sci.science_dir(paths) / "change_receipts.jsonl"


def all_changes(paths: Paths) -> List[Dict[str, Any]]:
    """Project current evidence standing while preserving the originally recorded verdict."""
    with locked(paths):
        return _project_scores(paths)


def _score_digest(seal: str, score: Dict[str, Any]) -> str:
    fields = {key: value for key, value in score.items() if key != "sha256"}
    return sha256_text(canonical_json([seal, fields]))


def _project_scores(paths: Paths) -> List[Dict[str, Any]]:
    items = _stored_changes(paths)
    direct = {}
    for change in items:
        score = change.get("score")
        if not score:
            continue
        basis = score.get("measurement_basis") or {}
        seal = (change.get("seal") or {}).get("sha256")
        if (basis or "sha256" in score) and (
                seal != _digest(change) or score.get("sha256") != _score_digest(seal, score)):
            score["evidence_standing"] = "unknown"
        elif basis.get("kind") == "single_receipt":
            direct[change["id"]] = score
        elif (basis.get("kind") == "named_source" or
              (not basis and score.get("measured") == "attested by the grader" and score.get("source"))):
            score["evidence_standing"] = "attested"
        else:
            score["evidence_standing"] = "unknown"
    if direct:
        counts = dict.fromkeys(direct, 0)
        try:
            for row in iter_jsonl(_receipt_log(paths), require_complete=True):
                key = row.get("change_id")
                if isinstance(key, str) and key in direct:
                    counts[key] += 1
                    digest = sha256_text(canonical_json(row))
                    direct[key]["evidence_standing"] = (
                        "holds" if counts[key] == 1 and digest == direct[key]["measurement_basis"]["sha256"]
                        else "stale")
            for key, count in counts.items():
                if count == 0:
                    direct[key]["evidence_standing"] = "unknown"
        except TaosError:
            for score in direct.values():
                score["evidence_standing"] = "unknown"
    return items


def register_change(
    paths: Paths,
    *,
    title: str,
    builder: str,
    cost: str,
    unit: str,
    baseline: float,
    predict_low: float,
    predict_high: float,
    control: str,
    control_baseline: float,
    control_tolerance: float,
    canary: str,
    rollback: str,
) -> Dict[str, Any]:
    config_mod.require_actor(paths, builder)
    if not all(math.isfinite(value) for value in
               (baseline, predict_low, predict_high, control_baseline, control_tolerance)):
        raise TaosError("the prediction, baseline and control must be finite numbers")
    if predict_low > predict_high:
        raise TaosError("the predicted range must run low to high")
    if control_tolerance < 0:
        raise TaosError("the control tolerance cannot be negative")
    change = {
        "id": short_id("chg_"),
        "title": sci.need(title, "a title"),
        "builder": builder,
        "target": {"cost": sci.need(cost, "the cost this change targets"), "unit": sci.need(unit, "a unit"),
                   "baseline": float(baseline)},
        "prediction": {"low": float(predict_low), "high": float(predict_high)},
        "control": {"name": sci.need(control, "a control that must not move"), "baseline": float(control_baseline),
                    "tolerance": float(control_tolerance)},
        "canary": sci.need(canary, "a canary"),
        "rollback": sci.need(rollback, "a rollback rule"),
        "status": "draft",
        "registered_at": utc_now(),
        "seal": None,
        "score": None,
    }
    with locked(paths):
        data = sci.load(paths, "changes", "changes")
        data["changes"].append(change)
        sci.save(paths, "changes", data)
        events_mod.emit(paths, "change_register", builder, change_id=change["id"], title=change["title"])
    return change


def seal(paths: Paths, change_id: str, agent: str) -> Dict[str, Any]:
    """Freeze the record. Nothing in SEALED_FIELDS may change after this."""
    config_mod.require_actor(paths, agent)
    with locked(paths):
        data = sci.load(paths, "changes", "changes")
        change = sci.find(data["changes"], change_id, "change")
        if change["status"] != "draft":
            raise TaosError("{0} is already {1}".format(change_id, change["status"]))
        change["seal"] = {"sha256": _digest(change), "sealed_at": utc_now(), "sealed_by": agent}
        change["status"] = "sealed"
        sci.save(paths, "changes", data)
        events_mod.emit(paths, "change_seal", agent, change_id=change_id, sha256=change["seal"]["sha256"])
    return change


def receipt(paths: Paths, change_id: str, agent: str, value: float, note: Optional[str] = None) -> Dict[str, Any]:
    """One row per use of the changed mechanism, so its effect is counted, not estimated."""
    config_mod.require_actor(paths, agent)
    if not math.isfinite(value):
        raise TaosError("the measured value must be finite")
    with locked(paths):
        change = sci.find(_stored_changes(paths), change_id, "change")
        if change["status"] == "draft":
            raise TaosError("seal {0} before it writes receipts".format(change_id))
        row = {"ts": utc_now(), "change_id": change_id, "agent": agent, "value": float(value), "note": note}
        append_jsonl(_receipt_log(paths), row)
    return row


def _receipts(paths: Paths, change_id: str) -> Iterator[Dict[str, Any]]:
    return (row for row in iter_jsonl(_receipt_log(paths), require_complete=True)
            if row.get("change_id") == change_id)


def receipts(paths: Paths, change_id: str) -> List[Dict[str, Any]]:
    return list(_receipts(paths, change_id))


def _commit_score(paths: Paths, data: dict, change: dict, *, recovering: bool) -> dict:
    """Finish an already durable intent under the workspace lock. Only recovery scans the log."""
    pending = change["pending_score"]
    event = {"change_id": change["id"], "verdict": pending["verdict"], "score_sha256": pending["sha256"]}
    recorded = recovering and any(
        row.get("type") == "change_score" and row.get("agent") == pending["grader"] and
        all(row.get(key) == value for key, value in event.items())
        for row in iter_jsonl(paths.events_file))
    if recorded:
        # A prior append may have raised during fsync after writing a whole row.
        with paths.events_file.open("r+b") as journal:
            os.fsync(journal.fileno())
    else:
        events_mod.emit(paths, "change_score", pending["grader"], **event)
    change["score"] = change.pop("pending_score")
    change["status"] = "scored"
    sci.save(paths, "changes", data)
    return change


def score(
    paths: Paths, change_id: str, *, grader: str, observed: float, control_observed: float, note: Optional[str] = None,
    source: Optional[str] = None,
) -> Dict[str, Any]:
    """Grade a sealed prediction. The observed number must come from somewhere.

    Either the change wrote receipts while it was in use, or the grader says
    how the number was measured (`source`). The verdict records which: counted
    from receipts, or attested by the grader. A number from nowhere is refused.
    """
    config_mod.require_actor(paths, grader)
    if not (math.isfinite(observed) and math.isfinite(control_observed)):
        raise TaosError("observed target and control values must be finite")
    with locked(paths):
        data = sci.load(paths, "changes", "changes")
        change = sci.find(data["changes"], change_id, "change")
        if change["status"] not in ("sealed", "scored"):
            raise TaosError("{0} is {1}; only a sealed change can be scored".format(change_id, change["status"]))
        if grader == change["builder"]:
            raise TaosError("the builder does not grade its own change; ask another agent or the human")
        if _digest(change) != change["seal"]["sha256"]:
            raise TaosError("{0} no longer matches its seal; the record was edited after sealing".format(change_id))
        prior = change.get("pending_score") or change.get("score")
        if prior:
            request = {"grader": grader, "observed": float(observed), "control_observed": float(control_observed),
                       "source": str(source or "").strip() or None, "note": note}
            if (prior.get("audit_protocol") != 1 or prior.get("sha256") != _score_digest(change["seal"]["sha256"], prior)
                    or any(prior.get(key) != value for key, value in request.items())):
                raise TaosError("this change already has a different or historical score; retry the exact original grade")
            if change.get("pending_score"):
                _commit_score(paths, data, change, recovering=True)
            return sci.find(_project_scores(paths), change_id, "change")
        counted = 0
        last = {}
        for row in _receipts(paths, change_id):
            counted += 1
            last = row
        if not counted and not str(source or "").strip():
            raise TaosError("no receipts: pass a source naming the measurement, its window and how it was computed")
        named = str(source or "").strip()
        basis = {"kind": "named_source", "source": named}
        measured = "attested by the grader"
        if counted and not named:
            value = last.get("value")
            if counted != 1 or value != observed or isinstance(value, bool):
                raise TaosError("the observation needs one matching receipt or a named measurement source")
            observed = value
            basis = {"kind": "single_receipt", "sha256": sha256_text(canonical_json(last))}
            measured = "read from one receipt"
        control = change["control"]
        prediction = change["prediction"]
        control_held = abs(float(control_observed) - control["baseline"]) <= control["tolerance"]
        in_range = prediction["low"] <= float(observed) <= prediction["high"]
        verdict = "CONTROL_MOVED" if not control_held else ("CONFIRMED" if in_range else "REFUTED")
        pending = {
            "audit_protocol": 1,
            "verdict": verdict,
            "observed": float(observed),
            "control_observed": float(control_observed),
            "receipts": counted,
            "measurement_basis": basis,
            "measured": measured,
            "source": named or None,
            "grader": grader,
            "scored_at": utc_now(),
            "note": note,
        }
        pending["sha256"] = _score_digest(change["seal"]["sha256"], pending)
        # Persist the frozen measurement before touching the audit log. A retry can
        # finish it even when more observations arrive after the initial attempt.
        change["pending_score"] = pending
        sci.save(paths, "changes", data)
        return _commit_score(paths, data, change, recovering=False)


def track_record(paths: Paths, items: Optional[List[Dict[str, Any]]] = None) -> Dict[str, int]:
    """How often predictions held. The method is scored too."""
    tally = {verdict: 0 for verdict in VERDICTS}
    tally.update({"draft": 0, "sealed": 0, "stale": 0, "unknown": 0})
    for change in all_changes(paths) if items is None else items:
        if change["status"] == "scored":
            score = change["score"]
            standing = score["evidence_standing"]
            tally[standing if standing in ("stale", "unknown") else score["verdict"]] += 1
        else:
            tally[change["status"]] += 1
    return tally


# --------------------------------------------------------------------------


def _cmd_register(args: argparse.Namespace, paths: Paths) -> int:
    change = register_change(
        paths, title=args.title, builder=args.agent, cost=args.cost, unit=args.unit, baseline=args.baseline,
        predict_low=args.predict[0], predict_high=args.predict[1], control=args.control,
        control_baseline=args.control_baseline, control_tolerance=args.control_tolerance,
        canary=args.canary, rollback=args.rollback,
    )
    print("registered {0}. Seal it before you build: taos change seal {0} --agent {1}".format(change["id"], args.agent))
    return 0


def _cmd_seal(args: argparse.Namespace, paths: Paths) -> int:
    change = seal(paths, args.change_id, args.agent)
    print("sealed {0}  sha256 {1}".format(change["id"], change["seal"]["sha256"]))
    return 0


def _cmd_receipt(args: argparse.Namespace, paths: Paths) -> int:
    receipt(paths, args.change_id, args.agent, args.value, args.note)
    print("receipt {0} for {1}".format(len(receipts(paths, args.change_id)), args.change_id))
    return 0


def _cmd_score(args: argparse.Namespace, paths: Paths) -> int:
    change = score(paths, args.change_id, grader=args.grader, observed=args.observed,
                   control_observed=args.control_observed, note=args.note, source=args.source)
    result = change["score"]
    if result.get("evidence_standing") in ("stale", "unknown"):
        print("{0} recorded {1}. Its evidence is now {2}. Current totals exclude this grade.".format(
            change["id"], result["verdict"], result["evidence_standing"]))
        return 0
    print("{0}: {1}. Predicted {2} to {3} {4}, observed {5} ({6}).".format(
        change["id"], result["verdict"], change["prediction"]["low"], change["prediction"]["high"],
        change["target"]["unit"], result["observed"], result["measured"]))
    return 0


def _cmd_list(args: argparse.Namespace, paths: Paths) -> int:
    items = all_changes(paths)
    if args.json:
        print(json.dumps({"changes": items, "track_record": track_record(paths, items)}, indent=2, sort_keys=True))
        return 0
    if not items:
        print("no registered changes")
        return 0
    for change in items:
        state = "grade awaiting audit" if change.get("pending_score") else change["status"]
        if change["score"]:
            state = "{verdict} ({evidence_standing})".format(**change["score"])
        print("{0}  {1:<13}  {2}".format(change["id"], state, change["title"]))
    record = track_record(paths, items)
    print("predictions: {0} confirmed, {1} refuted, {2} moved their control".format(
        record["CONFIRMED"], record["REFUTED"], record["CONTROL_MOVED"]))
    if record["stale"] or record["unknown"]:
        print("excluded from current totals: {stale} stale, {unknown} unknown".format(**record))
    return 0


def register(subparsers: Any) -> None:
    change = subparsers.add_parser("change", help="say what a change to What Still Holds should do, then have it graded")
    sub = change.add_subparsers(dest="change_cmd", required=True)
    agents = subparsers.actors

    reg = sub.add_parser("register", help="write the prediction down before the change")
    reg.add_argument("--agent", required=True, choices=agents, help="the builder")
    reg.add_argument("--title", required=True)
    reg.add_argument("--cost", required=True, help="the cost this change targets")
    reg.add_argument("--unit", required=True)
    reg.add_argument("--baseline", required=True, type=float)
    reg.add_argument("--predict", required=True, type=float, nargs=2, metavar=("LOW", "HIGH"))
    reg.add_argument("--control", required=True, help="a quantity that must not move")
    reg.add_argument("--control-baseline", required=True, type=float)
    reg.add_argument("--control-tolerance", required=True, type=float)
    reg.add_argument("--canary", required=True)
    reg.add_argument("--rollback", required=True)
    reg.set_defaults(func=_cmd_register)

    sealer = sub.add_parser("seal", help="freeze the record by hash")
    sealer.add_argument("change_id")
    sealer.add_argument("--agent", required=True, choices=agents)
    sealer.set_defaults(func=_cmd_seal)

    rec = sub.add_parser("receipt", help="one row per use of the changed mechanism")
    rec.add_argument("change_id")
    rec.add_argument("--agent", required=True, choices=agents)
    rec.add_argument("--value", required=True, type=float)
    rec.add_argument("--note")
    rec.set_defaults(func=_cmd_receipt)

    scorer = sub.add_parser("score", help="grade the prediction; the builder may not grade")
    scorer.add_argument("change_id")
    scorer.add_argument("--grader", required=True, choices=agents)
    scorer.add_argument("--observed", required=True, type=float)
    scorer.add_argument("--control-observed", required=True, type=float)
    scorer.add_argument("--source", help="name the measurement and its window, or omit for one matching receipt")
    scorer.add_argument("--note")
    scorer.set_defaults(func=_cmd_score)

    lister = sub.add_parser("list", help="every change and how the predictions have held")
    lister.add_argument("--json", action="store_true")
    lister.set_defaults(func=_cmd_list)

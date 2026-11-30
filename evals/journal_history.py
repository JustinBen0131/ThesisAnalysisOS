"""Replay synthetic scientific handoffs against any compatible checkout (stdlib only).

python3 evals/journal_history.py --repo . --seed 746 --rows 4096
Use --rows 65552 --parents 16 for over one million prior-record references.
Each scale runs twice, once with literal UTF-8 and once with equivalent ASCII escapes.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace


def history(size, parents, seed):
    rng = random.Random(seed)
    actions = ("measure", "correct", "withdraw", "replace-method", "handoff", "missing-input")
    for index in range(size):
        # IDs and backward edges survive schema, actor and institution replacements.
        yield {"id": index, "epoch": index * 30 // size, "schema": 1 + index * 3 // size,
               "type": actions[rng.randrange(len(actions))], "actor": rng.randrange(8),
               "site": rng.randrange(3), "parents": rng.sample(range(index), min(index, parents)),
               "note": "calibration\u2028updated" if index % 31 == 0 else "checked"}


def fingerprint(row):
    return json.dumps(row, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode() + b"\n"


def revision(repo):
    cmd = ["git", "-C", str(repo), "rev-parse", "HEAD"]
    result = subprocess.run(cmd, capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else None


def scale(store, events, root, size, parents, seed, escaped):
    path = root / "events.jsonl"
    expected = hashlib.sha256()
    edges = 0
    # Bulk input is a fixture write. Only the probe append below measures the real writer.
    with path.open("wb") as handle:
        for row in history(size, parents, seed):
            expected.update(fingerprint(row))
            edges += len(row["parents"])
            handle.write(json.dumps(row, ensure_ascii=escaped).encode() + b"\n")
    probe = {"id": size, "type": "handoff", "note": "fresh reader"}
    start = time.perf_counter()
    store.append_jsonl(path, probe)
    append_seconds = time.perf_counter() - start
    expected.update(fingerprint(probe))
    actual = hashlib.sha256()
    count = 0
    result = {}
    start = time.perf_counter()
    try:
        reader = getattr(store, "iter_jsonl", store.read_jsonl)
        for row in reader(path):
            count += 1
            actual.update(fingerprint(row))
        result["digest_matches"] = actual.digest() == expected.digest()
    except (ValueError, RuntimeError) as exc:
        result.update(digest_matches=False, error=type(exc).__name__)
    replay_seconds = time.perf_counter() - start
    try:
        tail = events.read(SimpleNamespace(events_file=path), types=["handoff"], limit=1)
        query_ok = tail == [probe]
    except (ValueError, RuntimeError) as exc:
        query_ok = False
        result["query_error"] = type(exc).__name__
    return dict(result, rows=size, links=edges, logical_years=30, escaped=escaped, bytes=path.stat().st_size,
                replayed=count, expected_sha256=expected.hexdigest(), actual_sha256=actual.hexdigest(),
                final_handoff_found=query_ok, append_seconds=append_seconds, replay_seconds=replay_seconds)


def cuts(store, root):
    path = root / "cuts.jsonl"
    original = {"received": "first"}
    next_row = {"reading": "μ\u2028雪"}
    successor = {"received": "next"}
    prefix = fingerprint(original)
    data = json.dumps(next_row, ensure_ascii=False).encode("utf-8") + b"\n"
    cases = []
    # The oracle knows which bytes it gave to the writer. A complete object without LF is recoverable.
    for cut in range(len(data) + 1):
        old = prefix + data[:cut]
        path.write_bytes(old)
        complete = cut >= len(data) - 1
        expected = [original, next_row] if complete else [original]
        may_append = cut == 0 or complete
        try:
            prefix_ok = store.read_jsonl(path) == expected
        except (ValueError, RuntimeError):
            prefix_ok = False
        try:
            store.append_jsonl(path, successor)
            accepted = True
        except (ValueError, RuntimeError):
            accepted = False
        if accepted:
            try:
                preserved = store.read_jsonl(path) == expected + [successor]
            except (ValueError, RuntimeError):
                preserved = False
        else:
            preserved = path.read_bytes() == old
        cases.append({"cut": cut, "prefix_ok": prefix_ok, "append_expected": may_append,
                      "append_returned": accepted, "preserved": preserved,
                      "pass": prefix_ok and may_append == accepted and preserved})
    return cases


def scores(changes, paths_type, root):
    """Oracle inputs are the declared observations and their arrival order, independent of the journal."""
    from taos_core.util import TaosError

    cases = []
    inputs = itertools.product(((), (5,), (90,), (5, 5), (5, 90)), (5, 90), (1, 2), (False, True), (False, True))
    for index, (samples, observed, control, named, late) in enumerate(inputs):
        paths = paths_type(root / f"score-{index}")
        key = changes.register_change(paths, title="time the fit", builder="codex", cost="time", unit="seconds",
                                      baseline=10, predict_low=5, predict_high=5, control="events",
                                      control_baseline=1, control_tolerance=0, canary="one", rollback="restore")["id"]
        changes.seal(paths, key, "codex")
        for sample in samples:
            changes.receipt(paths, key, "codex", sample)
        verdict = "CONTROL_MOVED" if control != 1 else ("CONFIRMED" if observed == 5 else "REFUTED")
        expected = "refused"
        if named or samples == (observed,):
            expected = "attested" if named else ("stale" if late else "holds")
        try:
            changes.score(paths, key, grader="claude", observed=observed, control_observed=control,
                          source="independent stopwatch" if named else None)
        except TaosError:
            actual = "refused"
        else:
            if late:
                changes.receipt(paths, key, "human", 5)
            saved = changes.all_changes(paths)[0]["score"]
            # The earlier API reported the mechanism as prose; compare what its reader was actually told.
            actual = saved.get("evidence_standing") or (
                "attested" if saved["measured"] == "attested by the grader" else "holds")
            if saved["verdict"] != verdict:
                actual = "wrong verdict"
        counted = changes.track_record(paths)[verdict]
        passed = actual == expected and counted == int(expected in ("holds", "attested"))
        cases.append(dict(samples=samples, observed=observed, control=control, named=named, late=late,
                          expected=expected, actual=actual, current_count=counted, passed=passed))
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--seed", type=int, default=746)
    parser.add_argument("--rows", type=int, nargs="+", default=[256, 4096])
    parser.add_argument("--parents", type=int, default=16)
    args = parser.parse_args()
    if min(args.rows) < 1 or args.parents < 0:
        parser.error("row counts must be positive and parents nonnegative")
    repo = args.repo.resolve()
    sys.path.insert(0, str(repo))
    from taos_core import changes, events, store
    from taos_core.paths import Paths
    if Path(store.__file__).resolve().parents[1] != repo:
        raise RuntimeError("the tested module did not come from the requested checkout")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        cut_cases = cuts(store, root)
        score_cases = scores(changes, Paths, root)
        scales = [scale(store, events, root, n, args.parents, args.seed, escaped)
                  for n in args.rows for escaped in (True, False)]
    files = {"taos_core/store.py": Path(store.__file__), "taos_core/events.py": Path(events.__file__),
             "taos_core/changes.py": Path(changes.__file__), "experiment": Path(__file__)}
    passed = all(case["pass"] for case in cut_cases) and all(
        s["digest_matches"] and s["final_handoff_found"] for s in scales) and all(c["passed"] for c in score_cases)
    print(json.dumps({"experiment": "scientific-journal-history-v1", "seed": args.seed, "parents": args.parents,
                      "revision": revision(repo), "source_sha256": {k: hashlib.sha256(v.read_bytes()).hexdigest()
                      for k, v in files.items()}, "python": sys.version.split()[0], "passed": passed,
                      "assumptions": ["UTF-8 records framed by LF", "local filesystem and cooperating writers",
                                      "logical epochs, synthetic edges; record conservation only"],
                      "cut_cases": cut_cases, "score_cases": score_cases, "scales": scales}, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

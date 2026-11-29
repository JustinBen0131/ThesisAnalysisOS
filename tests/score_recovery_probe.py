"""Cut a grading process at public audit boundaries and try the identical request again."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def grade(changes, paths, key):
    return changes.score(paths, key, grader="claude", observed=2, control_observed=3)["score"]


def cut_process(repo, root, key, cut):
    sys.path.insert(0, str(repo))
    from taos_core import changes
    from taos_core.paths import Paths
    emit = changes.events_mod.emit

    def interrupted(*args, **kwargs):
        if cut == "before audit":
            os._exit(73)
        result = emit(*args, **kwargs)
        if cut in ("after audit", "receipt before retry"):
            os._exit(73)
        return result

    changes.events_mod.emit = interrupted
    grade(changes, Paths(root), key)
    os._exit(73)  # final reply lost


def run(repo):
    sys.path.insert(0, str(repo))
    from taos_core import changes, events
    from taos_core.paths import Paths
    from taos_core.util import TaosError
    script = Path(__file__).resolve()
    results = []
    for cut in ("before audit", "after audit", "lost reply", "damaged audit", "receipt before retry"):
        with tempfile.TemporaryDirectory() as tmp:
            paths = Paths(Path(tmp))
            key = changes.register_change(paths, title="recovery", builder="codex", cost="time",
                unit="seconds", baseline=4, predict_low=2, predict_high=2, control="count",
                control_baseline=3, control_tolerance=0, canary="one", rollback="restore")["id"]
            changes.seal(paths, key, "codex")
            changes.receipt(paths, key, "human", 2)
            clean_prefix = paths.events_file.read_bytes()
            error = None
            if cut == "damaged audit":
                with paths.events_file.open("ab") as out:
                    out.write(b'{"truncated')
                try:
                    grade(changes, paths, key)
                except TaosError as exc:
                    error = str(exc)
            else:
                child = subprocess.run([sys.executable, "-I", str(script), str(repo), tmp, key, cut], timeout=20)
                assert child.returncode == 73, (cut, child.returncode)
            before_total = changes.track_record(paths)["CONFIRMED"]
            before_audits = len(events.read(paths, types=["change_score"]))
            refused_bad_retry = False
            try:
                changes.score(paths, key, grader="claude", observed=6, control_observed=3, source="other")
            except TaosError:
                refused_bad_retry = True
            if cut == "damaged audit":
                # Recovery of a known, privately generated test prefix.
                paths.events_file.write_bytes(clean_prefix)
            if cut == "receipt before retry":
                changes.receipt(paths, key, "human", 9)
            replies = []
            for _ in range(2):
                try:
                    result = grade(changes, paths, key)
                    replies.append(result.get("evidence_standing", result["verdict"]))
                except TaosError as exc:
                    replies.append(str(exc))
            final = changes.all_changes(paths)[0]["score"] or {}
            audits = events.read(paths, types=["change_score"])
            total = changes.track_record(paths)["CONFIRMED"]
            standing = "stale" if cut == "receipt before retry" else "holds"
            ok = (before_total <= before_audits <= 1 and refused_bad_retry
                  and (cut != "damaged audit" or error is not None)
                  and replies == [standing, standing] and final.get("evidence_standing") == standing
                  and total == int(standing == "holds") and len(audits) == 1
                  and bool(final.get("sha256")) and audits[0].get("score_sha256") == final["sha256"])
            results.append(dict(cut=cut, before_confirmed=before_total, before_audits=before_audits,
                damaged_error=error, different_retry_refused=refused_bad_retry, retries=replies,
                final_audits=len(audits), final_confirmed=total, expected_standing=standing, passed=ok))
    return dict(source_sha256=hashlib.sha256((repo / "taos_core/changes.py").read_bytes()).hexdigest(),
                probe_sha256=hashlib.sha256(script.read_bytes()).hexdigest(), cases=results)


if __name__ == "__main__":
    checkout = Path(sys.argv[1]).resolve()
    if len(sys.argv) == 5:
        cut_process(checkout, Path(sys.argv[2]), sys.argv[3], sys.argv[4])
    report = run(checkout)
    print(json.dumps(report, indent=2))
    sys.exit(int(not all(case["passed"] for case in report["cases"])))

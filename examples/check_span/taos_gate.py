"""Run the span checker as a TAOS gate: pass only when the contrast is identified, and only in an isolated run.

A gate's pass is reused for as long as the files it is filed under are unchanged. The checker reads every basis
file the model names, so a pass is safe to reuse only when the project watches each of those files for this gate.
An isolated run makes that certain: a file the project ignores, a file git ignores that no domain names, and a file
under a domain the gate does not depend on are not there to be read. So this gate refuses to pass anywhere else.
The checker is not changed by this and knows nothing of TAOS. Uses the Python standard library.

    python3 -B examples/check_span/taos_gate.py examples/check_span/model.json examples/check_span/with_reference.json

Exit 0: identified. Exit 1: not identified, and the last line says why. Exit 2: invalid input, which includes a
file that is not here. Exit 3: refused, because the run was not isolated.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

OPEN_RUN = ("Refused as a gate: this run was not isolated, so it could read a basis file the project does not "
            "watch, and a pass would outlive a change to that file. Give the gate \"isolated\": true.")
UNWATCHED = ("Under an isolated gate, a file that is not here is one the project does not watch for this gate. "
             "File it under a domain the gate depends on, and take it off any ignore list.")


def missing(model_path):
    """Every basis file the model names that is not there to be read, with what rests on it."""
    raw = json.loads(model_path.read_text(encoding="utf-8"))
    root = model_path.resolve().parent
    owners = [("every check", raw.get("basis_files") or [])]
    owners += [("check " + str(item.get("id")), item.get("basis_files") or []) for item in raw.get("checks") or []]
    return ["{0}, which {1} rests on".format(name, owner) for owner, files in owners for name in files
            if isinstance(name, str) and not (root / name).is_file()]


def why_not(out):
    """One sentence a person can act on when the contrast is not identified."""
    if out["status"] == "inconsistent":
        return "Not identified: the current readings contradict each other under the declared model. " + out["next"]
    said = "Not identified: two states fit every current reading and give different answers."
    if out["expired"]:
        said += " Readings no longer counted under the current model and basis: " + ", ".join(out["expired"]) + "."
    batch = out["follow_up"]
    if "checks" in batch:
        return said + " Acquire " + ", ".join(batch["checks"]) + " (cost " + batch["cost"] + ")."
    return said + " No listed check can settle it. Seek a new kind of observation."


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print("usage: taos_gate.py MODEL READINGS", file=sys.stderr)
        return 2
    if "files" not in os.environ.get("TAOS_ISOLATED", "").split():
        print(OPEN_RUN, file=sys.stderr)
        return 3
    model_path, records_path = Path(args[0]), Path(args[1])
    try:
        import check_span
        gone = missing(model_path)
        if gone:
            print(json.dumps({"status": "invalid input", "reason": "Basis file not here: " + "; ".join(gone)}),
                  file=sys.stderr)
            print(UNWATCHED, file=sys.stderr)
            return 2
        out = check_span.assess(check_span.load_model(model_path),
                                json.loads(records_path.read_text(encoding="utf-8")))
    except (ImportError, ValueError, TypeError, KeyError, AttributeError, ZeroDivisionError, OSError) as exc:
        print(json.dumps({"status": "invalid input", "reason": str(exc)}), file=sys.stderr)
        if isinstance(exc, (ImportError, FileNotFoundError)):
            print(UNWATCHED, file=sys.stderr)
        return 2
    print(json.dumps(out, indent=2, sort_keys=True))
    if out["status"] != "identified":
        print(why_not(out), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Regenerate every frozen check-span record using only the standard library."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path


def main():
    directory = Path(__file__).resolve().parent
    protocols = {
        "PREDICTIONS.md": "b187d39b41b81629697b86d535e4c81926a74e556ba9a791f90392d1db8f8cb2",
        "PREDICTIONS_HISTORIES.md": "e6e2ef189e182f6fd9f6b046638c07cae0ce479cdb80d77806e1ff0cb38e7a6a",
        "PREDICTIONS_SUPPORT.md": "09650b77ea5c9c5c37a0b87a40613508110f21ca9e99c8383eb0c3129bfe80d2",
    }
    for name, expected in protocols.items():
        actual = hashlib.sha256((directory / name).read_bytes()).hexdigest()
        if actual != expected:
            raise SystemExit("Frozen protocol differs: " + name)
    studies = {}
    for script, record in [("challenge_span","observed"), ("history_span","histories")]:
        command = [sys.executable, "-B", str(directory / (script + ".py")), str(directory.parent)]
        generated = json.loads(subprocess.check_output(command, text=True))
        saved = json.loads((directory / (record + ".json")).read_text(encoding="utf-8"))
        if generated != saved:
            raise SystemExit("Replay differs from the retained record: " + record)
        if not generated["pass"]:
            raise SystemExit("A conformance prediction failed: " + record)
        studies[record] = generated
    designs = studies["observed"]
    histories = studies["histories"]
    print("Every regenerated case matches its retained record. The three frozen protocols match.")
    print(f"Separate designs: {len(designs['seeds'])}. Calibration chains: {len(designs['chains'])}.")
    print(f"Paired histories: {len(histories['cases'])}.")
    for name, value in sorted(histories["summary"].items()):
        print(f"  {name}: {value}")


if __name__ == "__main__":
    main()

"""Replay the exact synthetic calibration intervention in a temporary directory."""

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from check_span import assess, bind, load_model


def replay(directory):
    source = Path(__file__).resolve().parent
    for name in ("model.json", "calibration.txt", "reference.txt"):
        shutil.copyfile(source / name, directory / name)

    definition = directory / "model.json"
    model = load_model(definition)
    records = json.loads((source / "channels.json").read_text())
    first = assess(model, records)
    reference = first["follow_up"]["checks"]
    if reference != ["offset_reference"]:
        raise RuntimeError("The proposed follow-up should measure the shared offset.")
    records.append(bind(model, reference[0], 0))
    measured = assess(model, records)

    (directory / "reference.txt").write_text("The reference now measures signal plus offset.\n")
    revised = json.loads(definition.read_text())
    method = next(check for check in revised["checks"] if check["id"] == reference[0])
    method["row"] = [1, 1]
    definition.write_text(json.dumps(revised))
    current = load_model(definition)
    expired = assess(current, records, measured)
    remeasured = assess(current, records + [bind(current, reference[0], 1)], measured)
    return [first, measured, expired, remeasured]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print the certificates and readings")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        steps = replay(Path(folder))
    if options.json:
        print(json.dumps(steps, indent=2))
    else:
        labels = ("Two channels read 1", "Independent offset reference reads 0",
                  "Reference calibration changes", "Revised reference reads 1")
        for label, step in zip(labels, steps):
            value = " (signal = " + step["value"] + ")" if "value" in step else ""
            print(f"{label}: {step['status']}{value}. {step['next']}")
            if "follow_up" in step and "checks" in step["follow_up"]:
                print("  Follow-up:", ", ".join(step["follow_up"]["checks"]))
    states = [s["status"] for s in steps]
    return int(states != ["underdetermined", "identified", "underdetermined", "underdetermined"]
               or steps[1].get("value") != "1" or steps[-1]["follow_up"]["status"] != "no resolving batch"
               or steps[2]["expired"] != ["offset_reference"]
               or steps[-1]["prior_point_witness"] == "applies")


if __name__ == "__main__":
    raise SystemExit(main())

"""Verify a portable timing checkpoint with the standard library, without executing its recipe."""
import argparse
import base64
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
from statistics import mean
import sys


class TimingPayloads(HTMLParser):
    """Read only the named, inert JSON elements in the portable page."""

    names = {"timing-checkpoints", "timing-source"}

    def __init__(self):
        super().__init__()
        self.active = None
        self.documents = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        key = attrs.get("id")
        if key in self.names:
            if key in self.documents or tag != "script" or attrs.get("type") != "application/json":
                raise ValueError(f"Invalid or repeated evidence element {key}")
            self.active = key
            self.documents[key] = ""

    def handle_data(self, data):
        if self.active:
            self.documents[self.active] += data

    def handle_endtag(self, tag):
        if tag == "script":
            self.active = None


def timing_equal(label, actual, expected):
    if actual != expected:
        raise ValueError(f"{label} differs from the selected record")


def timing_bytes(label, encoded, fingerprint):
    raw = base64.b64decode(encoded, validate=True)
    timing_equal(f"{label} SHA-256", hashlib.sha256(raw).hexdigest(), fingerprint)
    return raw


def timing_fingerprint(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def timing_unique(rows, **keys):
    matches = [row for row in rows if all(row.get(key) == value for key, value in keys.items())]
    if len(matches) != 1:
        raise ValueError(f"Expected one record matching {keys}")
    return matches[0]


def verify_timing_record(record, payloads, inputs):
    cap = payloads["timing-" + record]
    snapshot = json.loads(timing_bytes("checkpoint", cap["bytes"], cap["sha256"]))
    contents = {key: value for key, value in snapshot.items() if key != "snapshotSha256"}
    timing_equal("native export", timing_fingerprint(contents), snapshot["snapshotSha256"])
    timing_equal("configuration", timing_fingerprint(snapshot["config"]), snapshot["configSha256"])

    comparison = timing_unique(snapshot["campaigns"], stageId="comparison", id="trial")
    inventory = timing_unique(snapshot["campaigns"], stageId="inventory", id="trial")
    for campaign in (comparison, inventory):
        timing_equal("native review", timing_fingerprint(campaign["report"]), campaign["reviewSha256"])
        binding = campaign["contract"]
        expected = "current" if binding["recordedSha256"] == binding["currentSha256"] else "reassessment-required"
        timing_equal("contract binding", binding["status"], expected)
    output = timing_unique(comparison["report"]["outputs"], id="elapsed")
    counted = timing_unique(inventory["report"]["outputs"], id="sample-counts")
    for result in (output, counted):
        timing_equal("arithmetic standing", result["standing"], "holds")
        timing_equal("output counts", (result["expected_count"], result["reported_count"]), (1, 1))
    timing_equal("inventory contract", inventory["contract"]["status"], "current")
    timing_equal("comparison contract", comparison["contract"]["status"],
                 "reassessment-required" if record == "reopened" else "current")
    decoded = {}
    for label, basis in (("observations", "input"), ("protocol", "settings"), ("method", "recipe")):
        digest = output["basis"][basis]
        timing_equal(label + " inventory basis", counted["basis"][basis], digest)
        timing_equal(label + " declared digest", inputs[label]["sha256"], digest)
        decoded[label] = timing_bytes(label, inputs[label]["base64"], digest)
    timing_equal("inventory declared digest", inputs["inventory"]["sha256"], counted["receipt_sha256"])
    counts = json.loads(timing_bytes("inventory", inputs["inventory"]["base64"], counted["receipt_sha256"]))
    result = json.loads(timing_bytes("result", cap["calculation"], output["receipt_sha256"]))
    protocol, runs = json.loads(decoded["protocol"]), json.loads(decoded["observations"])
    timing_equal("unit", protocol["unit"], "milliseconds")
    a, b = protocol["reference"], protocol["candidate"]
    groups = ("small", "large")
    for version in (a, b):
        timing_equal("workload sizes", set(runs[version]), set(groups))
        if not all(isinstance(values, list) and values and all(type(x) is int for x in values)
                   for values in runs[version].values()):
            raise ValueError("Expected finite, whole-millisecond observations in each group")
        timing_equal("inventory count", sum(map(len, runs[version].values())), counts[version])
    if record == "revised":
        value = {group: mean(runs[b][group]) - mean(runs[a][group]) for group in groups}
        timing_equal("within-size differences", result["bMinusAMs"], value)
    else:
        value = {version: mean(runs[version]["small"] + runs[version]["large"]) for version in (a, b)}
        timing_equal("pooled means", result["meanMs"], value)
    pending = timing_unique(snapshot["pendingHumanJudgment"], campaignId="trial", stageId="comparison",
                            reviewSha256=comparison["reviewSha256"])
    return {"record": record, "unit": protocol["unit"], "population": protocol["population"],
            "observations": sum(counts.values()), "result": result, "comparisonContract": comparison["contract"]["status"],
            "inventoryContract": inventory["contract"]["status"], "openHumanQuestion": pending["reason"],
            "checkpointSha256": cap["sha256"], "nativeReviewSha256": comparison["reviewSha256"],
            "resultSha256": output["receipt_sha256"], "recipeSha256": output["basis"]["recipe"]}


def timing_main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timing", action="store_true", help="verify the saved timing study")
    parser.add_argument("--record", choices=["original", "reopened", "revised"], help="select one historical checkpoint")
    parser.add_argument("--input", type=Path, default=Path(__file__).with_name("INPUTS.html"))
    args = parser.parse_args(argv)
    try:
        parts = TimingPayloads()
        parts.feed(args.input.read_text(encoding="utf-8"))
        parts.close()
        timing_equal("evidence elements", set(parts.documents), parts.names)
        checkpoints = json.loads(parts.documents["timing-checkpoints"])
        inputs = json.loads(parts.documents["timing-source"])
        records = [args.record] if args.record else ["original", "reopened", "revised"]
        results = [verify_timing_record(record, checkpoints, inputs) for record in records]
    except (KeyError, ValueError, TypeError, OSError) as exc:
        parser.exit(1, f"Timing replay stopped. {exc}\n")
    print(json.dumps(results, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    timing_main(sys.argv[1:])

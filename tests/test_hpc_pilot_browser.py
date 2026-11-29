"""The page and the command line must write the same plan and the same receipt bytes from one case file."""
import copy
from html import escape
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from taos_core import hpc_pilot as pilot

REPO = Path(__file__).resolve().parents[1]
CASES = sorted((REPO / "examples/hpc/pilot").glob("*.json"))
SCRIPT = """
const engine = require(process.argv[1]);
const jobs = JSON.parse(require("fs").readFileSync(0, "utf8"));
const out = jobs.map(job => {
  try {
    if (job.op === "plan") return engine.plan(job.case);
    if (job.op === "read") return engine.read(job.case, job.pilot, job.observations, job.seal);
    if (job.op === "verify") { const r = engine.verify(job.receipt, job.case); return {status: r.status, current: r.current}; }
  } catch (error) { if (error instanceof engine.PilotError) return {error: true}; throw error; }
});
process.stdout.write(JSON.stringify(out));
"""


def python(job):
    try:
        if job["op"] == "plan":
            return pilot.plan(job["case"])
        if job["op"] == "read":
            return pilot.read(job["case"], job["pilot"], job["observations"], job.get("seal"))
        report = pilot.verify(job["receipt"], job["case"])
        return {"status": report["status"], "current": report["current"]}
    except pilot.TaosError:
        return {"error": True}


@unittest.skipUnless(shutil.which("node"), "the browser engine needs Node.js to run outside a browser")
class BrowserAndCommandLineAgree(unittest.TestCase):
    def jobs(self):
        jobs = []
        for path in CASES:
            case = pilot.read_json(path, "case")
            jobs.append({"op": "plan", "case": case})
            if case["id"] == "range-change":
                other_build = copy.deepcopy(case)
                other_build["observed"]["witness-other-build"] = 37
                jobs.append({"op": "plan", "case": other_build})
                chosen = "both-witnesses"
                members = pilot.check_case(other_build)["pilots"][chosen]["probes"]
                observed = {key: value for key, value in other_build["worlds"]["stale"]["observations"].items()
                            if key in members}
                jobs.append({"op": "read", "case": other_build, "pilot": chosen, "observations": observed})
            tight = dict(copy.deepcopy(case), budget=1)
            jobs.append({"op": "plan", "case": tight})
            for chosen in case["pilots"]:
                members = chosen["probes"]
                for name, world in case["worlds"].items():
                    observed = {key: value for key, value in world["observations"].items() if key in members}
                    jobs.append({"op": "read", "case": case, "pilot": chosen["id"], "observations": observed})
                    jobs.append({"op": "read", "case": tight, "pilot": chosen["id"], "observations": observed})
                    partial = dict(list(observed.items())[:1])
                    jobs.append({"op": "read", "case": case, "pilot": chosen["id"], "observations": partial})
                    receipt = pilot.read(case, chosen["id"], observed)
                    jobs.append({"op": "verify", "case": case, "receipt": receipt})
                    jobs.append({"op": "verify", "case": dict(copy.deepcopy(case), revision="9"), "receipt": receipt})
                    jobs.append({"op": "verify", "case": case, "receipt": dict(receipt, state="decided", hypothesis="null")})
                    jobs.append({"op": "verify", "case": case, "receipt": dict(receipt, engine="other")})
                    for key, value in (("pilot", [chosen["id"]]), ("observations", [1])):
                        odd = dict(receipt, **{key: value})
                        odd["receipt_sha256"] = pilot.digest({k: v for k, v in odd.items() if k != "receipt_sha256"})
                        jobs.append({"op": "verify", "case": case, "receipt": odd})
                jobs.append({"op": "read", "case": case, "pilot": chosen["id"], "observations": {members[0]: -1}})
                jobs.append({"op": "read", "case": case, "pilot": chosen["id"], "observations": {}, "seal": "0" * 64})
            for edit in (lambda c: c["pilots"][0].update(probes=[[c["pilots"][0]["probes"][0]]]),
                         lambda c: c["probes"][-1].update(region=["x"]), lambda c: c["probes"][0].update(kind=["control"])):
                broken = copy.deepcopy(case)
                edit(broken)
                jobs.append({"op": "plan", "case": broken})
            reordered = copy.deepcopy(case)
            reordered["pilots"].reverse()
            reordered["hypotheses"].reverse()
            jobs.append({"op": "plan", "case": reordered})
            numbered = json.loads(json.dumps(case).replace('"stale"', '"2"').replace('"null"', '"10"').replace('"effect"', '"1"'))
            jobs.append({"op": "plan", "case": numbered})
            first = numbered["pilots"][-1]
            jobs.append({"op": "read", "case": numbered, "pilot": first["id"], "observations": {
                key: value for key, value in next(iter(numbered["worlds"].values()))["observations"].items()
                if key in first["probes"]}})
        return jobs

    def test_every_case_pilot_and_return_reads_identically(self):
        jobs = self.jobs()
        done = subprocess.run(["node", "-e", SCRIPT, str(REPO / "site/assets/hpc-pilot.js")],
                              input=json.dumps(jobs), capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        browser = json.loads(done.stdout)
        self.assertEqual(len(browser), len(jobs))
        self.assertGreater(len(jobs), 150)
        for job, theirs in zip(jobs, browser):
            self.assertEqual(json.loads(json.dumps(python(job))), theirs, {k: v for k, v in job.items() if k != "case"})

    def test_text_outside_ascii_hashes_identically(self):
        value = {"é": "0–60 °C “quoted” \\ / \t tab", "a": [1, 0, 9007199254740991, True, None], "ß": {"z": "\u0001"}}
        done = subprocess.run(["node", "-e", "const e=require(process.argv[1]);"
                               "process.stdout.write(e.digest(JSON.parse(require('fs').readFileSync(0,'utf8'))))",
                               str(REPO / "site/assets/hpc-pilot.js")], input=json.dumps(value), capture_output=True, text=True)
        self.assertEqual(done.stdout, pilot.digest(value), done.stderr)

    def test_names_past_the_basic_plane_keep_one_order(self):
        """Found by an independent check: Python orders names by code point, the browser's sort by UTF-16 unit."""
        case = pilot.read_json(CASES[0], "case")
        case["change"]["metadata"] = {"\ufa11サイト": "S45", "\U00020bb7サイト": "S85", "z": "\U0001f600", "\uffff": 1}
        chosen = case["pilots"][-1]
        observed = {key: 0 for key in chosen["probes"]}
        jobs = [{"op": "plan", "case": case}, {"op": "read", "case": case, "pilot": chosen["id"], "observations": observed}]
        done = subprocess.run(["node", "-e", SCRIPT, str(REPO / "site/assets/hpc-pilot.js")],
                              input=json.dumps(jobs), capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        for job, theirs in zip(jobs, json.loads(done.stdout)):
            mine = python(job)
            self.assertNotIn("error", mine)
            self.assertEqual(json.loads(json.dumps(mine)), theirs)

    def test_half_a_character_and_a_repeated_name_are_refused_by_both(self):
        text = CASES[0].read_text(encoding="utf-8")
        variants = [text.replace('"units"', extra + ', "units"', 1) for extra in (
            '"note": "\\ud83d"', '"note": "\\ude00 alone"', '"\\ud83d": 1', '"units": "x"', '"\\u0075nits": "x"',
            '"deep": {"a": 1, "b": [{"a": 1, "a": 2}]}')]
        fine = text.replace('"units"', '"note": "\\ud83d\\ude00 : \\"units\\": {", "deep": [{"a": 1}, {"a": 1}], "units"', 1)
        script = ("const e=require(process.argv[1]);const out=JSON.parse(require('fs').readFileSync(0,'utf8')).map(t=" + ">" + "{"
                  "try{e.plan(e.parse(t));return 'accepted'}catch(x){if(x instanceof e.PilotError)return 'refused';throw x}});"
                  "process.stdout.write(JSON.stringify(out))")
        done = subprocess.run(["node", "-e", script, str(REPO / "site/assets/hpc-pilot.js")],
                              input=json.dumps([text, fine] + variants), capture_output=True, text=True)
        self.assertEqual(json.loads(done.stdout), ["accepted"] * 2 + ["refused"] * len(variants), done.stderr)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "case.json"
            for index, variant in enumerate([fine] + variants):
                path.write_bytes(variant.encode("utf-8"))
                if index:
                    with self.assertRaises(pilot.TaosError):
                        pilot.plan(pilot.read_json(path, "case"))
                else:
                    pilot.plan(pilot.read_json(path, "case"))
            path.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))
            self.assertEqual(pilot.digest(pilot.read_json(path, "case")), pilot.digest(pilot.read_json(CASES[0], "case")))

    def test_a_number_written_another_way_is_refused_by_both(self):
        """Found by an independent check: 8.0 and 8 hashed differently in Python and the browser."""
        text = CASES[0].read_text(encoding="utf-8")
        variants = [re.sub(r'"budget": \d+', '"budget": ' + odd, text) for odd in ("60.0", "6e1", "-60", "9007199254740993")]
        variants.append(text.replace('"units"', '"metadata": {"previous": 1.0}, "units"'))
        self.assertEqual(len({text, *variants}), 6)
        script = ("const e=require(process.argv[1]);const out=JSON.parse(require('fs').readFileSync(0,'utf8')).map(t=>{"
                  "try{e.plan(e.parse(t));return 'accepted'}catch(x){if(x instanceof e.PilotError)return 'refused';throw x}});"
                  "process.stdout.write(JSON.stringify(out))")
        done = subprocess.run(["node", "-e", script, str(REPO / "site/assets/hpc-pilot.js")],
                              input=json.dumps([text] + variants), capture_output=True, text=True)
        self.assertEqual(json.loads(done.stdout), ["accepted"] + ["refused"] * len(variants), done.stderr)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "case.json"
            for variant in variants:
                path.write_text(variant, encoding="utf-8")
                with self.assertRaisesRegex(pilot.TaosError, "whole number"):
                    pilot.plan(pilot.read_json(path, "case"))
        self.assertIn("Check case.a[1].b.", pilot.portable({"a": [1, {"b": 1.0}]}))
        with self.assertRaisesRegex(pilot.TaosError, "whole number.*case.metadata.previous"):
            pilot.plan(dict(pilot.read_json(CASES[0], "case"), metadata={"previous": 1.0}))


class PageCarriesTheDecision(unittest.TestCase):
    """The page reads before its script runs, and a finding names the exact source that reproduces it."""

    def setUp(self):
        sys.path.insert(0, str(REPO / "site"))
        import hpc_pilot as page
        self.page = page

    def test_a_release_page_links_the_archive_of_its_own_commit(self):
        html = self.page.render("../source/thesisanalysisos-0123456789ab.zip")
        self.assertIn('<a href="../source/thesisanalysisos-0123456789ab.zip" data-pilot-source data-source-download download>', html)
        self.assertNotIn("data-pilot-source", self.page.render())

    def test_the_reading_without_scripts_is_what_the_command_prints(self):
        html = self.page.render()
        case = pilot.read_json(REPO / "examples/hpc/pilot/range-change.json", "case")
        self.assertIn(escape(pilot.plan_text(case, pilot.plan(case))), html)
        self.assertEqual(json.loads(html.split('id="hpc-pilot-cases">')[1].split("</script>")[0])[0], case)


if __name__ == "__main__":
    unittest.main()

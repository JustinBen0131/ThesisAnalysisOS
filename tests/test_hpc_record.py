"""The campaign record: attempts by final state, time by kind, what the time bought, and distance to the target."""
import contextlib
import copy
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from taos_core import cli, hpc, progress

EXAMPLES = Path(__file__).resolve().parents[1] / "examples/hpc"
KINDS = ("worker_seconds", "core_seconds", "gpu_seconds")


class Campaign:
    """A private copy of an example packet whose accounting record a test can rewrite."""
    def __init__(self, case, source):
        self.root = Path(tempfile.mkdtemp())
        case.addCleanup(shutil.rmtree, self.root, True)
        shutil.copytree(source, self.root / "packet")
        self.root = self.root / "packet"
        self.packet = hpc.read_packet(self.root / "campaign.json")
        self.file = self.root / self.packet["accounting"]["file"]
        self.attempts = json.loads(self.file.read_text())["attempts"]
        self.stated = None

    def report(self):
        record = {"format": "taos.hpc.accounting.v1", "attempts": self.attempts}
        if self.stated is not None:
            record["resource_time"] = self.stated
        self.file.write_text(json.dumps(record))
        self.packet["accounting"]["sha256"] = hashlib.sha256(self.file.read_bytes()).hexdigest()
        return hpc.review(self.packet, self.root)

    def bought(self):
        return {row["standing"]: row for row in self.report()["accounting"]["bought"]}


class RecordTests(unittest.TestCase):
    def gpu(self):
        return Campaign(self, EXAMPLES / "gpu")

    def sensor(self):
        return Campaign(self, EXAMPLES)

    def test_each_output_takes_one_of_the_four_words_and_the_target_counts_them(self):
        report = self.gpu().report()
        self.assertEqual([(row["id"], row["action"], row["standing"]) for row in report["outputs"]],
                         [("stack-01", "keep", "holds"), ("stack-02", "keep", "holds"), ("stack-03", "inspect", "stale"),
                          ("stack-04", "retry", "fails"), ("stack-05", "wait", "unknown"), ("stack-06", "inspect", "unknown")])
        self.assertEqual(report["target"], {"holds": 2, "fails": 1, "stale": 1, "unknown": 2, "listed": 6, "reached": False})
        self.assertEqual(hpc.target_lines(report),
                         ["Target: all 6 listed outputs hold. Now 2 of 6 hold. 1 fails, 1 is stale and 2 are unknown.",
                          "To reach it: inspect stack-03 and stack-06; wait for stack-05; review a retry of stack-04."])

    def test_every_recorded_second_is_placed_once_by_what_it_was_for(self):
        campaign = self.gpu()
        measured = campaign.report()["accounting"]
        self.assertEqual([(row["standing"], row["attempts"], row["worker_seconds"], row["core_seconds"], row["gpu_seconds"])
                          for row in measured["bought"]],
                         [("holds", 2, 1300, 5200, 1300), ("fails", 2, 1200, 4800, 1200),
                          ("stale", 1, 600, 2400, 600), ("unknown", 2, 1050, 4200, 1050)])
        self.assertEqual((measured["worker_seconds"], measured["core_seconds"], measured["gpu_seconds"]), (4150, 16600, 4150))
        self.assertEqual(measured["states"], {"finished": 4, "timed_out": 1, "out_of_memory": 1, "running": 1})
        self.assertEqual(measured["recorded"], {"state": 7, "core_seconds": 7, "gpu_seconds": 7})
        self.assertEqual(measured["unplaced"], [])
        for source in (EXAMPLES, EXAMPLES / "gpu"):
            measured = Campaign(self, source).report()["accounting"]
            self.assertEqual(sum(row["attempts"] for row in measured["bought"]), measured["attempts"])
            for kind in KINDS:
                self.assertEqual(sum(row[kind] or 0 for row in measured["bought"]), measured[kind] or 0)

    def test_a_record_with_only_worker_seconds_still_reads_and_is_placed(self):
        report = self.sensor().report()
        measured = report["accounting"]
        self.assertEqual((measured["worker_seconds"], measured["attempts"], measured["outputs"]), (220, 3, 3))
        self.assertEqual((measured["core_seconds"], measured["gpu_seconds"], measured["states"]), (None, None, {}))
        self.assertEqual(hpc.accounting_line(measured, 3),
                         "220 recorded worker-seconds across 3 attempt(s) covering 3 of 3 listed outputs.")
        self.assertEqual(hpc.time_lines(report), ["What the recorded time bought:",
                                                  "  Behind outputs that hold: 200 worker-seconds across 2 attempts.",
                                                  "  Ended without a usable output: 20 worker-seconds across 1 attempt."])
        self.assertEqual(hpc.target_lines(report),
                         ["Target: all 3 listed outputs hold. Now 2 of 3 hold. 1 fails.",
                          "To reach it: review a retry of C.",
                          "The proposed batch covers every output that needs a run: about 90 worker-seconds."])
        snapshot = progress.snapshot(report)
        self.assertEqual(snapshot["accounting"]["worker_seconds"], 220)

    def test_an_attempt_that_ended_early_is_lost_time_even_when_its_output_now_holds(self):
        bought = self.gpu().bought()
        campaign = self.gpu()
        timed_out = next(a for a in campaign.attempts if a["id"] == "4102")
        self.assertEqual(timed_out["state"], "timed_out")
        timed_out["state"] = "finished"
        campaign.packet["returns"][1].pop("attempt")
        moved = campaign.bought()
        self.assertEqual(bought["fails"]["worker_seconds"] - moved["fails"]["worker_seconds"], 900)
        self.assertEqual(moved["unknown"]["worker_seconds"] - bought["unknown"]["worker_seconds"], 900 + 700)
        self.assertEqual(moved["holds"]["worker_seconds"], 600)

    def test_two_finished_attempts_need_the_return_to_name_the_one_behind_it(self):
        campaign = self.gpu()
        campaign.attempts.append({"id": "4109", "output": "stack-01", "state": "finished", "worker_seconds": 50})
        named = campaign.report()
        self.assertEqual(named["accounting"]["unplaced"], [])
        placed = {row["standing"]: row for row in named["accounting"]["bought"]}
        self.assertEqual((placed["holds"]["worker_seconds"], placed["stale"]["worker_seconds"]), (1300, 650))
        for name in (None, "4999", 7):
            with self.subTest(name=name):
                if name is None:
                    campaign.packet["returns"][0].pop("attempt")
                else:
                    campaign.packet["returns"][0]["attempt"] = name
                report = campaign.report()
                self.assertEqual(report["accounting"]["unplaced"], ["stack-01"])
                placed = {row["standing"]: row for row in report["accounting"]["bought"]}
                self.assertEqual((placed["holds"]["worker_seconds"], placed["unknown"]["worker_seconds"]), (700, 1050 + 650))
                self.assertIn("More than one attempt could stand behind stack-01. "
                              "Name the attempt in each return to place their time.", hpc.time_lines(report))
        self.assertEqual(report["outputs"][0]["standing"], "holds", "the output's own standing does not depend on the time")

    def test_an_unreadable_state_or_time_leaves_the_whole_record_unknown_without_echoing_ids(self):
        for field, value in (("state", "COMPLETED"), ("state", 4), ("gpu_seconds", 1.5), ("gpu_seconds", -1),
                             ("core_seconds", "80"), ("core_seconds", True)):
            with self.subTest(field=field, value=value):
                campaign = self.gpu()
                campaign.attempts[0][field] = value
                measured = campaign.report()["accounting"]
                self.assertIsNone(measured["worker_seconds"])
                self.assertIsNone(measured["bought"])
                self.assertIn("Cannot use the accounting record.", measured["reason"])
                self.assertNotIn("4101", measured["reason"])
                self.assertEqual(hpc.time_lines({"accounting": measured}), [])

    def test_the_report_repeats_where_the_record_says_its_time_comes_from(self):
        scope = "Core and GPU seconds are resource time: what was held for an attempt, not how much of it was used."
        campaign = self.gpu()
        plain = campaign.report()
        self.assertIsNone(plain["accounting"]["resource_time"])
        self.assertIn(scope, plain["record"])
        self.assertFalse(any("states where they come from" in line for line in plain["record"]))
        campaign.stated = "Core and GPU seconds are cores and GPUs requested by the pod, times elapsed seconds."
        told = campaign.report()
        self.assertEqual(told["accounting"]["resource_time"], campaign.stated)
        self.assertIn(scope, told["record"])                      # the tool's own scope is said either way
        self.assertIn("The time record states where they come from: “" + campaign.stated + "”", told["record"])
        shipped = hpc.review(hpc.read_packet(EXAMPLES / "gpu" / "campaign.json"), EXAMPLES / "gpu")
        self.assertTrue(any("allocated by the scheduler" in line for line in shipped["record"]))
        for bad in (7, "", "two\nlines", "x" * 401):
            with self.subTest(bad=bad):
                campaign = self.gpu()
                campaign.stated = bad
                measured = campaign.report()["accounting"]
                self.assertIsNone(measured["worker_seconds"])
                self.assertIn("resource_time is one line of text", measured["reason"])

    def test_time_of_a_kind_recorded_on_some_attempts_says_how_many(self):
        campaign = self.sensor()
        campaign.attempts[0].update(gpu_seconds=90, state="finished")
        report = campaign.report()
        measured = report["accounting"]
        self.assertEqual((measured["gpu_seconds"], measured["core_seconds"]), (90, None))
        lines = hpc.time_lines(report)
        self.assertIn("  Behind outputs that hold: 200 worker-seconds and at least 90 GPU-seconds across 2 attempts. "
                      "GPU time recorded for 1 of 2.", lines)
        self.assertIn("  Ended without a usable output: 20 worker-seconds across 1 attempt. GPU time not recorded.", lines)
        self.assertEqual([(row["gpu_seconds"], row["recorded"]["gpu_seconds"]) for row in measured["bought"]],
                         [(90, 1), (None, 0), (None, 0), (None, 0)])
        self.assertIn("Final states: 1 finished. 2 not recorded.", lines)
        self.assertIn("GPU time was recorded for 1 of 3 attempts.", lines)

    def test_a_missing_time_is_never_shown_as_a_measured_zero(self):
        lost = ("4102", "4105")
        missing, zero = self.gpu(), self.gpu()
        for attempt in missing.attempts:
            if attempt["id"] in lost:
                attempt.pop("gpu_seconds")
        for attempt in zero.attempts:
            if attempt["id"] in lost:
                attempt["gpu_seconds"] = 0
        self.assertEqual((missing.bought()["fails"]["gpu_seconds"], missing.bought()["fails"]["recorded"]["gpu_seconds"]), (None, 0))
        self.assertEqual((zero.bought()["fails"]["gpu_seconds"], zero.bought()["fails"]["recorded"]["gpu_seconds"]), (0, 2))
        self.assertIn("  Ended without a usable output: 1,200 worker-seconds and 4,800 core-seconds across 2 attempts. "
                      "GPU time not recorded.", hpc.time_lines(missing.report()))
        self.assertIn("  Ended without a usable output: 1,200 worker-seconds, 4,800 core-seconds and 0 GPU-seconds "
                      "across 2 attempts.", hpc.time_lines(zero.report()))
        self.assertIn("GPU time was recorded for 5 of 7 attempts.", hpc.time_lines(missing.report()))
        missing.attempts[1]["gpu_seconds"] = 900
        self.assertIn("  Ended without a usable output: 1,200 worker-seconds, 4,800 core-seconds and at least 900 GPU-seconds "
                      "across 2 attempts. GPU time recorded for 1 of 2.", hpc.time_lines(missing.report()))

    def test_the_target_is_reached_only_when_every_listed_output_holds_and_the_manifest_agrees(self):
        campaign = self.sensor()
        failing = campaign.packet["returns"][2]
        failing["receipt"].update(count=2, passed=True)
        (campaign.root / failing["receipt"]["file"]).write_text("{}")
        failing["receipt"]["sha256"] = hashlib.sha256(b"{}").hexdigest()
        campaign.packet.pop("batch")
        report = campaign.report()
        self.assertTrue(report["target"]["reached"])
        self.assertEqual(hpc.target_lines(report), ["Target reached: all 3 listed outputs hold."])
        self.assertEqual(report["accounting"]["bought"][0]["worker_seconds"], 220)
        campaign.packet["manifest"]["total"] = 4
        report = campaign.report()
        self.assertFalse(report["target"]["reached"])
        self.assertEqual(hpc.target_lines(report),
                         ["Target: all 3 listed outputs hold. Now 3 of 3 hold. The manifest still needs reconciling."])

    def test_a_batch_states_its_gpu_and_core_time_and_holds_past_the_allocation(self):
        campaign = self.sensor()
        batch = campaign.packet["batch"]
        batch["measured"].update(gpu_seconds=90, core_seconds=360)
        report = campaign.report()
        self.assertEqual((report["batch"]["state"], report["batch"]["estimates"]["gpu_seconds"],
                          report["batch"]["estimates"]["core_seconds"]), ("owner_review", 90, 360))
        self.assertEqual(hpc.target_lines(report)[-1], "The proposed batch covers every output that needs a run: "
                                                        "about 90 worker-seconds, 360 core-seconds and 90 GPU-seconds.")
        batch["limits"].update(gpu_seconds=89, core_seconds=360, worker_seconds=91)
        held = campaign.report()["batch"]
        self.assertEqual(held["state"], "hold")
        self.assertEqual(held["issues"], ["The proposal needs 90 GPU-seconds. The available limit is 89."])
        self.assertEqual(held["warnings"], ["The estimate uses all 360 core-seconds. Allow headroom for variation."])
        self.assertTrue(hpc.target_lines(campaign.report())[-1].endswith("It is on hold."))
        batch["limits"]["gpu_seconds"] = 90
        self.assertEqual(campaign.report()["batch"]["state"], "owner_review")
        batch["limits"]["worker_seconds"] = 89
        self.assertIn("The proposal needs 90 worker-seconds. The available limit is 89.", campaign.report()["batch"]["issues"])
        batch["limits"]["worker_seconds"] = 90
        batch["measured"].pop("gpu_seconds")
        missing = campaign.report()["batch"]
        self.assertEqual(missing["state"], "hold")
        self.assertIn("measured.gpu_seconds", missing["issues"][0])
        for value in (None, 1.5, -1, "90", True):
            batch["measured"]["gpu_seconds"] = value
            self.assertEqual(campaign.report()["batch"]["state"], "hold")

    def test_a_batch_that_covers_part_of_the_run_says_how_much(self):
        campaign = self.sensor()
        for name in ("D", "E"):
            row = copy.deepcopy(campaign.packet["expected"][0])
            row["id"] = name
            row["basis"]["input"] = "source-" + name
            campaign.packet["expected"].append(row)
            campaign.packet["returns"].append({"id": name, "state": "unstarted", "source": "reconciled job inventory"})
        campaign.packet["manifest"]["total"] = 5
        report = campaign.report()
        self.assertEqual(hpc.target_lines(report),
                         ["Target: all 5 listed outputs hold. Now 2 of 5 hold. 1 fails and 2 are unknown.",
                          "To reach it: review a retry of C; plan the unstarted D and E.",
                          "The proposed batch covers 1 of 3 outputs that need a run: about 90 worker-seconds."])

    def test_the_command_prints_the_record_and_the_report_carries_it(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["hpc", "review", str(EXAMPLES / "gpu/campaign.json")])
        text = out.getvalue()
        for line in ("4,150 recorded worker-seconds across 7 attempt(s) covering 6 of 6 listed outputs.",
                     "  Behind outputs that hold: 1,300 worker-seconds, 5,200 core-seconds and 1,300 GPU-seconds across 2 attempts.",
                     "  Ended without a usable output: 1,200 worker-seconds, 4,800 core-seconds and 1,200 GPU-seconds across 2 attempts.",
                     "  Behind results since replaced or made for an earlier basis: 600 worker-seconds, 2,400 core-seconds "
                     "and 600 GPU-seconds across 1 attempt.",
                     "  Not yet known: 1,050 worker-seconds, 4,200 core-seconds and 1,050 GPU-seconds across 2 attempts.",
                     "Final states: 4 finished, 1 timed out, 1 out of memory and 1 running.",
                     "Target: all 6 listed outputs hold. Now 2 of 6 hold. 1 fails, 1 is stale and 2 are unknown."):
            self.assertIn(line + "\n", text)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["hpc", "review", str(EXAMPLES / "gpu/campaign.json"), "--json"])
        report = json.loads(out.getvalue())
        self.assertEqual(report["target"]["holds"], 2)
        self.assertEqual(report["record"], hpc.time_lines(report) + hpc.target_lines(report))
        self.assertEqual(len(report["record"]), 10)
        self.assertIn("Core and GPU seconds are resource time: what was held for an attempt, not how much of it was used.",
                      report["record"])
        self.assertIn("The time record states where they come from: “Core and GPU seconds are cores and GPUs allocated "
                      "by the scheduler, times elapsed seconds. They are not a measure of use.”", report["record"])
        self.assertEqual(report["accounting"]["bought"][0]["gpu_seconds"], 1300)

    def test_the_fictional_receipts_say_what_the_packet_says(self):
        packet = hpc.read_packet(EXAMPLES / "gpu/campaign.json")
        for row in packet["returns"]:
            receipt = row.get("receipt")
            if receipt:
                saved = json.loads((EXAMPLES / "gpu" / receipt["file"]).read_text())
                self.assertEqual((saved["stack"], saved["frames_checked"], saved["check"]),
                                 (row["id"], receipt["count"], receipt["basis"]["check"]))


if __name__ == "__main__":
    unittest.main()

"""A saved scheduler export becomes the attempts record a review reads. Nothing is contacted."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from taos_core import cli, hpc, hpc_account
from taos_core.util import TaosError

GPU = Path(__file__).resolve().parents[1] / "examples/hpc/gpu"
LISTED = {f"stack-0{number}" for number in range(1, 7)}
HEAD = "JobID|JobName|State|ElapsedRaw|CPUTimeRAW|AllocTRES\n"


def read(source, name, listed=LISTED, names=None):
    return hpc_account.convert(source, (GPU / "exports" / name).read_text(encoding="utf-8"), listed, names)


def hpc_account_args(export, out):
    import argparse
    return argparse.Namespace(source="slurm", export=Path(export), packet=None, names=None, out=Path(out))


def brief(result):
    return [(row["output"][-2:], row.get("state"), row["worker_seconds"], row.get("core_seconds"), row.get("gpu_seconds"))
            for row in result["record"]["attempts"]]


class AccountTests(unittest.TestCase):
    def test_the_example_record_is_what_the_slurm_reader_writes_from_the_saved_export(self):
        result = read("slurm", "sacct.txt")
        self.assertEqual(json.dumps(result["record"], indent=2) + "\n", (GPU / "returns/accounting.json").read_text())
        self.assertEqual((result["read"], result["left_out"]), (10, {"job steps": 2, "not an output in the packet": 1}))
        self.assertEqual(brief(result), [("01", "finished", 600, 2400, 600), ("02", "timed_out", 900, 3600, 900),
                                         ("02", "finished", 700, 2800, 700), ("03", "finished", 600, 2400, 600),
                                         ("04", "out_of_memory", 300, 1200, 300), ("05", "running", 400, 1600, 400),
                                         ("06", "finished", 650, 2600, 650)])
        self.assertEqual(len(read("slurm", "sacct.txt", None)["record"]["attempts"]), 8, "with no packet every job is kept")

    def test_each_scheduler_keeps_its_own_meaning_for_how_an_attempt_ended(self):
        condor = read("htcondor", "condor-history.json")
        self.assertEqual([(row["id"], row["state"], row["reported"]) for row in condor["record"]["attempts"]][1:6:3],
                         [("4102.0", "cancelled", "Removed"), ("4105.0", "held", "Held, code 34")])
        self.assertEqual([row[2:] for row in brief(condor)], [row[2:] for row in brief(read("slurm", "sacct.txt"))])
        pods = read("kubernetes", "pods.json")
        self.assertEqual([row[:3] for row in brief(pods)],
                         [("01", "finished", 600), ("02", "timed_out", 900), ("02", "finished", 700), ("03", "finished", 600),
                          ("04", "out_of_memory", 300), ("06", "finished", 650)])
        self.assertEqual(pods["left_out"], {"no elapsed time in the export": 1}, "a pod still running has no end time")
        cloud = read("aws", "batch-jobs.json")
        self.assertEqual([(row["id"], row["state"], row["reported"]) for row in cloud["record"]["attempts"]][1:5:3],
                         [("fictional-job-02#1", "preempted", "host ended"), ("fictional-job-04#1", "failed", "exit 137")])
        self.assertEqual(cloud["left_out"], {"no elapsed time in the export": 1})
        for result in (pods, cloud):
            self.assertTrue(all(row[3] == 4 * row[2] and row[4] == row[2] for row in brief(result)))

    def test_slurm_rows_keep_what_is_missing_missing(self):
        text = HEAD + ("1|a|CANCELLED by 1234|10|40|billing=4,cpu=4,mem=1G,node=1\n"
                       "2|b|SPECIAL_EXIT|10|40|cpu=4,gres/gpu:a100=2,gres/gpu=2\n"
                       "3|c|PENDING|0|0|\n"
                       "4|d|COMPLETED+|7|28|cpu=4,gres/gpu:a100=1,gres/gpu:t4=2\n"
                       "6|e|COMPLETED||28|cpu=4\n"
                       "10|g|COMPLETED|5|20|(null)\n"
                       "11|h|COMPLETED|5|20|cpu=4,gres/gpu:a100=N/A\n"
                       "12|i|COMPLETED|5|20|cpu=4,gres/gpu=N/A,gres/gpu:a100=2\n"
                       "5|f|COMPLETED|9|28|cpu=4\n")
        result = hpc_account.convert("slurm", text)
        rows = result["record"]["attempts"]
        self.assertEqual([(row["id"], row.get("state"), row["reported"], row.get("gpu_seconds", "none")) for row in rows],
                         [("1", "cancelled", "CANCELLED", 0), ("2", None, "SPECIAL_EXIT", 20), ("3", "queued", "PENDING", "none"),
                          ("4", "finished", "COMPLETED", 21), ("10", "finished", "COMPLETED", "none"),
                          ("11", "finished", "COMPLETED", "none"), ("12", "finished", "COMPLETED", "none"),
                          ("5", "finished", "COMPLETED", 0)])
        self.assertIn("allocated by the scheduler, times elapsed seconds. They are not a measure of use.",
                      result["record"]["resource_time"])
        self.assertEqual(result["left_out"], {"no elapsed time in the export": 1})
        with self.assertRaisesRegex(TaosError, "sacct -X --parsable2"):
            hpc_account.convert("slurm", "JobID|State\n1|COMPLETED\n")
        with self.assertRaisesRegex(TaosError, "not readable JSON"):
            hpc_account.convert("htcondor", "JobID|State\n")
        with self.assertRaisesRegex(TaosError, "list of jobs"):
            hpc_account.convert("aws", "{}")

    def test_a_names_file_maps_job_ids_or_names_to_outputs_and_rows_that_disagree_are_left_out(self):
        text = HEAD + "7|run-a|COMPLETED|5|5|cpu=1\n8|run-b|FAILED|6|6|cpu=1\n8|run-b|COMPLETED|6|6|cpu=1\n9||COMPLETED|6|6|cpu=1\n"
        result = hpc_account.convert("slurm", text, {"A", "B"}, {"7": "A", "run-b": "B"})
        self.assertEqual([(row["id"], row["output"], row["state"]) for row in result["record"]["attempts"]],
                         [("7", "A", "finished")])
        conflict = "job id repeated with a different final state"
        self.assertEqual(result["left_out"], {conflict: 2, "not an output in the packet": 1})
        self.assertEqual(hpc_account.convert("slurm", text)["left_out"], {conflict: 2, "no job name to match an output": 1})
        lines = text.splitlines()
        turned = "\n".join([lines[0], lines[1], lines[3], lines[2], lines[4]]) + "\n"
        self.assertEqual(hpc_account.convert("slurm", turned)["record"]["attempts"],
                         hpc_account.convert("slurm", text)["record"]["attempts"], "row order cannot choose a final state")

    def test_an_outcome_the_export_does_not_establish_stays_unrecorded(self):
        ads = [{"ClusterId": 1, "ProcId": 0, "JobBatchName": "A", "JobStatus": 4, "RemoteWallClockTime": 10},
               {"ClusterId": 2, "ProcId": 0, "JobBatchName": "A", "JobStatus": 4, "RemoteWallClockTime": 10, "ExitCode": 0},
               {"ClusterId": 3, "ProcId": 0, "JobBatchName": "A", "JobStatus": 4, "RemoteWallClockTime": 10, "ExitBySignal": True},
               {"ClusterId": 4, "ProcId": 0, "JobBatchName": "A", "JobStatus": 4, "RemoteWallClockTime": 10,
                "ExitBySignal": False, "ExitCode": 3},
               {"ClusterId": 5, "ProcId": 0, "JobBatchName": "A", "JobStatus": 4, "RemoteWallClockTime": 10,
                "ExitBySignal": False, "ExitCode": 0}]
        rows = hpc_account.convert("htcondor", json.dumps(ads))["record"]["attempts"]
        self.assertEqual([(row.get("state"), row["reported"]) for row in rows],
                         [(None, "Completed"), (None, "Completed"), ("failed", "Completed"), ("failed", "Completed"),
                          ("finished", "Completed")])
        self.assertTrue(all("gpu_seconds" not in row and "core_seconds" not in row for row in rows))
        jobs = {"jobs": [{"jobName": "A", "jobId": "j", "status": "FAILED",
                          "attempts": [{"startedAt": 1000, "stoppedAt": 11000, "container": {}}]}]}
        self.assertEqual([(row.get("state"), row["reported"], row["worker_seconds"])
                          for row in hpc_account.convert("aws", json.dumps(jobs))["record"]["attempts"]],
                         [(None, "no exit code", 10)])

    def test_aws_children_with_a_shared_job_name_keep_their_own_retried_attempts(self):
        def job(ident, codes):
            return {"jobId": ident, "jobName": "pilot", "container": {"resourceRequirements": [{"type":"VCPU","value":"0.25"}]},
                    "attempts": [{"startedAt":1000, "stoppedAt":9000, "container":{"exitCode":code}} for code in codes]}
        jobs = {"jobs":[job("parent:0", [137,0]), job("parent:1", [0]), job("", [0])]}
        names = {"parent:0":"shard-00000", "parent:1":"shard-00001", "pilot":"unmapped-child"}
        result = hpc_account.convert("aws", json.dumps(jobs), {"shard-00000","shard-00001"}, names)
        self.assertEqual([(r["id"],r["output"],r["state"],r["core_seconds"]) for r in result["record"]["attempts"]],
                         [("parent:0#1","shard-00000","failed",2), ("parent:0#2","shard-00000","finished",2),
                          ("parent:1#1","shard-00001","finished",2)])
        self.assertEqual(result["left_out"], {"no job id":1})
        names["parent:0#1"] = "explicit-attempt"
        rows = hpc_account.convert("aws", json.dumps(jobs), names=names)["record"]["attempts"]
        self.assertEqual(rows[0]["output"], "explicit-attempt")

    def test_the_same_row_saved_twice_is_one_attempt_and_a_conflict_names_what_differs(self):
        row = "8|run-b|COMPLETED|6|24|cpu=4,gres/gpu=1\n"
        twice = hpc_account.convert("slurm", HEAD + "7|run-a|COMPLETED|5|5|cpu=1\n" + row + row + row)
        self.assertEqual([(item["id"], item["worker_seconds"], item["core_seconds"], item["gpu_seconds"])
                          for item in twice["record"]["attempts"]], [("7", 5, 5, 0), ("8", 6, 24, 6)])
        self.assertEqual(twice["left_out"], {"identical repeat of a row already read": 2})
        self.assertEqual(twice["read"], 4)
        for other, words in (("8|run-b|COMPLETED|9|36|cpu=4,gres/gpu=1\n", "elapsed time, core time and GPU time"),
                             ("8|run-c|COMPLETED|6|24|cpu=4,gres/gpu=1\n", "job name"),
                             ("8|run-b|COMPLETED|6|24|cpu=4\n", "GPU time"),
                             ("8|run-b|TIMEOUT|6|24|cpu=4,gres/gpu=1\n", "final state")):
            with self.subTest(words=words):
                for text in (HEAD + row + other, HEAD + other + row):     # the order saved must not matter
                    result = hpc_account.convert("slurm", text)
                    self.assertEqual(result["record"]["attempts"], [])
                    self.assertEqual(result["left_out"], {"job id repeated with a different " + words: 2})

    def test_every_supported_export_can_return_to_a_brief_and_review_in_its_own_setting(self):
        samples = {"slurm":"sacct.txt", "htcondor":"condor-history.json", "kubernetes":"pods.json", "aws":"batch-jobs.json"}
        self.assertEqual(set(samples), set(hpc_account.READERS))
        question = "Can we use stack-01?"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for setting, filename in samples.items():
                with self.subTest(setting=setting):
                    record = read(setting, filename, {"stack-01"})["record"]
                    evidence = root / "accounting.json"
                    evidence.write_text(json.dumps(record), encoding="utf-8")
                    packet = {"format":hpc.EVIDENCE, "question":question, "setting":setting,
                              "manifest":{"reference":"One output on the observing list", "total":1},
                              "expected":[{"id":"stack-01"}],
                              "accounting":{"file":evidence.name, "sha256":hashlib.sha256(evidence.read_bytes()).hexdigest()}}
                    self.assertIn(hpc.EXPORT_REVIEW, hpc.brief(question, setting))
                    report = hpc.review(packet, root)
                    self.assertEqual((report["question"], report["setting"]), (question, setting))
                    self.assertEqual((report["accounting"]["attempts"], report["accounting"]["worker_seconds"]), (1,600))
                    self.assertEqual(report["target"]["unknown"], 1)

    def test_each_record_says_where_its_core_and_gpu_time_come_from(self):
        said = {source: read(source, name)["record"]["resource_time"] for source, name in (
            ("slurm", "sacct.txt"), ("htcondor", "condor-history.json"), ("kubernetes", "pods.json"), ("aws", "batch-jobs.json"))}
        self.assertIn("allocated by the scheduler", said["slurm"])
        self.assertIn("requested by the pod", said["kubernetes"])
        self.assertIn("A limit without a request is not counted.", said["kubernetes"])
        self.assertNotIn("limit", said["slurm"])
        self.assertTrue(all("not a measure of use" in text for text in said.values()))

    def test_kubernetes_core_time_is_what_the_pod_requested_and_a_limit_is_never_counted_as_held(self):
        def pod(name, resources):
            return {"metadata": {"name": name, "labels": {"job-name": "A"}},
                    "spec": {"containers": [{"name": "work", "resources": resources}]},
                    "status": {"phase": "Succeeded", "startTime": "2030-01-05T10:00:00Z", "containerStatuses": [
                        {"state": {"terminated": {"exitCode": 0, "startedAt": "2030-01-05T10:00:00Z",
                                                  "finishedAt": "2030-01-05T10:01:40Z"}}}]}}
        pods = {"items": [pod("p1", {"requests": {"cpu": "250m"}, "limits": {"cpu": "4"}}),
                          pod("p2", {"limits": {"cpu": "4", "nvidia.com/gpu": "2"}}), pod("p3", {})]}
        rows = hpc_account.convert("kubernetes", json.dumps(pods))["record"]["attempts"]
        self.assertEqual([(row["worker_seconds"], row.get("core_seconds"), row.get("gpu_seconds")) for row in rows],
                         [(100, 25, None), (100, None, None), (100, None, None)])

    def test_the_citation_is_json_whatever_the_file_is_called_and_an_existing_file_is_never_replaced(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        record = root / 'the "first" run \\ copy.json'
        argv = ["hpc", "account", "--from", "slurm", str(GPU / "exports/sacct.txt"), "--out", str(record)]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(argv)
        cited = json.loads("{" + out.getvalue().strip().splitlines()[-1] + "}")["accounting"]
        self.assertEqual(cited, {"file": record.as_posix(), "sha256": hashlib.sha256(record.read_bytes()).hexdigest()})
        other = root / "taken.json"
        other.write_text("another writer's bytes", encoding="utf-8")
        real = Path.exists
        try:
            Path.exists = lambda self: False      # the other writer arrived after any check a reader could make
            with self.assertRaises(TaosError) as refused:
                hpc_account.command(hpc_account_args(GPU / "exports/sacct.txt", other), None)
        finally:
            Path.exists = real
        self.assertIn("already exists", str(refused.exception))
        self.assertEqual(other.read_text(encoding="utf-8"), "another writer's bytes")

    def test_many_repeats_of_one_job_are_read_in_time_proportional_to_the_export(self):
        row = "8|run-b|COMPLETED|6|24|cpu=4,gres/gpu=1\n"
        seen = []
        real = dict.get

        class Counted(dict):
            def get(self, key, default=None):
                seen.append(key)
                return real(self, key, default)

        rows = [Counted(id="8", name="run-b", state="finished", reported="COMPLETED", worker_seconds=6, core_seconds=24,
                        gpu_seconds=6) for _ in range(400)]
        original = hpc_account.READERS["slurm"]
        hpc_account.READERS["slurm"] = lambda text: (rows, {})
        try:
            result = hpc_account.convert("slurm", row * 400)
        finally:
            hpc_account.READERS["slurm"] = original
        self.assertEqual(len(result["record"]["attempts"]), 1)
        self.assertEqual(result["left_out"], {"identical repeat of a row already read": 399})
        self.assertLess(len(seen), 400 * 40)      # a few reads of each row; every row against every other is 1,920,000

    def test_the_command_writes_a_record_the_review_then_reads(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        shutil.copytree(GPU, root / "packet")
        packet, record = root / "packet/campaign.json", root / "packet/returns/from-export.json"
        argv = ["hpc", "account", "--from", "slurm", str(root / "packet/exports/sacct.txt"), "--packet", str(packet),
                "--out", str(record)]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(argv)
        digest = hashlib.sha256(record.read_bytes()).hexdigest()
        self.assertIn("Read 10 rows from the Slurm export. Kept 7 attempts for 6 outputs.\n"
                      "Left out: 2 job steps and 1 not an output in the packet.\n", out.getvalue())
        self.assertIn(f'"accounting": {{"file": "returns/from-export.json", "sha256": "{digest}"}}', out.getvalue())
        data = hpc.read_packet(packet)
        data["accounting"] = {"file": "returns/from-export.json", "sha256": digest}
        report = hpc.review(data, packet.parent)
        self.assertEqual([row["worker_seconds"] for row in report["accounting"]["bought"]], [1300, 1200, 600, 1050])
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            try:
                code = cli.main(argv)
            except SystemExit as stopped:
                code = stopped.code
        self.assertTrue(code)
        self.assertIn("already exists", err.getvalue())
        self.assertEqual(hashlib.sha256(record.read_bytes()).hexdigest(), digest, "an existing record is never overwritten")


if __name__ == "__main__":
    unittest.main()

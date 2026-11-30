# Decide what needs to run

Start with the researcher's question and the manifest of expected outputs. A completed job can return an empty file. An interrupted submission report can hide a running job. The next action depends on which happened.

Try the three-sample case in a fresh checkout with Python 3.9 or later.

```sh
./taos hpc review examples/hpc/campaign.json
```

A and B account for five readings. C returned zero of two. A transfer record identifies the incomplete input. Keep A and B and take a retry of C to the resource owner. Each row names its evidence. [Example packet](../examples/hpc/campaign.json)

## Decide before a rerun

Use this when a batch finished and you cannot tell whether a change took effect. A rerun returns the same answer for the same reason. A small test settles it only if it returns something different under each explanation.

```sh
./taos hpc pilot plan examples/hpc/pilot/range-change.json
./taos hpc pilot read examples/hpc/pilot/range-change.json --world stale
```

Write your own case with the same fields. [Example case](../examples/hpc/pilot/range-change.json)

1. List every explanation that fits what came back, each with the action that follows from it. Include the one where the change ran and the result is real.
2. List what you could run. A `control` is a quantity the change should leave alone, with its earlier value. A `witness` is an input independently known to contain what the change adds, with the record that says so. State what every explanation predicts for each one: `same`, `zero`, `positive` or `any`.
3. Give each available observation a whole-number `cost`. Set a `budget` in the same units and include any fixed `launch` cost. You can also list complete tests and their prices under `pilots`. Cases that supply only complete tests still work.
4. Record what the batch already returned under `observed`. For each earlier result, name the explanations under which it still holds.

`plan` compares the complete tests you supplied with every combination of up to 16 priced observations. A test must fit the budget, keep a control, cover each changed region with a cited witness, use the recipe and settings under review, and distinguish every pair of explanations still possible. It prints the least expensive qualifying test and the evidence for the price. If a cheaper combination exists among the observations you priced, the planner can propose it even if nobody named it. When the available evidence cannot settle the question within budget, the plan explains the gap.

In the six-job example, the unchanged control costs 4 worker-minutes and each of the two reference ranges costs 5. All three are needed, which puts the minimum at 14. The test can determine the next action even if every earlier result already has the same standing under either explanation. Measure the control and witnesses again when the test runs. Record the prediction seal printed by `plan` before the run and pass it to `read --seal`.

`read --observed FILE` takes the returned counts as a JSON object keyed by probe ID. It reports `decided`, `open` or `no call` and marks each earlier result `holds`, `stale` or `unknown`. Keep the control at 82 in the example. Two zeros in the reference file support the old-recipe explanation. Counts of 37 **and** 41 support the genuine-zero explanation for the six production files. One positive count and one zero produce `no call` and leave the discrepancy to investigate. Moving the control gives `no call`. Use `verify` to replay a saved receipt against the case.

If a test stops halfway, lacks a witness for a changed region or fails its admission rules, compatible readings alone cannot promote an earlier result. In the JSON receipt, `standing` lists the explanations compatible with the readings so far. `judged_over` lists those used to assess the earlier results. A moved control or a return that contradicts every explanation gives `no call`. To see what would reverse a finding, take the proposed changes together. The alternative has to fit the revised return and the evidence recorded before the run.

Run `./taos demo method` to follow the finding into a research task. A colleague supplies another explanation. The earlier acceptance goes stale, and the next agent sees which new test could settle the question.

The command reads saved files. A reading from a different recipe, settings or check stays in the record with the reason it was set aside. A witness can distinguish explanations only if it cites an independent source. A person reviews what that source establishes. A named follow-up test must fit the remaining budget and can be read against the same case. Numbers are whole and ids use letters, digits, `.`, `_` and `-`, so the command line and the HPC page write the same receipt bytes.

To replay a receipt saved on the v3 website, open the version that wrote it and use the case as it was then. The `verify` command checks the saved readings against that case. [Retained v3 source and example cases](https://whatstillholds.com/source/thesisanalysisos-ac336d41f7b7.zip)

### Check the decision rules

A seeded simulation gives each fictional case a hidden explanation before the planner sees it. It varies which regions changed, which references have independent evidence, which software produced the observations, and how much each proposed test costs. Replay the published run with `python3 evals/hpc_pilot_simulation.py --verify`. To examine one case and its hidden explanation, run `python3 evals/hpc_pilot_simulation.py --case 33`. The saved result lists the number of comparisons behind each count and the limits of the model. The costs are invented for the experiment. [Simulation](../evals/hpc_pilot_simulation.py) · [Recorded cases and outcomes](../evals/results/hpc_pilot_simulation.json)

## Inspect your campaign

1. List the expected output IDs from the project's input manifest. Record the input, recipe, settings, independent check and expected count for each ID. Use digests or immutable revisions.
2. Reconcile attempts against the execution record. Preserve existing attempt identities. Missing returns remain unknown. Include unexpected returns so the owner can reconcile them.
3. For each finished attempt, retain a small output or independent audit file with its original SHA-256. Record the observed count and the result of the project's own test. The reviewer compares the records and hashes the cited file. A saved audit receipt represents the output when the audit was performed.
4. For a terminal failure, cite its cause and the evidence for that diagnosis. Request a retry of the affected IDs after the owner reviews the scope. Preserve every passing result.
5. Before expanding, name the proposed IDs, a checked pilot of the same workload profile and the resource owner. Use measured upper bounds that cover the expensive inputs, with the site's margin. Include duration, memory, temporary and retained space, file counts and concurrency. Cloud proposals also need cost and budget in one currency.

Choose a pilot that can tell whether a change took effect, as in [Decide before a rerun](#decide-before-a-rerun). Record the worker revision that actually ran and what it returned for each input. A successful job with a nonempty file can still contain only the old range. If the added input is missing, mark the project's output check as failed and retain both observations for diagnosis.

Generate an inspection brief for HTCondor, Slurm, AWS Batch, a workstation or another environment.

```sh
./taos hpc brief --setting slurm --question "Which outputs need another run?"
./taos hpc review campaign.json --json
```

Save the JSON output and open it under **Review a finished batch** on the HPC page. The command also prints a human-readable summary when run without the JSON option. Both work locally. The report fingerprints the evidence packet and the reviewer and lists the input, recipe, settings and check for each output. Carry those identities across handoffs.

## Read the campaign record

The target of a campaign is every listed output holding. `review` gives each output one of four words. It `holds` when the basis, the count, the check and the file hash agree. It `fails` when the attempt or its check failed. It is `stale` when it was checked against an earlier input, recipe, settings or check. Everything else is `unknown`. That covers an output in flight, one never started and one that finished with no check. The last lines say how many hold, what reaches the target and what a proposed batch would use.

```sh
./taos hpc review examples/hpc/gpu/campaign.json
```

Six image stacks each ran on one GPU. Two hold. One ran out of memory. One input was revised after its run. One is still running. One finished with no check. Of 4,150 recorded GPU-seconds, 1,300 stand behind outputs that hold. [Example packet](../examples/hpc/gpu/campaign.json)

The time of each attempt is placed once. An attempt that timed out, ran out of memory, was preempted, was cancelled or failed ended without a usable output. An attempt still running, queued or held is not yet known. Of the attempts that finished, one stands behind the result a return describes, and it takes that output's word. Name it in the return's `attempt` when an output has more than one. The other finished attempts made results that were since replaced. With several candidates and no name the time stays unknown, and the review names the return to complete. A time that was not recorded is reported as not recorded. It is never added as zero.

### From a saved scheduler export

To try it from the repository root, read the saved seven-attempt Slurm export. The first command
compares the converted record with the one cited by the six-stack example. If they match, the
second command shows which outputs a researcher can reuse and how the recorded time was spent.

```sh
./taos hpc account --from slurm examples/hpc/gpu/exports/sacct.txt --packet examples/hpc/gpu/campaign.json | diff - examples/hpc/gpu/returns/accounting.json
./taos hpc review examples/hpc/gpu/campaign.json
```

For your own campaign, run this command from the top level of your TAOS copy.
Supply paths to the saved export, the campaign packet and a new file in the packet folder.

```sh
./taos hpc account --from slurm path/to/sacct.txt --packet path/to/campaign.json --out path/to/imported-accounting.json
```

Paste the printed `accounting` entry into your packet. Give the packet the same `setting` as the export option (`slurm`, `htcondor`, `kubernetes` or `aws`). Run `./taos hpc review path/to/campaign.json --json > review.json` to check the cited files and compare the attempts with the expected outputs. Open the resulting `review.json` in the [HPC batch reader](https://whatstillholds.com/hpc/#campaign-review).

| Scheduler | Save this | One attempt is |
|---|---|---|
| Slurm | `sacct -X --parsable2 --format=JobID,JobName,State,ElapsedRaw,CPUTimeRAW,AllocTRES` | a job |
| HTCondor | `condor_history -json` | a job |
| Kubernetes | `kubectl get pods -o json` | a pod |
| AWS Batch | `aws batch describe-jobs` | one try of a job |

The command reads the file you saved and contacts nothing. It takes the job name as the output ID. In HTCondor that is the batch name. In Kubernetes it is the Job a pod belongs to. Give `--names FILE`, a JSON object from job ID or job name to output ID, when they differ. It prints how many rows it read, how many it kept and why it left the others out, then the line that cites the record in the packet.

Each scheduler keeps its own meaning. HTCondor can hold a job that exceeds its memory and release it later. Slurm ends the job. An active Kubernetes or AWS Batch row without an end time stays out of the account. `reported` preserves the scheduler’s own word. An identical job row saved twice counts once. Conflicting rows for the same job ID are set aside together, and the converter lists the disagreement.

Read the `resource_time` line beside the totals. Slurm reports allocated CPU and GPU time. HTCondor reports provisioned resources or, when those are missing, the request. Kubernetes and AWS Batch report the request. Kubernetes uses the request written in the saved pod, including one defaulted by the cluster. A limit by itself gives only a cap. Each total multiplies the recorded resource count by elapsed seconds. Measuring device utilization requires separate telemetry. A missing quantity stays unrecorded. [Saved exports for the example](../examples/hpc/gpu/exports)

## Connect compute to a research task

Run `./taos usage progress --packet campaign.json` to see recorded worker time and how many listed outputs were reusable when checked. Accounting is optional. Cite a saved JSON file and its original SHA-256 in `accounting`. Each attempt in the file names a unique ID, its output and whole elapsed worker-seconds. It can add its `state` (`finished`, `failed`, `timed_out`, `out_of_memory`, `preempted`, `cancelled`, `running`, `queued` or `held`), `core_seconds` and `gpu_seconds`. Durations from parallel workers add. Coverage counts only the outputs represented in the record. Missing or unreadable accounting leaves time unknown. Batch forecasts and possible savings are separate from observed usage. [Fictional accounting record](../examples/hpc/returns/worker-accounting.json)

To keep the review with a project, replace `TASK-ID` below with the ID from `./taos task list`. Use a stable campaign name for each independent set of outputs.

```sh
./taos hpc review campaign.json --task TASK-ID --campaign sensor-study
./taos usage progress --task TASK-ID
```

The task capsule carries the latest review of each campaign into the next session. Each review records when it was filed, its actor label, counts and fingerprints. Filter checks and latest reviews by filing actor with `./taos usage progress --actor NAME`. Worker time belongs to the attempts in the receipt. The project principal is the person named at setup. A task approval covers the workspace and instructions accepted by that person. Recheck a campaign packet when its files change.

## Evidence format

The `manifest` names the original source and its independently recorded `total` number of outputs. Each entry in `expected` has a distinct `id`, workload `profile`, expected `count` and a `basis` with `input`, `recipe`, `settings` and `check`. Each entry in `returns` names an ID, a `source` for its execution state and one of `unstarted`, `queued`, `running`, `finished`, `failed` or `unknown`. A return can name the `attempt` that produced it, by its ID in the accounting record. A finished receipt contains its original basis, observed count, boolean `passed`, and a local `file` and `sha256`. File paths are relative to the packet directory. Use small audit receipts for large datasets. A diagnosed failure cites its `cause`, the local `reference` behind it and that file's recorded `sha256`.

The optional `batch` section in the example scopes a proposal to exact IDs. Retained output accumulates across the batch. Temporary use is charged for concurrent workers. Supply the capacity still available after other reservations. The estimate assumes independent, comparable jobs and one storage pool. Check each pool if data and scratch use separate volumes. Elapsed time excludes queue waits. Use whole seconds, MiB, file slots and minor currency units. Round measured usage up. A batch on an allocation can state `measured.core_seconds` and `measured.gpu_seconds` for one job and what is still available in `limits.worker_seconds`, `limits.core_seconds` and `limits.gpu_seconds`. Workstations also need the memory available to all workers in `limits.shared_memory_mib`. An estimate that exactly consumes a limit calls out the missing headroom. A proposal that fits still goes to its named resource owner.

## Improve a rule after an incident

Keep the failure and an ordinary successful case. Identify the first observation that distinguishes them. Add the smallest check that captures the difference and replay it against both examples and representative history. Count the failures it would catch and the ordinary work it would hold. Keep site-specific thresholds in the site's limits. Add a regression case and carry the result into the downloadable evidence and the page through the same reviewer. [Testing proposed changes](SCIENCE.md)

# A compute campaign

Four questions a researcher asks about cluster work, each with saved files to
read. Every case is fictional. The commands run offline from the repository
root with Python 3.9 or later.

| Your question | Go to |
| --- | --- |
| The batch finished. Would a rerun tell me anything, or is there a cheaper test? | [Before a rerun](#before-a-rerun) |
| The jobs came back. What can I keep, and what needs another run? | [After the batch](#after-the-batch) |
| Where did the GPU time go? | [GPU time](#gpu-time) |
| Can I start from what my scheduler already saved? | [Four saved export formats](#four-saved-export-formats) |
| What evidence did the four-job pilot preserve? | [Inspect the reviewed AWS Batch pilot](aws_array/reviewed_pilot.json) |

## Before a rerun

Each file in [`pilot/`](pilot/) is one case: a batch that finished, a change
that may not have taken effect, the explanations still standing and what each
small test would cost.

```sh
./taos hpc pilot plan examples/hpc/pilot/range-change.json
./taos hpc pilot read examples/hpc/pilot/range-change.json --world stale
```

- [`range-change.json`](pilot/range-change.json) is six jobs after an accepted
  range was widened. A test of 14 worker-minutes can settle what the rerun of
  180 cannot.
- [`station-frost.json`](pilot/station-frost.json) is four weather stations
  after a calibration was extended. One station and one reference settle it
  in 6 processing minutes.
- [`dim-cells.json`](pilot/dim-cells.json) is eight microscopy fields after a
  threshold was lowered. The only test that can settle it costs 90 analysis
  minutes against a budget of 30, so the question stays open.

[`batch/`](batch/README.md) holds the six-job dataset behind the first case
and the check that passed on it.

## After the batch

[`campaign.json`](campaign.json) lists three expected outputs and cites what
came back in [`returns/`](returns/).

```sh
./taos hpc review examples/hpc/campaign.json
./taos usage progress --packet examples/hpc/campaign.json
```

The review keeps A and B. C returned none of its two records, and
[`C-transfer.txt`](returns/C-transfer.txt) records why. The 220 recorded
worker-seconds come from
[`worker-accounting.json`](returns/worker-accounting.json).

## GPU time

[`gpu/campaign.json`](gpu/campaign.json) is six image stacks, each on one GPU,
with their returns in [`gpu/returns/`](gpu/returns/).

```sh
./taos hpc review examples/hpc/gpu/campaign.json
```

Two outputs hold. One ran out of memory, one input was revised after its run,
one is still running and one finished with no check. Of 4,150 recorded
GPU-seconds, 1,300 stand behind outputs that hold.

## Four saved export formats

[`gpu/exports/`](gpu/exports/) holds that campaign as four schedulers would
have saved it. The converter reads the file you name and contacts nothing.

```sh
./taos hpc account --from slurm examples/hpc/gpu/exports/sacct.txt --packet examples/hpc/gpu/campaign.json
```

| Scheduler | Saved file | `--from` |
| --- | --- | --- |
| Slurm | [`sacct.txt`](gpu/exports/sacct.txt) | `slurm` |
| HTCondor | [`condor-history.json`](gpu/exports/condor-history.json) | `htcondor` |
| Kubernetes | [`pods.json`](gpu/exports/pods.json) | `kubernetes` |
| AWS Batch | [`batch-jobs.json`](gpu/exports/batch-jobs.json) | `aws` |

The Slurm and HTCondor files give seven attempts. The Kubernetes and AWS Batch
files give six: one row has no elapsed time in the export and is left out.
The converted Slurm record is the one the GPU example cites, in
[`accounting.json`](gpu/returns/accounting.json).

[Decide what needs to run](../../policies/HPC.md) is the full guide. It says
how to write a case and a packet for your own campaign.

<!-- trail: written by docs/trail.py from docs/trail.json. Change the order there, not these lines. -->

---

**Next** · [A batch that finished cleanly](batch/README.md)

<sub>Page 2 of 7 in [Start](../../docs/README.md#start) · [Documentation map](../../docs/README.md) · [Front page](../../README.md)</sub>
<!-- /trail -->

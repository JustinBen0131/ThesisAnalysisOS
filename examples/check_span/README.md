# Can these measurements determine the signal?

Two instruments both read 1. Each measures the signal plus the same unknown offset. A signal of 1 and an offset of 0 fit both readings. So do a signal of 0 and an offset of 1. An independent offset measurement can distinguish them.

From the repository root, replay the intervention with Python 3.9 or later.

```sh
python3 -B examples/check_span/demonstrate.py
```

The two channels leave the signal unresolved. Measuring the offset as zero determines a signal of 1. When the reference is changed to measure the same combination as the other channels, its earlier observation expires. Even a fresh reading from the changed reference leaves the signal unresolved. Add `--json` to inspect each reading, its use in the proof, two compatible worlds when ambiguous, and the next acquisition if one exists. The demonstration writes to a temporary directory.

## Using a different measurement model

In `model.json`, declare the ordered parameters with units, the named question, its linear contrast, and one coefficient row per allowed check. Each acquisition has a positive additive cost in a common unit. Specify the common data and model basis and each check's calibration or method files. File names are relative to the model. The included text files describe the synthetic instrument. For real use, identify and validate a scientific basis for every response. Include calibration interpretation, units, population and observation epoch wherever relevant.

From this directory, file one observation against the basis present when it was made.

```sh
python3 -B check_span.py bind model.json offset_reference 0
```

For a negative fraction, separate the reading from command options. For example, `python3 -B check_span.py bind model.json offset_reference -- -7/2` records the exact value −7/2.

Collect such records into a JSON array. Assess the contrast or re-evaluate a previously saved result.

```sh
python3 -B check_span.py assess model.json channels.json
python3 -B check_span.py assess model.json with_reference.json > point.json
python3 -B check_span.py assess model.json with_reference.json --prior point.json
```

An identified contrast comes with weights on the readings that establish the reported value. An underdetermined contrast comes with two compatible worlds and their different target values. A contradiction comes with coefficients combining the observations into an impossible equation. Resolve that contradiction before requesting a point value or planning the next measurement. The expired list names checks whose saved readings no longer match the current basis. The prior-witness field refers to the specific saved proof. Other surviving readings can still establish the same answer when that proof expires.

For a configured TAOS task, the assessment can run as a gate. In a project root containing this example, the gate and the files its result is filed under are

```json
"gates": [{"name": "signal identified",
           "command": "python3 -B examples/check_span/taos_gate.py examples/check_span/model.json examples/check_span/with_reference.json",
           "depends_on": ["span"], "isolated": true}],
"basis": {"domains": {"span": ["examples/check_span/taos_gate.py", "examples/check_span/check_span.py",
                               "examples/check_span/model.json", "examples/check_span/with_reference.json",
                               "examples/check_span/calibration.txt", "examples/check_span/reference.txt"]}}
```

The gate passes only in an isolated run, where it can read nothing but the files its result is filed under. A pass is reused for as long as those files are unchanged, so it must not rest on a file the project does not watch. A basis file listed under `ignore`, ignored by git and named by no domain, or filed under a domain the gate does not depend on is not there to be read, and the gate cannot pass until the file is under the gate's domain. A basis file in no domain at all is read, and a later change to it reads `unknown`. Outside an isolated run the gate refuses.

Exit 0 identifies the contrast under the model. Exit 1 means the observations are inconsistent or insufficient, and the last line printed says which and what to acquire. Exit 2 reports invalid input, including a file that is not there. Exit 3 refuses a run that was not isolated. Use the JSON to distinguish the scientific reasons. The release's ordinary gate standing also compares the recorded run to the current project. `check_span.py assess --require-identified` gives a script the same exit status, and refuses outside an isolated run in the same way.

## Scope and cost

The checker assumes exact readings from one fixed state and a correctly specified linear model with unrestricted rational parameters. Use integers or quoted fractions. Changing a named basis file, the response row, check identity or parameter order expires affected observations. Changing the contrast or its question requires a new assessment and can reuse current readings. File identity is by content. Exposure history, calibration outside the declared basis, measurement authenticity, noise and scientific review require additional evidence. An undisclosed shared bias can yield a precise wrong answer. Supply a stable snapshot during each read.

The follow-up is a fixed batch guaranteed to identify the target if its future readings obey the model. Up to twelve parameters and twelve check identities are supported. The planner enumerates subsets of unmeasured checks, minimizes total declared acquisition cost, then breaks ties by number of checks and sorted IDs. These costs describe the fixture. Exhaustive search and basis-file reads also take computational work. No population or speed advantage is implied.

The assessment prints the proposed measurements and their cost. To verify that no lower-cost batch works, replay the independent enumeration below. Measuring how many current readings can expire before the signal becomes ambiguous also requires a separate calculation.

## Reproduce the experiments

From the repository root run

```sh
python3 -B examples/check_span/study/reproduce.py
```

This runs every case, checks the three frozen protocols by digest, and compares every regenerated record with the included JSON. All 64 synthetic histories began with current, mutually consistent readings. Five already lacked enough information. After one or more calibration epochs changed, 40 still determined the target, 19 required additional readings and five exceeded the entire permitted menu. In 21 of the 40 surviving cases, the old linear combination expired and other existing observations sufficed. An independent conventional solver with the same information agreed on all 128 states and the lowest acquisition cost. Across the 59 achievable histories, rerunning every stale check proposed 404 declared cost units. Both fully informed methods proposed 42.

Including the five histories where no allowed measurement could settle the question, repeating every stale measurement proposed 163 measurements at a cost of 430 units. Selecting measurements for the target proposed 22 at a cost of 42. Both policies could identify the same 59 targets. These costs are declared simulation units.

The [paired protocol](study/PREDICTIONS_HISTORIES.md) names the predictions. The [history records](study/histories.json) contain every measurement, hidden scoring state, action and outcome. Each seed contributes one paired history. The [other study records](study/observed.json) contain 48 other designs, four calibration chains, the central calibration intervention and negative controls. A hidden physical effect outside the model can still produce a wrong answer.

Run either underlying experiment directly for a fresh machine-readable record.

```sh
python3 -B examples/check_span/study/history_span.py examples/check_span
python3 -B examples/check_span/study/challenge_span.py examples/check_span
```

The two optional plot generators read those retained machine-readable observations. Matplotlib and NumPy are required only for drawing. Each command takes an input and an output basename and writes a vector PDF and a PNG.

```sh
python3 examples/check_span/study/span_figure.py examples/check_span/study/observed.json shared_offset
python3 examples/check_span/study/history_figure.py examples/check_span/study/histories.json history_outcomes
```

<!-- trail: written by docs/trail.py from docs/trail.json. Change the order there, not these lines. -->

---

**Next** · [A small measurement](../measurement/README.md)

<sub>Page 4 of 7 in [Start](../../docs/README.md#start) · [Documentation map](../../docs/README.md) · [Front page](../../README.md)</sub>
<!-- /trail -->

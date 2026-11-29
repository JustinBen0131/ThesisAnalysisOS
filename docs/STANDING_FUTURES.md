# Standing over simulated futures

This page describes a test bench, the three laws it tests, what it found in the published kernel, and what was
changed. Everything here is a model. No real project ran, and nothing on this page is evidence of use by anyone
or of behaviour at the size of a real collaboration.

## The question

`taos why` reads a task's records back against the present and says holds, unknown, stale or fails. The
question is whether it can say holds for something that could not be reproduced, and how often it says
something worse than holds when nothing it stood on has changed.

## How it is asked

`evals/standing_futures.py` builds a small project from a seed: source files, derived files made from them by
recipes (some from other derived files, so a conclusion sits several steps from a source), checks that really
read particular files, and tasks. It then plays a few hundred steps of ordinary and awkward events: sources
edited, derived files rebuilt and recorded, a derived file edited by hand, records doubted, checks run, tasks
closed, reopened and accepted, checks weakened, replaced, added and removed, files regrouped.

Each step is applied twice. Once to the real tool, through the functions a person or an agent calls, with real
files and real commands on a simulated clock. Once to `evals/standing_reference.py`, which imports nothing from
the tool. After every step each part of each task is read three ways:

| Reading | What it is |
|---|---|
| tool | what `taos why` says |
| reference | the best reading from what was declared and recorded, worked out from the definitions alone |
| truth | what rebuilding every derived file from the present sources and rerunning every check shows |

Only a simulation can know the third. A history that produces a disagreement is cut down to the shortest
history that still produces it and stored with its seed.

Both regimes use the same generator and number of histories. In **careful**, every recipe and check declares everything it reads, the project names its sources and a build record follows an actual rebuild. The experiment records 80% of rebuilds on average. In **loose**, some recipes and checks omit inputs, the project omits its list of sources, the recording rate is 70%, and an agent can record a build it never performed. These conditions vary together. The comparison measures their combined effect.

## The laws

| Law | Statement | It needs |
|---|---|---|
| L1 Reproducible | A derived file whose record reads holds is what a rebuild from the present sources gives | every file a recipe reads was declared; the record was true when made; every input is a source or a recorded derived file |
| L2 Criteria-bound | A closed task that reads holds would still be closed by the checks it was closed under | L1's conditions; every check reads only what it declared |
| L3 Stable | A change to nothing a record was filed under, and to no check it names, leaves its reading as it was | nothing |

The third condition of L1 cannot be seen in the files. Two histories can leave identical records and differ only
in whether an unrecorded input was itself built. `basis.sources` in the config is how a project says which
files nobody builds; with it, an input that is neither a source nor a recorded derived file reads unknown.

## What was found and changed

Same seeds, same lab, 24 histories of 160 steps per regime. Counts are task-steps: one task reading one part
wrongly at one step.

| | Published kernel `ac336d4` | This branch |
|---|---|---|
| L1, careful regime | 2,153 (began 137 times, in 22 of 24 histories) | 0 |
| L2, careful regime | 423 | 0 |
| L3, careful regime | 2,926 | 0 |
| Crash, missing part or false failure | 0 | 0 |
| Loose regime, false readings the rules caused | 2,476 | 0 |
| Loose regime, false readings no rule could avoid | 632 | 853 |

The shortest failing histories for the published kernel are 5 to 12 steps long. They are stored in
[the retained v3 record](../evals/results/standing_futures_ac336d4.json) and replayed by `tests/test_standing_futures.py`. The [current record](../evals/results/standing_futures.json) includes the seeds, counts and source fingerprints.

The changes, each with a test in `tests/test_standing_laws.py` that the published kernel fails:

1. **A record of a work product keeps the product's own fingerprint.** That is enough to recover the whole
   derivation from the records by content, across tasks, with no new declaration. A product stands only while
   it is the file that was recorded, its inputs are the same bytes, and every input that is itself a recorded
   product is vouched for by a standing record of those very bytes. Before, a product built on a stale product
   read holds, and so did a product edited by hand.
2. **Support has to end at a source.** Records that only vouch for each other vouch for nothing. What holds is
   exactly what has a finite derivation; the test checks all 256 sets of records for two files against a least
   fixed point.
3. **A closure keeps the checks it was closed under.** A check removed or weakened since covers the closure
   only while the files it passed on are the same files. Before, weakening a check and rerunning it made a
   closed task read holds again.
4. **A check is what it runs and what it says it reads.** Giving files that a domain already claims a second
   name no longer makes every check stale, and a person's acceptance is of one set of files however grouped.

## What this does not show

- The loose regime's last row is not zero and cannot be. When a recipe or a check reads a file it never
  declared, no reading of the declared information can notice that the file changed. The count on this branch
  is higher than before because the published kernel reported some of those cases stale for an unrelated
  reason; that explanation is an inference and was not separately measured.
- A tool on the path or a setting in the environment can change what a check would return. Nothing here
  records the environment, so that change is not seen. Isolated checks narrow it; they do not remove it.
- Records made before these changes carry no product fingerprint and no list of checks. They are read as
  before, so the old failures remain possible for old records.
- The reference and the tool were written by the same author. The cycle rule in change 2 was wrong in both and
  was caught by a separate exhaustive check. Agreement between the two is weaker evidence than it looks; the
  truth column, the stored shortest histories and the fault table in `evals/mutations.py` are the stronger parts.
- The generator produces the events listed above and no others. Zero means zero for those.

## Running it

```
python3 evals/standing_futures.py              # about six minutes; prints the counts and the shortest histories
python3 evals/standing_futures.py --verify     # recompute and require the stored result
python3 evals/standing_futures.py --write      # store the result; needed after any change to taos_core
python3 evals/standing_futures.py --case 3     # print one history, rebuilt from its seed
python3 evals/mutations.py                     # take each protection out in turn; a test must notice
```

`tests/test_standing_futures.py` fails when `taos_core` has changed since the stored result was written.

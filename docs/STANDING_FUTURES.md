# Standing over simulated futures

This page describes a test bench, the laws it tests, what it found in the published kernel, and what was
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

All three conditions use the same number of histories. In **careful**, every recipe and check declares everything it reads, the project names its sources, and a build record follows an actual rebuild. The experiment records 80% of rebuilds on average. In **loose**, some recipes and checks omit inputs, the project omits its list of sources, the recording rate is 70%, and an agent can record a build it never performed. These conditions vary together. The comparison measures their combined effect.

In **returning**, all inputs are declared as in careful. Periodically the project restores every file to an earlier version and retains its later records. This tests whether the surviving evidence supports the restored files.

## The laws

| Law | Statement | It needs |
|---|---|---|
| L1 Reproducible | A derived file whose record reads holds is what a rebuild from the present sources gives | every file a recipe reads was declared; the record was true when made; every input is a source or a recorded derived file |
| L2 Criteria-bound | A closed task that reads holds would still be closed by the checks it was closed under | L1's conditions; every check reads only what it declared |
| L3 Stable | A change to nothing a record was filed under, and to no check it names, leaves its reading as it was | nothing |
| L4 Returning | When every file is again what it was at an earlier step, and nothing was doubted in between, every derived file that read holds then reads holds now | nothing |
| L5 Doubt binds | After a version of a file is doubted, nothing reads holds on a record of that version made before the doubt, until it is recorded again | nothing |

The third condition of L1 cannot be seen in the files. Two histories can leave identical records and differ only
in whether an unrecorded input was itself built. `basis.sources` in the config is how a project says which
files nobody builds; with it, an input that is neither a source nor a recorded derived file reads unknown.

## Every short history

The reference and the tool were written by the same author, and three times they shared a wrong rule. So
`evals/standing_exhaustive.py` asks neither of them what a record means. It keeps its own plain account of what
happened (which bytes were where, who recorded what, what was doubted and when) and checks L1, L4 and L5 as
they are stated above, at every step of every history of a very small project: one source file with three
versions, a file built from it, a file built from that, and three tasks. It also checks that a file reads
holds exactly when the records give a finite derivation of the bytes now there from the source now there.

Both the reference and the tool's own reading code are read this way. With records made only of files really
built, every history of up to 6 steps from three starting points is 541,238 histories; with records of any
file that is there, up to 5 steps is 120,050. That is 3,967,728 readings, and no law is broken by either.
Each rule the tool once had is then put back in turn, and the laws report every one of them, in the tool and
in the reference.

## What was found and changed

Both versions use the same seeds. For each of 24 histories per condition, the generator makes 160 draws.
A draw can produce several workflow operations. The comparison counts each discrepancy for a named task
and part after an operation, including a separate entry when the standing of the whole task differs.

| | Published kernel `ac336d4` | This branch |
|---|---|---|
| L1, careful regime | 2,153 (began 137 times, in 22 of 24 histories) | 0 |
| L2, careful regime | 423 | 0 |
| L3, careful regime | 2,926 | 0 |
| Crash, missing part or false failure | 0 | 0 |
| Loose regime, false readings the rules caused | 2,476 | 0 |
| Loose regime, false readings attributed to incomplete declarations | 632 | 853 |

The shortest failing histories for the published kernel are 5 to 12 steps long. They are stored in
[the retained v3 record](../evals/results/standing_futures_ac336d4.json) and replayed by `tests/test_standing_futures.py`. The [current record](../evals/results/standing_futures.json) includes the seeds, counts and source fingerprints.

The returning regime was added after the first three laws read zero. On this branch as it stood then (commit
`f36fea8`), the tool read stale 173 task-steps where a record of exactly the present files existed: it began 31
times, in 12 of 24 histories. With changes 5 to 7 below the lab reads 0 there. That run is stored in
`evals/results/standing_futures_before_returning.json`. The lab cannot see L5 by itself, because a doubt has no
counterpart in the truth; it counts every place where the tool reads holds and the reference does not, which
is 0, and the reference is held to L5 by the exhaustive check.

The changes, each with a test in `tests/test_standing_laws.py` that fails without it:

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
5. **A task is read by its records of the version the file is now.** Before, only the task's latest record
   spoke. So after a file was rebuilt, recorded again and then put back, it read stale, and the reason said it
   had changed since it was recorded, when an earlier record was of exactly those bytes.
6. **Every record a task made of the same bytes from the same list of inputs is a witness.** Before, a later
   record of the same bytes silenced the earlier one. So a source edited with no effect on the product,
   recorded, and edited back read stale. The latest record still fixes the list: recording the same bytes with
   another list of inputs corrects the list.
7. **A doubt is about a version of a file.** It lands on the task's record of the version the file is now, and
   it reaches every record of that version made no later, whichever task made it. Before, a doubt raised
   through one task's record stopped everything built on those bytes and left another task's record of the
   same bytes reading holds. A record made later in the doubted task's own list answers the doubt whatever the
   clock says; before, one made in the same second did not.

Change 5 as first written put a doubt raised after the files went back on the record of another version, so the
file kept reading holds. That was found by reading the change before it was committed, and it is why changes 6
and 7 and the exhaustive check exist.

## What this does not show

- When a check reads an undeclared file, its declared inputs can stay identical even when its true answer
  changes. A method restricted to those inputs can abstain. In the condition with incomplete records,
  both versions saw 5,011 workflow operations. The earlier count of 632 combines 619 product readings and
  13 whole-task readings. The later count of 853 combines 836 product readings and 17 whole-task readings.
  One edit can affect several readings over subsequent operations. These totals alone cannot establish why
  the difference arose. That comparison requires matching what both versions could assess for the same
  task, part and operation.
- A tool on the path or a setting in the environment can change what a check would return. Nothing here
  records the environment, so that change is not seen. Isolated checks narrow it; they do not remove it.
- Records made before these changes carry no product fingerprint and no list of checks. They are read as
  before, so the old failures remain possible for old records.
- The reference and the tool were written by the same author, and three times they shared a wrong rule: the
  cycle rule in change 2, the rule that change 5 replaces, and where a doubt lands. None was found by comparing
  the two. Agreement between them is weaker evidence than it looks; the truth column, the exhaustive check, the
  stored shortest histories and the fault table in `evals/mutations.py` are the stronger parts.
- The exhaustive check is exhaustive only for its own very small project and only up to the length given. It
  covers work products; checks, closures and acceptance are not in it. It drives the tool's reading code in
  memory, so the store and the disk are exercised by the lab and by `tests/test_standing_laws.py`, not there.
- The returning regime was shaped until it reached a failure already known from a hand-written case: each
  derived file has one task that records its rebuilds, and the files go back up to 60 steps. Its count says
  nothing about how often real work goes back.
- How often real work goes back was counted with `evals/history_returns.py` in the two repositories at hand.
  Along the main line of this one at `ac336d4`, 0 of 659 file changes restore an earlier content of the same
  path; in a larger private one, 26 of 20,224 (0.13 percent), and no commit's whole tree equals an earlier
  one. In the logs of where HEAD has pointed, none of 580 moves across 100 checkouts went to a tree seen
  before. So changes 5 to 7 correct readings that this way of working would rarely have produced. Edits undone
  before a commit are in neither count, and nobody else's repository was read.
- The generator produces the events listed above and no others. Zero means zero for those.

## Running it

```sh
python3 evals/standing_futures.py              # about six minutes; prints the counts and the shortest histories
python3 evals/standing_futures.py --verify     # recompute and require the stored result
python3 evals/standing_futures.py --write      # store the result; needed after any change to taos_core
python3 evals/standing_futures.py --case 3     # print one history, rebuilt from its seed
python3 evals/mutations.py                     # take each protection out in turn; a test must notice
python3 evals/standing_exhaustive.py           # every short history of a very small project, against the laws
python3 evals/history_returns.py <repository>  # how often a real repository goes back; reads only
```

`tests/test_standing_futures.py` fails when `taos_core` has changed since the stored result was written.

<!-- trail: written by docs/trail.py from docs/trail.json. Change the order there, not these lines. -->

---

**Next** · [What happens when assistants pass results to each other?](EXCHANGE_SIMULATION.md)

<sub>Page 6 of 11 in [Check the evidence](README.md#check-the-evidence) · [Documentation map](README.md) · [Front page](../README.md)</sub>
<!-- /trail -->

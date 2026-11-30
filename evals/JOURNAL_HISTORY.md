# Can a fresh reader recover a scientific record?

From a checkout with Python 3 and a local POSIX filesystem, run the following commands. The experiment and tests use temporary directories.

```sh
python3 evals/journal_history.py --repo . --seed 746 --rows 256 4096 65552
python3 -m unittest discover -s tests -p test_journal_history.py
python3 -I tests/score_recovery_probe.py .
python3 evals/mutations.py 'journal:' 'measurement:'
```

To compare revisions, point the first command's `--repo` at a clean checkout of each revision using the same copy of the experiment. JSON output identifies the implementation revision, source hashes, experiment hash, seed, interpreter, expected and observed results. Exit 1 means an observed difference. The elapsed times are machine-specific.

## What the journal promises

The writer emits one UTF-8 JSON object per LF-delimited record. Pasted text may contain Unicode paragraph separators. A previous complete object missing its final LF remains recoverable. A subsequent append restores the delimiter while holding the journal lock. Every cooperating writer inspects the same tail under this lock.

After a process stops during an append, the ordinary event reader can still read the complete prefix. A measurement that depends on the complete sample uses strict reading and reports uncertainty if a fragment remains. An append to a damaged tail refuses before changing any bytes. Preserve the file for investigation and restore a verified copy before resuming. A malformed LF-terminated row is an error. A reader cannot infer whether missing bytes were damaged after acknowledgement or belonged to a writer that stopped early. These guarantees assume local advisory-lock and filesystem semantics. A crash after persistence and before the caller receives the reply can leave a record whose acknowledgement is unknown. Retrying that logical operation can produce a duplicate.

The seeded fixture interleaves corrections, missing-input declarations, methodological changes and handoffs among eight contributors at three institutions over thirty logical years. Each record references up to sixteen earlier records. A second encoding uses ASCII escapes for the same text. An oracle hashes the generated records in order before the implementation reads the file. It also checks the last matching handoff through the normal event query. Timing the bulk fixture measures replay; one real probe append per fixture measures the writer. Parallel-process and crash-cut tests exercise the real writer separately.

Tail inspection costs O(last record bytes + trailing whitespace), with one fixed-size backward read for a short tail. A bounded event query checks every physical record to detect earlier damage. It uses O(history bytes) time and O(requested results + largest record) live data. An authenticated index would be required to skip history and retain that check.

## Verify a journal after a handoff

Once you have reviewed a journal, create a checkpoint in an existing local directory you trust. Keep the receipt where a later writer of the journal cannot replace it. For the event log in a TAOS home:

```sh
./taos journal checkpoint .taos/events.jsonl ../witnesses/run-42.json
./taos journal verify .taos/events.jsonl ../witnesses/run-42.json
./taos events --checkpoint ../witnesses/run-42.json --limit 5 --json
```

The receipt contains a schema version, an exact byte count and the SHA-256 of those bytes. Creation checks every record, fails on a damaged journal, and refuses to overwrite an existing receipt. The ordinary JSONL format and existing journals are supported. You can verify an exact copy under a different name.

Verification returns the number of witnessed bytes (`verified_bytes`) and the number of later bytes (`appended_bytes`). It also checks that the current stream contains complete JSON objects. A rewrite or removal inside the witnessed prefix, a receipt ending inside a record, an unreadable receipt or a malformed later record returns a nonzero exit. The optional checkpoint on `taos events` hashes the same bytes it decodes and checks every row, including rows omitted by display filters. It releases the selected output after the digest matches. A later edit to the live file cannot change the rows already read. Verification scans once and keeps at most one physical record plus the requested output in memory.

Bytes appended after the checkpoint have only been checked for framing. An older witness cannot distinguish a repeated final observation from an intentional new one, or tell whether an unwitnessed suffix once existed. Review new records and issue a new receipt to cover them. The checkpoint attests to the bytes you witnessed at issuance. The caller supplies the trusted receipt for the intended journal.

## What a change score promises

A grader may name an external measurement, or use the single receipt recorded for that change. For the direct route the program reads the value from that receipt and checks it against the grader's supplied value. Multiple receipts require the grader to name the measurement and its reduction. TAOS records this as an attestation. The control reading remains grader-supplied for both routes.

The direct score binds the full receipt fingerprint and the sealed prediction to the recorded score. A new receipt for that change makes the original single-sample verdict stale. Removal of the receipt or an unreadable journal makes its current basis unknown. Current totals omit stale and unknown scores. Historical verdicts stay visible. Older scores that claimed a value was counted without binding their receipts have unknown standing. Named measurements have attested standing. A fingerprint detects ordinary drift under a trusted store; a writer capable of replacing every record and digest can manufacture a different history.

The small-state experiment varies the supplied measurement, receipt values and multiplicity, the control, external attribution, and a late receipt independently. This establishes storage fidelity and source attribution. Whether an upstream dataset or scientific model remains adequate requires its own dependency evidence.

Scoring saves the frozen grade as a pending intent under the workspace lock. It then appends the audit event and counts the verdict only after both writes succeed. If the process stops, retry the same change, grader, values, source and note. Recovery recognizes the grade fingerprint in the audit and completes it once. A different grade cannot replace an outstanding intent. A receipt arriving before recovery can make the original grade stale. The generic journal append has no logical operation ID. These retry guarantees apply to change scores on a cooperating local filesystem.

<!-- trail: written by docs/trail.py from docs/trail.json. Change the order there, not these lines. -->

---

**Next** · [Continuing a morning service report](../docs/TRANSIT_WORKFLOW.md)

<sub>Page 8 of 11 in [Check the evidence](../docs/README.md#check-the-evidence) · [Documentation map](../docs/README.md) · [Front page](../README.md)</sub>
<!-- /trail -->

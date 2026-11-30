# The self-test suite

The behaviours the system promises, written as tests. Run them all from the
repository root:

```bash
./taos selftest
```

Tests build their projects in temporary folders. A new protection gets a case
in [`test_counterexamples.py`](test_counterexamples.py) and an entry in
[`evals/mutations.py`](../evals/mutations.py), so that removing it is noticed.

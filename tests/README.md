# The self-test suite

The behaviours the system promises, written as tests. Run them all from the
repository root:

```sh
./taos selftest
```

Tests build their projects in temporary folders. A new protection gets a case
in [`test_counterexamples.py`](test_counterexamples.py) and an entry in
[`evals/mutations.py`](../evals/mutations.py), so that removing it is noticed.

<!-- trail: written by docs/trail.py from docs/trail.json. Change the order there, not these lines. -->

---

**Next** · [The public page](../site/README.md)

<sub>Page 7 of 9 in [Understand or change the system](../docs/README.md#understand-or-change-the-system) · [Documentation map](../docs/README.md) · [Front page](../README.md)</sub>
<!-- /trail -->

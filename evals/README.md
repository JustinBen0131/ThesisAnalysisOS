# The experiments behind the claims

The scripts here reproduce the measurements the documentation quotes. What
each one measured is saved in [`results/`](results/), and
[`claims.py`](claims.py) checks every row of the
[claim register](../docs/CLAIMS.md) against the code and those records.

```sh
python3 evals/claims.py --strict            # every claim against the code as it is
python3 evals/refresh_results.py --check    # which saved measurements an edit affects
```

The findings under "What was measured" in the [method](../docs/METHOD.md)
come from the private project this repository grew out of. Nothing here can
reproduce them, and the register lists them apart, under
[Reported, not reproducible here](../docs/CLAIMS.md#reported-not-reproducible-here).

[Contributing](../CONTRIBUTING.md) says how to regenerate a record after a
change.

<!-- trail: written by docs/trail.py from docs/trail.json. Change the order there, not these lines. -->

---

**Next** · [Does the old receipt still support the measurement?](../docs/MEASUREMENT_AUDIT.md)

<sub>Page 2 of 11 in [Check the evidence](../docs/README.md#check-the-evidence) · [Documentation map](../docs/README.md) · [Front page](../README.md)</sub>
<!-- /trail -->

# The experiments behind the claims

The scripts here reproduce the measurements the documentation quotes. What
each one measured is saved in [`results/`](results/), and
[`claims.py`](claims.py) checks every row of the
[claim register](../docs/CLAIMS.md) against the code and those records.

```bash
python3 evals/claims.py --strict            # every claim against the code as it is
python3 evals/refresh_results.py --check    # which saved measurements an edit affects
```

[Contributing](../CONTRIBUTING.md) says how to regenerate a record after a
change.

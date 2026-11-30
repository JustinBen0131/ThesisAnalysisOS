# A small measurement

Six pendulum swings, a fit for g, and a check. `taos demo` copies this folder
to a temporary place and uses it to show what TAOS records about a result. It
has no dependencies.

    python3 analysis/fit.py      prints g and its uncertainty
    python3 analysis/check.py    the check: five swings or more, g in 9.6 to 10.0, error up to 0.2

| File | What it is |
|---|---|
| `data/swings.csv` | what was measured |
| `analysis/fit.py`, `analysis/check.py` | what is computed from it, and the check |
| `figures/style.txt` | how the plot looks; the check does not read it |

In the demo the check is declared to read `analysis/` and `data/`, so an edit
to the plot style leaves a passed check alone and an edit to the data does
not. A second check in the demo reads `figures/style.txt` while declaring
only the analysis. It is marked isolated, so it fails until its declaration
names the figures.

<!-- trail: written by docs/trail.py from docs/trail.json. Change the order there, not these lines. -->

---

**Next** · [One setting, one check](../instrument_setting/README.md)

<sub>Page 5 of 7 in [Start](../../docs/README.md#start) · [Documentation map](../../docs/README.md) · [Front page](../../README.md)</sub>
<!-- /trail -->

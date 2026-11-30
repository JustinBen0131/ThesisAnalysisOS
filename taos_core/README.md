# The engine

Everything `./taos` does is in this folder. It needs Python 3.9 or later and
only the standard library.

Three files carry the idea:

- [`basis.py`](basis.py) compares what a result was filed under with the
  files as they are now.
- [`gates.py`](gates.py) runs a check, files its result under the inputs
  declared for it, and reuses it while those are the same. An open check
  relies on that declaration. An isolated check runs in a folder with
  [a selected set of inputs](../policies/GATES.md#isolating-a-gate).
- [`standing.py`](standing.py) answers `taos why`: what a task rests on and
  whether each part still holds.

[Architecture](../docs/ARCHITECTURE.md) maps each question to its module and
its tests. [The specification](../docs/SPEC.md) is binding.

<!-- trail: written by docs/trail.py from docs/trail.json. Change the order there, not these lines. -->

---

**Next** · [ThesisAnalysisOS — Build Specification](../docs/SPEC.md)

<sub>Page 4 of 9 in [Understand or change the system](../docs/README.md#understand-or-change-the-system) · [Documentation map](../docs/README.md) · [Front page](../README.md)</sub>
<!-- /trail -->

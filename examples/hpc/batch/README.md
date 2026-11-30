# A batch that finished cleanly

Six jobs reran a survey after its accepted range was widened from 0–60 to
0–80. Every job finished. The original range still holds 480 records and the
two added ranges hold none.

- `jobs/jobs.csv` is what the six jobs counted.
- `checks/finished.py` passes when every job finished and every count is a
  whole number. It cannot say why a count is zero.

Whether those zeros are a result is a question no file here answers.
`./taos demo method` takes that question from open to tested, accepted and
then stale, using the case in
[`../pilot/range-change.json`](../pilot/range-change.json). The data are
synthetic.

<!-- trail: written by docs/trail.py from docs/trail.json. Change the order there, not these lines. -->

---

**Next** · [Can these measurements determine the signal?](../../check_span/README.md)

<sub>Page 3 of 7 in [Start](../../../docs/README.md#start) · [Documentation map](../../../docs/README.md) · [Front page](../../../README.md)</sub>
<!-- /trail -->

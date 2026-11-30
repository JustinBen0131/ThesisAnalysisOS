"""The check: every job finished and every count is a whole number. It says nothing about why a count is zero."""

import csv
import sys

with open("jobs/jobs.csv", newline="", encoding="utf-8") as handle:
    rows = list(csv.DictReader(handle))
ranges = [name for name in (rows[0] if rows else {}) if name.startswith("range_")]
problems = []
if not rows:
    problems.append("no jobs are listed")
unfinished = [row["file"] for row in rows if row["state"] != "finished"]
if unfinished:
    problems.append("not finished: " + ", ".join(unfinished))
if any(not row[name].isdigit() for row in rows for name in ranges):
    problems.append("a count is not a whole number")
if problems:
    print("; ".join(problems))
    sys.exit(1)
totals = {name: sum(int(row[name]) for row in rows) for name in ranges}
print("{0} of {0} jobs finished; records counted: {1}".format(
    len(rows), ", ".join("{0} in {1}".format(totals[name], name[6:].replace("_", "-")) for name in ranges)))

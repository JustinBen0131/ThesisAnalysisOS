#!/usr/bin/env python3
"""How often does a real project go back to an earlier version? Read-only.

Law L4 in `docs/STANDING_FUTURES.md` is about files that go back to a version that was recorded earlier. The lab
shows that the tool reads that case rightly. It cannot say how often the case arises in real work. This reads a
real repository and counts, two ways.

  committed history   along the main line (first parent only): a change that gives a path a content the same path
                      had at an earlier commit, and a commit whose whole tree equals the tree of an earlier commit
                      that is not the one just before it
  the working tree    the log git keeps of where HEAD has pointed in this clone: each move to a commit whose tree
                      HEAD had pointed at before, not counting the one it just left. A checkout of an earlier
                      state, a reset and a switch to another branch and back are all moves of this kind, and
                      committed history shows none of them.

What neither can see is stated in the output: committed history shows nothing that was tried and undone between two
commits; the log of HEAD belongs to one clone, is pruned by age (90 days unless configured otherwise), and shows
nothing that was never committed.

    python3 evals/history_returns.py <repository> [<revision>]

It prints JSON. It runs two fixed `git` commands that only read, and it writes nothing anywhere.
"""

from __future__ import annotations

import json
import statistics
import subprocess
import sys
from typing import Any, Dict, List, Optional

LIMITS = [
    "Committed history is a floor: a change tried and undone between two commits leaves no trace in it.",
    "The log of HEAD belongs to this clone, is pruned by age, and sees nothing that was never committed.",
    "Neither count says how often a recorded work product was among the files that went back.",
]


def git(repository: str, *args: str) -> str:
    return subprocess.run(["git", "-C", repository] + list(args), capture_output=True, text=True, errors="replace", check=True).stdout


def committed(repository: str, revision: str = "HEAD") -> Dict[str, Any]:
    """File contents and whole trees that come back, along the first-parent line that ends at `revision`."""
    out = git(repository, "log", "--first-parent", "-m", "--raw", "--no-abbrev", "--no-renames", "--reverse",
              "--format=commit %H %T", revision)
    commits = project_returns = changes = returns = commits_back = 0
    trees, last_tree, hit = set(), None, False
    seen: Dict[str, Dict[str, int]] = {}
    count: Dict[str, int] = {}
    gaps: List[int] = []
    paths_back = set()
    for line in out.splitlines():
        if line.startswith("commit "):
            commits += 1
            commits_back += hit
            hit = False
            tree = line.split()[2]
            if tree in trees and tree != last_tree:
                project_returns += 1
            trees.add(tree)
            last_tree = tree
        elif line.startswith(":"):
            head, _, path = line.partition("\t")
            new = head.split()[3]
            count[path] = count.get(path, 0) + 1
            if set(new) == {"0"}:
                continue                                  # the file was removed: there is no content to come back
            changes += 1
            before = seen.setdefault(path, {})
            if new in before:
                returns += 1
                hit = True
                paths_back.add(path)
                gaps.append(count[path] - before[new])
            before[new] = count[path]
    commits_back += hit
    return {"revision": revision, "commits_on_the_main_line": commits, "file_changes": changes,
            "file_changes_that_restore_an_earlier_content": returns,
            "share_of_file_changes": round(returns / changes, 4) if changes else None,
            "commits_with_at_least_one_such_change": commits_back,
            "share_of_commits": round(commits_back / commits, 4) if commits else None,
            "paths_that_ever_went_back": len(paths_back), "paths_changed": len(count),
            "changes_of_the_path_between_a_content_and_its_return": {
                "median": statistics.median(gaps) if gaps else None,
                "undone_at_the_next_change": sum(1 for gap in gaps if gap == 2)},
            "commits_whose_whole_tree_equals_an_earlier_commit": project_returns}


def working_tree(repository: str) -> Dict[str, Any]:
    """Moves of HEAD in this clone to a tree it had pointed at before, oldest first."""
    out = git(repository, "reflog", "show", "--date=unix", "--format=%T\t%gd\t%gs", "HEAD")
    entries = [line.split("\t", 2) for line in out.splitlines() if line.count("\t") >= 2][::-1]
    seen, last, returns, moves = set(), None, 0, 0
    kinds: Dict[str, int] = {}
    times: List[int] = []
    for tree, selector, subject in entries:
        stamp = selector.partition("{")[2].rstrip("}")
        if stamp.isdigit():
            times.append(int(stamp))
        if tree != last:
            moves += 1
            if tree in seen:
                returns += 1
                kind = subject.split(":", 1)[0].split(" ", 1)[0] or "other"
                kinds[kind] = kinds.get(kind, 0) + 1
        seen.add(tree)
        last = tree
    days: Optional[float] = round((max(times) - min(times)) / 86400.0, 1) if times else None
    return {"entries_in_the_log_of_HEAD": len(entries), "days_covered": days, "moves_to_a_different_tree": moves,
            "moves_to_a_tree_seen_before": returns,
            "share_of_moves": round(returns / moves, 4) if moves else None,
            "by_kind_of_move": dict(sorted(kinds.items())), "distinct_trees": len(seen)}


def measure(repository: str, revision: str = "HEAD") -> Dict[str, Any]:
    return {"repository": repository, "committed_history": committed(repository, revision),
            "working_tree": working_tree(repository), "limits": LIMITS}


def main(argv: Optional[List[str]] = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0 if args else 2
    print(json.dumps(measure(args[0], args[1] if len(args) > 1 else "HEAD"), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

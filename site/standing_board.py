"""The standing board: three practice results, the three things they stand on, and one file nobody listed.

`board()` returns the static HTML for the homepage opening: results drawn as bricks lying on the stones they recorded,
so position alone says what stands on what. With scripts off it reads correctly: every result holds and a sentence
says what a change would do. `assets/standing-board.js` lets a visitor change an input and check a
result again; `assets/standing-board.css` styles it. `practice_card()` returns the single practice result that
`./taos welcome` shows on real files, with the same words.

The project is a practice one and the page says so: Table, Model and Simulation, standing on the data, the code and a setting. The answers are not written by hand: `record()` builds the
project in a temporary folder, makes every combination of changes on real files, asks `taos_core.basis` what each
result's standing is, runs the table's real check, and keeps what it was told. The page replays that record. The
build stops if the record stops showing what the page promises: one change must leave something holding and turn
something stale, a file nobody listed must read unknown, and a stale table must fail its check until it is redone.
"""
import html
import itertools
import json
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from taos_core import basis  # noqa: E402

INPUTS = (("data", "the data", "data/measurements.csv"),
          ("code", "the code", "analysis/fit.py"),
          ("setting", "a setting", "config/settings.json"))
UNLISTED = ("unlisted", "Now change a file nobody listed", "notes/todo.txt")
RESULTS = (("table", "Table", ("data",)),
           ("model", "Model", ("data", "code")),
           ("simulation", "Simulation", ("code", "setting")))
MARKS = {"holds": "✓", "stale": "!", "fails": "×", "unknown": "?"}
MEANING = (("holds", "Checked on exactly these inputs, and it passed."),
           ("stale", "Something it recorded has changed since. It names what."),
           ("fails", "Checked on these inputs, and it did not pass."),
           ("unknown", "Nothing recorded can say. Never rounded up to holds."))
FIRST = {"data/measurements.csv": "3\n4\n5\n", "analysis/fit.py": "tolerance = 0.5\n",
         "config/settings.json": '{"units": "mm"}\n', "notes/todo.txt": "call the lab\n",
         "results/table.txt": "average = 4.0\n"}
EDITS = {"data": "3\n4\n8\n", "code": "tolerance = 0.4\n", "setting": '{"units": "cm"}\n', "unlisted": "call the lab today\n"}
SETTINGS = {"domains": {"the data": ["data/*"], "the code": ["analysis/*"], "a setting": ["config/*"],
                        "results": ["results/*"]}}
FILES = {key: path for key, _label, path in INPUTS + (UNLISTED,)}
LABELS = {key: label for key, label, _path in INPUTS}


def _write(root, files):
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


def _checks(root):
    """Each result's check, run on real files. The table's can fail: it compares a stored number with the data."""
    values = [float(line) for line in (root / "data/measurements.csv").read_text(encoding="utf-8").split()]
    stored = float((root / "results/table.txt").read_text(encoding="utf-8").split("=")[1])
    now = sum(values) / len(values)
    tolerance = float((root / "analysis/fit.py").read_text(encoding="utf-8").split("=")[1])
    units = json.loads((root / "config/settings.json").read_text(encoding="utf-8"))["units"]
    table = (True, "the table matches the data: average = {0:.1f}".format(now)) if abs(stored - now) < 1e-9 else (
        False, "the table says {0:.1f} and the data now average {1:.1f}".format(stored, now))
    spread = max(values) - min(values)
    fits = 0 < tolerance < 1 and len(values) >= 3
    model = (fits, "{0} values fitted, spread {1:.0f}, tolerance {2}, {3} its limits".format(
        len(values), spread, tolerance, "inside" if fits else "outside"))
    runs = units in ("mm", "cm") and 0 < tolerance < 1
    simulation = (runs, "tolerance {0} in {1}, {2} its limits".format(tolerance, units, "inside" if runs else "outside"))
    return {"table": table, "model": model, "simulation": simulation}


def record():
    """Every answer the page shows, as the kernel and the real check gave them."""
    keys = [key for key, _label, _path in INPUTS] + [UNLISTED[0]]
    answers = {key: {} for key, _label, _reads in RESULTS}
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        _write(root, FIRST)
        before = basis.snapshot(root, SETTINGS)
        kept = {key: basis.digests(before, [LABELS[name] for name in reads]) for key, _label, reads in RESULTS}
        checks = {key: {} for key, _label, _reads in RESULTS}
        for size in range(len(keys) + 1):
            for changed in itertools.combinations(keys, size):
                _write(root, FIRST)
                _write(root, {FILES[key]: EDITS[key] for key in changed})
                now = basis.snapshot(root, SETTINGS)
                for key, _label, reads in RESULTS:
                    verdict = basis.compare(kept[key], now, listed=before, declared=True)
                    seen = "+".join(name for name in changed if name in reads or name == UNLISTED[0])
                    told = {"state": verdict["state"], "reason": verdict["reason"]}
                    if answers[key].setdefault(seen, told) != told:
                        raise ValueError("A change the {0} never recorded altered its standing.".format(key))
        for data, code, setting, made in itertools.product((0, 1), repeat=4):
            _write(root, FIRST)
            _write(root, {FILES[key]: EDITS[key] for key, on in (("data", data), ("code", code), ("setting", setting)) if on})
            _write(root, {"results/table.txt": "average = {0}\n".format("5.0" if made else "4.0")})
            for key, name in (("table", "d{0}m{1}".format(data, made)), ("model", "d{0}c{1}".format(data, code)),
                              ("simulation", "c{0}s{1}".format(code, setting))):
                passed, said = _checks(root)[key]
                told = {"passed": bool(passed), "says": said}
                if checks[key].setdefault(name, told) != told:
                    raise ValueError("The {0}'s check answered differently for the same inputs.".format(key))
        _write(root, FIRST)
        _write(root, {"results/table.txt": "average = 5.0\n"})
        redone = basis.compare(kept["model"], basis.snapshot(root, SETTINGS), listed=before, declared=True)
    one = {key: [answers[result][key if key in reads or key == UNLISTED[0] else ""]["state"]
                 for result, _label, reads in RESULTS] for key in keys}
    if (any(sorted(set(one[key])) != ["holds", "stale"] for key in keys[:-1]) or set(one[UNLISTED[0]]) != {"unknown"}
            or any(answers[result][""]["state"] != "holds" for result in answers)
            or [checks["table"][name]["passed"] for name in ("d0m0", "d1m0", "d1m1", "d0m1")] != [True, False, True, False]
            or not all(told["passed"] for key in ("model", "simulation") for told in checks[key].values())
            or redone["state"] != "holds"):
        raise ValueError("The standing board no longer shows what the homepage says it shows; fix it before publishing.")
    return {"answers": answers, "checks": checks}


def _word(state):
    return '<span class="sb-word" data-state="{0}"><i aria-hidden="true">{1}</i>{0}</span>'.format(state, MARKS[state])


def legend():
    rows = "".join('<div><dt>{0}</dt><dd>{1}</dd></div>'.format(_word(state), html.escape(meaning))
                   for state, meaning in MEANING)
    return '<dl class="sb-legend" aria-label="The four words">{0}</dl>'.format(rows)


# The drawing: two courses on a grid of seven half-bricks. A result is a brick, an input is a foundation stone, and
# a brick lies on exactly the stones its result recorded. Nothing else says what stands on what, so the build checks it.
STONES = {"data": (0, 3), "code": (3, 5), "setting": (5, 7)}
BRICKS = {"table": (0, 2), "model": (2, 4), "simulation": (4, 7)}


def _rests(key):
    """The stones under one brick, with the stretch of the brick that lies on each, in grid units."""
    left, right = BRICKS[key]
    return [(name, max(left, a), min(right, b)) for name, (a, b) in STONES.items() if max(left, a) < min(right, b)]


def _place(span):
    return "grid-column:{0}/span {1}".format(span[0] + 1, span[1] - span[0])


def board(recorded=None):
    recorded = recorded or record()
    for key, _label, reads in RESULTS:
        if [name for name, _a, _b in _rests(key)] != list(reads):
            raise ValueError("The drawing rests the {0} on a stone it never recorded; fix it before publishing.".format(key))
    bricks = []
    for key, label, reads in RESULTS:
        left, right = BRICKS[key]
        rises = "".join('<i class="sb-rise" data-from="{0}" style="left:{1:.4g}%;width:{2:.4g}%"></i>'.format(
            name, 100.0 * (a - left) / (right - left), 100.0 * (b - a) / (right - left)) for name, a, b in _rests(key))
        stands = " and ".join(LABELS[name] for name in reads)
        bricks.append(
            '<div class="sb-result" data-result="{0}" data-state="holds" style="{1}">'
            '<span class="sb-rises" aria-hidden="true">{2}</span><b>{3}</b>{4}'
            '<span class="sr">stands on {5}</span>'
            '<button type="button" class="sb-act" data-act="check" hidden>Check it</button></div>'.format(
                key, _place(BRICKS[key]), rises, label, _word("holds"), html.escape(stands)))
    stones = "".join(
        '<button type="button" class="sb-input" data-input="{0}" aria-pressed="false" style="{1}" disabled>{2}</button>'.format(
            key, _place(STONES[key]), html.escape(label)) for key, label, _path in INPUTS)
    payload = html.escape(json.dumps({
        "inputs": {key: {"label": label, "file": path} for key, label, path in INPUTS + (UNLISTED,)},
        "results": {key: {"label": label, "reads": list(reads)} for key, label, reads in RESULTS},
        "answers": recorded["answers"], "checks": recorded["checks"]}, separators=(",", ":")), quote=True)
    return (
        '<div class="sb" id="standing-board" data-record="{payload}">'
        '<div class="sb-wall">'
        '<div class="sb-results" role="group" aria-label="Three results">{bricks}</div>'
        '<div class="sb-inputs" role="group" aria-label="What they stand on. Press one to change it.">{stones}</div></div>'
        '<p class="sb-say" role="status" aria-atomic="true">Three results. Each stands on what it was made from.</p>'
        "<p class=\"sb-note\">A replay of the real tool on a practice project. "
        '<span class="sb-cue" hidden>Your turn: press the data or a setting.</span>'
        '<a href="#run" hidden>Run it on yours <span aria-hidden="true">↓</span></a></p>'
        '<div class="sb-aside"><button type="button" class="sb-input sb-unlisted" data-input="{unlisted}" aria-pressed="false" disabled>{unlisted_label}</button>'
        '<button type="button" class="sb-reset" data-act="reset" hidden>Start over</button></div>'
        '</div>').format(
            payload=payload, bricks="".join(bricks), stones=stones, unlisted=UNLISTED[0],
            unlisted_label=html.escape(UNLISTED[1]))


def practice_card(recorded=None):
    """The practice result as `./taos welcome` shows it, with its three presses. Static state: it holds."""
    recorded = recorded or record()
    payload = html.escape(json.dumps(recorded["checks"], separators=(",", ":")), quote=True)
    return (
        '<div class="sb-practice" id="practice-result" data-checks="{0}">'
        '<p class="sb-lab">The first ten seconds, on a practice result</p>'
        '<div class="sb-claim"><span class="sb-value">average = 4.0</span>{1}</div>'
        '<p class="sb-made">made from data.csv: <b>3, 4, 5</b></p>'
        '<p class="sb-means" role="status" aria-atomic="true">It matches its data, so it holds.</p>'
        '<button type="button" class="sb-main" data-act="practice" hidden>Change the data</button>'
        '<ol class="sb-steps"><li><b>Change</b> a file <i data-state="stale">stale</i></li>'
        '<li><b>Check</b> it <i data-state="fails">fails</i></li>'
        '<li><b>Redo</b> the result <i data-state="holds">holds</i></li></ol></div>').format(payload, _word("holds"))


if __name__ == "__main__":
    print(json.dumps(record(), indent=1))

#!/usr/bin/env python3
"""Draw how the parts of this repository connect, in the same hand as the film.

    python3 docs/system.py --write     draw the four pictures again
    python3 docs/system.py --verify    exit 1 unless the saved pictures are what this draws now

Two rows, one shape. A result in your project: who asks, the command, the engine, the record, the
answer. A claim in this repository: the public page, the claim register, the experiments and the tests
that hold the two together. Every part drawn is a path that exists here, and tests/test_system_map.py
fails if one is renamed or the pictures drift from this script.

The colours, the type and the fitness check are the film's own, read from docs/story.py.
Standard library only.
"""

from __future__ import annotations

import argparse
import sys
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import story  # noqa: E402  the film: one palette, one set of letterforms, one fitness check

PICTURES = {"dark": HERE / "system-dark.svg", "light": HERE / "system-light.svg"}
STILLS = {"dark": HERE / "system-dark-still.svg", "light": HERE / "system-light-still.svg"}

W, H = 880, 406
LEFT, RIGHT = 40, 840
LOOP = 12.0                     # seconds
TITLE = "How the parts of ThesisAnalysisOS connect."
ABOVE = "HOW THE PARTS CONNECT"
HEADLINE = ("One rule for your results.", "The same rule for its own claims.")

# Each row: its name, then (part, width, what it is) joined by the word on the line between them.
RESULT = ("A RESULT IN YOUR PROJECT",
          (("you or your agent", 142, "asks what still holds"), ("taos", 58, "the command"),
           ("taos_core/", 94, "the engine"), (".taos/", 66, "the record")),
          ("RUNS", "CALLS", "KEEPS", "ANSWERS"))
CLAIM = ("A CLAIM IN THIS REPOSITORY",
         (("site/", 60, "the public page"), ("docs/CLAIMS.md", 121, "every claim, one row"),
          ("evals/", 66, "experiments, saved runs"), ("tests/", 66, "fail when the two disagree")),
         ("SHOWS", "RESTS ON", "CHECKED BY"))
AROUND = ("AROUND THEM",
          (("examples/", "cases you can run offline"), ("exchange/", "notes cited by content address"),
           ("policies/", "what an assistant works under"), ("docs/", "the map, the method, each study")))
ANSWERS = (("holds", 60), ("stale", 72), ("fails", 60), ("unknown", 72))
NOT_IN_THE_TREE = {"you or your agent": "the reader", ".taos/": "the record a copy keeps for itself, ignored by Git"}


def parts():
    """Every path the picture names, so a test can ask that each is there."""
    named = [part for part, _, _ in RESULT[1] + CLAIM[1]] + [part for part, _ in AROUND[1]]
    return [part for part in named if part not in NOT_IN_THE_TREE]


def told():
    """The picture in words, for a reader who cannot see it."""
    def row(name, spots, words, last=""):
        steps = ["{0} ({1})".format(part, what) for part, _, what in spots]
        said = "".join("{0} {1} ".format(step, word.lower()) for step, word in zip(steps, words))
        return "{0}: {1}{2}.".format(name.capitalize(), said, last or steps[-1])
    return " ".join([
        " ".join(HEADLINE),
        row(RESULT[0], RESULT[1], RESULT[2], "one of " + ", ".join(word for word, _ in ANSWERS)),
        row(CLAIM[0], CLAIM[1], CLAIM[2]),
        "Around them: " + "; ".join("{0}, {1}".format(part, what) for part, what in AROUND[1]) + "."])


def edge(near, far, y, word, colour):
    """A line from one part to the next, with its word above it and an arrowhead where it lands."""
    path = "M{a} {y}H{b}M{c} {u}L{b} {y}L{c} {d}".format(
        a=story.num(near + 5), b=story.num(far - 5), c=story.num(far - 11), y=story.num(y), u=story.num(y - 4), d=story.num(y + 4))
    return ('<path d="{0}" fill="none" stroke="{1}" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/>'.format(path, colour)
            + story.text((near + far) / 2.0, y - 8, "mo l", word, ' text-anchor="middle"'))


def spread(spots, first, last, share=None):
    """Where each part of a row starts, so the row runs from one margin to the other. A longer word gets a longer line."""
    share = share or [1.0] * (len(spots) - 1)
    free = last - first - sum(width for _, width, _ in spots)
    starts, x = [], float(first)
    for index, (_, width, _) in enumerate(spots):
        starts.append(round(x))
        if index < len(share):
            x += width + free * share[index] / sum(share)
    return starts


def draw(theme, still=False):
    """One picture, as text. A still is the same picture with nothing that moves."""
    c = story.THEMES[theme]
    out, moving, rules = [], [], []
    add = out.append
    add(story.text(LEFT, 46, "mo l", ABOVE))
    add(story.text(LEFT, 88, "h", '{0} <tspan class="vstale i">{1}</tspan>'.format(*HEADLINE)))

    def pulse(name, y, colour, start, end, leave, arrive):
        """A dot that travels a row once in every loop, under the parts it passes."""
        def at(seconds):
            return "{0}%".format(story.num(100.0 * seconds / LOOP))
        rules.append(".{n}{{animation-name:{n}}}@keyframes {n}{{0%,{a}{{opacity:0;transform:translateX({x}px)}}"
                     "{b}{{opacity:1;transform:translateX({x}px)}}{c}{{opacity:1;transform:translateX({z}px)}}"
                     "{d},100%{{opacity:0;transform:translateX({z}px)}}}}".format(
                         n=name, a=at(leave), b=at(leave + 0.4), c=at(arrive), d=at(arrive + 0.5),
                         x=story.num(start), z=story.num(end)))
        moving.append(story.PULSE.format(name, story.num(y), colour))

    # A result in your project: the row ends in the four answers, two over two.
    name, spots, words = RESULT
    y = 142
    block = ANSWERS[0][1] + 6 + ANSWERS[1][1]
    starts = spread(spots + (("", block, ""),), LEFT, RIGHT, [len(word) + 6.0 for word in words])
    add(story.text(LEFT, y - 16, "mo l", name))
    lines, chips = [], []
    for index, (part, width, what) in enumerate(spots):
        lines.append(edge(starts[index] + width, starts[index + 1], y + 12, words[index], c["mute"]))
        chips.append(story.chip(starts[index], y, width, escape(part), c["soft"], c["ink"], c["card"], "s"))
        chips.append(story.text(starts[index], y + 43, "g", escape(what)))
    for index, (word, width) in enumerate(ANSWERS):
        x = starts[-1] + (ANSWERS[0][1] + 6 if index % 2 else 0)
        chips.append(story.chip(x, y - 15 + 30 * (index // 2), width, word, c[word], c[word], c["card"], "s"))
    pulse("ka", y + 12, c["stale"], starts[0] + spots[0][1] + 4, starts[-1] - 4, 0.6, 4.6)
    result = lines, chips

    # A claim in this repository: the same shape, drawn from the public page back to the tests.
    name, spots, words = CLAIM
    y = 238
    starts = spread(spots, LEFT, RIGHT, [len(word) + 6.0 for word in words])
    add(story.text(LEFT, y - 16, "mo l", name))
    lines, chips = [], []
    for index, (part, width, what) in enumerate(spots):
        if index + 1 < len(spots):
            lines.append(edge(starts[index] + width, starts[index + 1], y + 12, words[index], c["mute"]))
        chips.append(story.chip(starts[index], y, width, escape(part), c["soft"], c["ink"], c["card"], "s"))
        last = index + 1 == len(spots)
        chips.append(story.text(RIGHT if last else starts[index], y + 43, "g", escape(what), ' text-anchor="end"' if last else ""))
    pulse("kb", y + 12, c["holds"], starts[0] + spots[0][1] + 4, starts[-1] - 4, 6.2, 10.6)

    for row in (result, (lines, chips)):
        add("".join(row[0]))
    if not still:
        add("".join(moving))
    for row in (result, (lines, chips)):
        add("".join(row[1]))

    # Around them: the parts that stand beside both rows.
    name, spots = AROUND
    y = 334
    add(story.text(LEFT, y - 16, "mo l", name))
    step = (RIGHT - LEFT) / float(len(spots))
    for index, (part, what) in enumerate(spots):
        x = LEFT + step * index
        add(story.chip(x, y, round(6.92 * len(part) + 24), escape(part), c["soft"], c["ink"], c["card"], "s"))
        add(story.text(x, y + 43, "g", escape(what)))

    css = ["text{font-family:" + story.SANS + "}", ".mo{font-family:" + story.MONO + "}",
           ".l{font-size:10.5px;letter-spacing:.16em;fill:" + c["mute"] + "}",
           ".h{font-size:24px;font-weight:700;fill:" + c["ink"] + "}", ".i{font-style:italic}",
           ".g{font-size:11.5px;fill:" + c["soft"] + "}", ".ch{font-size:11.5px}", ".vstale{fill:" + c["stale"] + "}"]
    if not still:
        css += [".a{opacity:0;animation:" + story.num(LOOP) + "s linear infinite}"] + rules
        css.append("@media (prefers-reduced-motion:reduce){*{animation:none!important}}")
    shapes = '<pattern id="g" width="22" height="22" patternUnits="userSpaceOnUse"><circle cx="11" cy="11" r=".8" fill="{dot}"/></pattern>'.format(**c)
    picture = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-labelledby="t d">'
               '<title id="t">{title}</title><desc id="d">{told}</desc><style>{css}</style><defs>{shapes}</defs>'
               '<rect x=".5" y=".5" width="{iw}" height="{ih}" rx="16" fill="{card}" stroke="{edge}"/>'
               '<rect x="1" y="1" width="{gw}" height="{gh}" rx="16" fill="url(#g)"/>{parts}</svg>\n').format(
                   w=W, h=H, title=escape(TITLE), told=escape(told()), css="".join(css), shapes=shapes, iw=W - 1, ih=H - 1,
                   gw=W - 2, gh=H - 2, card=c["card"], edge=c["edge"], parts="".join(out))
    found = story.problems(theme, picture)
    if still and ("animation" in picture or "@keyframes" in picture):
        found.append("a still picture has something that moves")
    if found:
        raise ValueError("the {0} picture is not fit to keep: {1}".format(theme, "; ".join(found)))
    return picture


def main():
    parser = argparse.ArgumentParser(description="Draw how the parts of this repository connect.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="draw the four pictures again")
    mode.add_argument("--verify", action="store_true", help="fail if a saved picture is not what this draws now")
    args = parser.parse_args()
    drawn = {}
    for theme in sorted(story.THEMES):
        drawn[PICTURES[theme]] = draw(theme)
        drawn[STILLS[theme]] = draw(theme, still=True)
    if args.write:
        for path, picture in drawn.items():
            path.write_text(picture, encoding="utf-8")
            print("wrote {0} ({1} bytes)".format(path.relative_to(REPO).as_posix(), len(picture.encode("utf-8"))))
        return 0
    drifted = [path.relative_to(REPO).as_posix() for path, picture in drawn.items()
               if not path.is_file() or path.read_text(encoding="utf-8") != picture]
    if drifted:
        print("{0} is not what docs/system.py draws now. Draw it again: python3 docs/system.py --write".format(" and ".join(drifted)),
              file=sys.stderr)
        return 1
    print("The pictures of how the parts connect are what docs/system.py draws now.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

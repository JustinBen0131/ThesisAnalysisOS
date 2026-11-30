#!/usr/bin/env python3
"""Draw the film at the top of README.md: docs/story-dark.svg and docs/story-light.svg.

The film tells one small story in twenty seconds. Its terminal lines are not
typed here. They are read from evals/results/followups/setting-change.json,
the saved run of that story, so the picture shows what the engine printed.

    python3 docs/story.py --write     draw both pictures again
    python3 docs/story.py --verify    fail if a saved picture is not what this draws now

Every drawing is checked before it is kept: each text colour has to be legible
on its background in both themes, a picture has to stay under a size limit,
and nothing in it may run a script or load a font, an image or an address.
Colour is used for the engine's four answers and for nothing else. Where
motion is turned off or cannot play, the picture is its own last frame.
"""
import argparse
import json
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape

REPO = Path(__file__).resolve().parents[1]
RECORD = REPO / "evals" / "results" / "followups" / "setting-change.json"
PICTURES = {"dark": REPO / "docs" / "story-dark.svg", "light": REPO / "docs" / "story-light.svg"}
# The last frame with nothing that moves. README.md offers these first to a reader who asks for reduced motion,
# because a browser does not always pass that preference into a picture.
STILLS = {"dark": REPO / "docs" / "story-dark-still.svg", "light": REPO / "docs" / "story-light-still.svg"}

LOOP = 20.0                     # seconds
END = LOOP - 0.4                # when the last frame starts to fade
W, H = 880, 484
LEFT, RIGHT = 48, 832
DAYS = 19
STEP = 0.11                     # seconds between one tile and the next
ACTS = ((0.0, 5.0, "DAY 19"), (5.0, 10.6, "DAY 1 · NO RECORD"), (10.6, LOOP, "DAY 1 · WITH TAOS"))
LIMIT = 40000                   # bytes a picture may weigh
LEGIBLE = 4.5                   # contrast every text colour needs on its background
ANSWERS = ("holds", "stale", "fails", "unknown")

SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,'Liberation Mono',monospace"
TITLE = "What still holds? A twenty-second film."
CLOSING = "Each result is kept with the inputs and checks it depended on. Ask later, and it says what still holds."

THEMES = {
    "dark": {"card": "#14171c", "edge": "#2a303a", "dot": "#20252d", "ink": "#edeae3", "soft": "#c2beb4",
             "mute": "#9198a1", "term": "#0b0d11", "tile": "#e9e6df", "on_tile": "#14171c", "on_stale": "#14171c",
             "holds": "#6cc08b", "stale": "#e0a561", "fails": "#e58572", "unknown": "#9aa0a8"},
    "light": {"card": "#fcfbf8", "edge": "#d8d4ca", "dot": "#e6e3db", "ink": "#1a1d23", "soft": "#474c55",
              "mute": "#666c75", "term": "#f3f1eb", "tile": "#1f232a", "on_tile": "#fcfbf8", "on_stale": "#fcfbf8",
              "holds": "#1b7340", "stale": "#8f5400", "fails": "#ad3b27", "unknown": "#5a616b"},
}
# Every pair of (text colour, the background it is drawn on).
PAIRS = (("ink", "card"), ("soft", "card"), ("mute", "card"), ("ink", "term"), ("mute", "term"), ("stale", "term"),
         ("holds", "card"), ("stale", "card"), ("fails", "card"), ("unknown", "card"),
         ("on_tile", "tile"), ("on_stale", "stale"))


def num(value):
    """A number written as briefly as it can be."""
    return "{0:.2f}".format(value).rstrip("0").rstrip(".")


def contrast(one, other):
    """The WCAG contrast ratio of two #rrggbb colours."""
    def light(colour):
        parts = [int(colour[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
        r, g, b = [p / 12.92 if p <= 0.03928 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    high, low = sorted((light(one), light(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def heard(record=None):
    """What the saved run says: the file that changed, the question asked and the engine's answer."""
    record = json.loads(RECORD.read_text(encoding="utf-8")) if record is None else record
    steps = {step["id"]: step for step in record["steps"]}
    answer = steps["after"]
    said = {"file": steps["setting-switched"]["file"], "command": answer["command"],
            "lines": list(answer["printed"][:3]), "task": record["standing"]["task"],
            "check": record["standing"]["check"]["name"], "record": RECORD.relative_to(REPO).as_posix()}
    first = said["lines"][0] if said["lines"] else ""
    if first.split()[:1] != ["stale"] or said["file"] not in first:
        raise ValueError("the saved run no longer answers stale and names the changed file, so the film would not be true")
    return said


class Film:
    """Collects the markup and gives each distinct motion one keyframe rule."""

    def __init__(self):
        self.rules = {}
        self.parts = []

    def add(self, markup):
        self.parts.append(markup)

    def key(self, frames):
        """The class that plays these (seconds, declarations) frames once per loop."""
        seen, css = set(), []
        for seconds, declarations in frames:
            at = num(100.0 * seconds / LOOP)
            if at not in seen:
                seen.add(at)
                css.append(at + "%{" + declarations + "}")
        return self.rules.setdefault("".join(css), "k" + str(len(self.rules)))

    def on(self, start, end=END, fade=0.3, out=None):
        """The class of something visible from start to end, in seconds of the loop."""
        out = fade if out is None else out
        return self.key([(0, "opacity:0"), (start, "opacity:0"), (start + fade, "opacity:1"),
                         (end, "opacity:1"), (min(end + out, LOOP), "opacity:0"), (LOOP, "opacity:0")])


def text(x, y, classes, words, more=""):
    return '<text x="{0}" y="{1}" class="{2}"{3}>{4}</text>'.format(num(x), num(y), classes, more, words)


DASH = ' stroke-dasharray="3 4"'
PULSE = '<g class="a {0}"><circle cy="{1}" r="9" fill="{2}" opacity=".22"/><circle cy="{1}" r="3.5" fill="{2}"/></g>'


def at(x):
    return "transform:translateX({0}px)".format(num(x))


def chip(x, y, width, words, colour, ink, fill, classes, dash=""):
    return ('<g class="{c}"><rect x="{x}" y="{y}" width="{w}" height="24" rx="12" fill="{f}" stroke="{s}" stroke-width="1.2"{d}/>'
            '{t}</g>').format(c=classes, x=num(x), y=num(y), w=num(width), f=fill, s=colour, d=dash,
                              t=text(x + width / 2.0, y + 16, "mo ch", words, ' text-anchor="middle" fill="' + ink + '"'))


def draw(theme, said, still=False):
    """One picture, as text. A still is the film's last frame with nothing that moves."""
    c = THEMES[theme]
    film = Film()
    add, on = film.add, film.on
    first, flips, cut, third = 0.5, 6.2, 10.15, 10.8     # first tile, first doubt, end of act two, start of act three
    hold = flips - first
    arrive = [first + STEP * day for day in range(DAYS)]
    turn = [flips + STEP * day for day in range(DAYS)]

    # The line above the headline, and the headline, one pair for each act and one more for the close.
    for words, start, end, last in (("DAY 19", 0.15, 4.9, ""), ("BACK ON DAY 1, WITHOUT A RECORD", 5.2, 10.4, ""),
                                    ("DAY 1, WITH THESISANALYSISOS", third, END, " p")):
        add(text(LEFT, 46, "a" + last + " mo l " + on(start, end), words))
    stale = '<tspan class="vstale">stale</tspan>'
    for words, start, end, last in (("Every piece of work says finished.", 0.25, 4.9, ""),
                                    ("An AI agent changed one setting.", 5.3, 10.4, ""),
                                    ("That same day, the result reads " + stale + ".", third + 0.1, 16.7, ""),
                                    ('Something changed. <tspan class="vstale i">What still holds?</tspan>', 17.0, END, " p")):
        add(text(LEFT, 88, "a" + last + " h " + on(start, end), words))

    # What a result rests on, left to right. In act two only the changed file is known: nothing recorded the rest,
    # so the change sets out along the row and is lost. Act three draws the same row from the record.
    y = 196
    spots = ((LEFT, 58, said["task"]), (236, 120, "check " + said["check"]), (486, 156, said["file"]))
    links = ((spots[0][0] + spots[0][1], spots[1][0], "RESTS ON"), (spots[1][0] + spots[1][1], spots[2][0], "TESTED"))
    changed = text(spots[2][0] + spots[2][1] + 10, y + 16, "mo ch", "changed", ' fill="' + c["stale"] + '"')
    add('<g class="a ' + on(5.9, cut) + '">' + changed)
    for near, far, _ in links:
        add('<path d="M{0} {1}H{2}" fill="none" stroke="{3}" stroke-width="1.2"{4}/>'.format(near, y + 12, far, c["mute"], DASH)
            + text((near + far) / 2.0, y + 5, "mo l", "NO RECORD", ' text-anchor="middle"'))
    add("</g>")
    lost = film.key([(0, "opacity:0;" + at(spots[2][0])), (6.0, "opacity:0;" + at(spots[2][0])), (6.08, "opacity:1;" + at(spots[2][0])),
                     (6.6, "opacity:0;" + at(links[1][0] + 24)), (LOOP, "opacity:0;" + at(links[1][0] + 24))])
    add(PULSE.format(lost, y + 12, c["stale"]))
    for x, width, _ in spots[:2]:
        add(chip(x, y, width, "?", c["mute"], c["mute"], c["card"], "a " + on(5.9, cut), DASH))
    add(chip(spots[2][0], y, spots[2][1], escape(said["file"]), c["stale"], c["stale"], c["card"], "a " + on(5.7, cut)))

    # Acts one and two: nineteen days of work arrive solid, then turn hollow one by one.
    pop = film.key([(0, "transform:scale(.6)"), (0.18, "transform:none"), (hold - 0.12, "transform:none"),
                    (hold, "transform:scaleX(0)"), (hold + 0.12, "transform:none"), (LOOP, "transform:none")])
    solid = film.key([(0, "opacity:0"), (0.12, "opacity:1"), (hold, "opacity:1"), (hold + 0.01, "opacity:0"), (LOOP, "opacity:0")])
    hollow = film.key([(0, "opacity:1"), (7.0, "opacity:1"), (7.01, "opacity:0"), (LOOP, "opacity:0")])
    tick = film.key([(0, "opacity:1"), (STEP, "opacity:0"), (LOOP, "opacity:0")])
    add('<g class="a ' + on(0.3, cut, 0.25) + '">')
    for day in range(DAYS):
        add('<g transform="translate({x} 108)"><g class="t {pop}" style="animation-delay:{a}s">'
            '<use href="#ta" class="a {solid}" style="animation-delay:{a}s"/>'
            '<use href="#tb" class="a {hollow}" style="animation-delay:{b}s"/></g>{n}</g>'.format(
                x=LEFT + 38 * day, pop=pop, solid=solid, hollow=hollow, a=num(arrive[day]), b=num(turn[day]),
                n=text(15, 46, "mo d", day + 1, ' text-anchor="middle"')))
    add("</g>")
    for day in range(DAYS - 1):                           # the count runs twice: finished, then in question
        add(text(LEFT - 4, 344, "a st n " + tick, day + 1, ' style="animation-delay:{0}s"'.format(num(arrive[day]))))
        add(text(LEFT - 4, 344, "a st n o " + tick, day + 1, ' style="animation-delay:{0}s"'.format(num(turn[day]))))
    add(text(LEFT - 4, 344, "a n " + on(arrive[-1], flips - 0.2, 0.01, 0.15), DAYS))
    add(text(LEFT - 4, 344, "a n o " + on(turn[-1], cut, 0.01, 0.3), DAYS))
    add(text(204, 308, "a w " + on(2.7, flips - 0.3), "say finished ✓"))
    add(text(204, 308, "a w " + on(flips, cut), "in question"))
    add(text(204, 336, "a b " + on(8.5, cut), "Which of the nineteen stood on that setting? Nothing says."))

    # Act three: the same day with a record. One result reads stale and the other eighteen are not built yet.
    add('<g class="a p ' + on(third, END) + '">')
    for day in range(DAYS):
        add('<g transform="translate({0} 108)"><use href="#{1}"/>{2}</g>'.format(
            LEFT + 38 * day, "td" if day else "ts", text(15, 46, "mo d", day + 1, ' text-anchor="middle"')))
    add("</g>")
    add(text(LEFT, 180, "a p b " + on(11.5, END), "Day 1. Nothing has been built on it yet."))

    # The same row, from the record. The arrows say what rests on what. The change travels back along them.
    arrow = '<path d="M{0} {1}H{2}m-6-4l6 4-6 4" fill="none" stroke="{3}" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/>'
    for (near, far, words), lit in zip(links, (13.55, 13.15)):
        add('<g class="a p ' + on(12.3, END) + '">' + arrow.format(near, y + 12, far - 3, c["mute"])
            + text((near + far) / 2.0, y + 5, "mo l", words, ' text-anchor="middle"') + "</g>")
        add('<g class="a p ' + on(lit, END) + '">' + arrow.format(near, y + 12, far - 3, c["stale"]) + "</g>")
    far, near = at(spots[2][0]), at(links[0][0])
    pulse = film.key([(0, "opacity:0;" + far), (12.85, "opacity:0;" + far), (12.95, "opacity:1;" + far),
                      (13.65, "opacity:1;" + near), (13.75, "opacity:0;" + near), (LOOP, "opacity:0;" + near)])
    add(PULSE.format(pulse, y + 12, c["stale"]))
    for (x, width, words), quiet in zip(spots, ((12.0, 13.7), (12.15, 13.3), None)):
        if quiet:
            add(chip(x, y, width, escape(words), c["mute"], c["ink"], c["card"], "a " + on(quiet[0], quiet[1])))
        add(chip(x, y, width, escape(words), c["stale"], c["stale"], c["card"], "a p " + on(quiet[1] if quiet else 12.3, END)))
    add('<g class="a p ' + on(12.6, END) + '">' + changed + "</g>")

    # The terminal. The command is typed, and what follows is what the engine printed in the saved run.
    top, typed = 236, len(said["command"]) * 7.5
    add('<g class="a p ' + on(14.0, END) + '">')
    add('<rect x="{0}" y="{1}" width="{2}" height="110" rx="10" fill="{3}" stroke="{4}"/>'.format(LEFT, top, RIGHT - LEFT, c["term"], c["edge"]))
    add("".join('<circle cx="{0}" cy="{1}" r="3.5" fill="{2}"/>'.format(LEFT + 18 + 12 * dot, top + 16, c["edge"]) for dot in range(3)))
    add(text(RIGHT - 16, top + 20, "mo d", "saved run: " + escape(said["record"]), ' text-anchor="end"'))
    add(text(LEFT + 18, top + 42, "mo c", '<tspan fill="{0}">$</tspan> {1}'.format(c["mute"], escape(said["command"]))))
    moved = "transform:translateX({0}px)".format(num(typed))
    cover = film.key([(0, "opacity:1;transform:none"),
                      (14.25, "opacity:1;transform:none;animation-timing-function:steps({0},end)".format(len(said["command"]))),
                      (15.0, "opacity:1;" + moved), (15.02, "opacity:0;" + moved), (LOOP, "opacity:0;" + moved)])
    add('<g class="a {0}"><rect x="{1}" y="{2}" width="{3}" height="18" fill="{4}"/><rect x="{1}" y="{5}" width="7" height="14" fill="{6}"/></g>'.format(
        cover, LEFT + 33, top + 29, num(typed + 14), c["term"], top + 31, c["ink"]))
    for row, line in enumerate(said["lines"]):
        answer = line.split()[0] if row == 0 else ""
        words = '<tspan class="v{0}">{0}</tspan>'.format(answer) + escape(line[len(answer):]) if answer else escape(line)
        add(text(LEFT + 18, top + 62 + 18 * row, "a p mo c " + on(15.2 + 0.3 * row, END, 0.2), words, ' xml:space="preserve"'))
    add("</g>")

    # The close: the four answers a result can get.
    x = LEFT
    for place, (word, width) in enumerate(zip(ANSWERS, (64, 62, 58, 86))):
        add(chip(x, 362, width, word, c[word], c[word], "none", "a p " + on(17.3 + 0.12 * place, END)))
        x += width + 10
    add(text(x + 8, 378, "a p w2 " + on(17.9, END), "One word, and the reason."))
    add(text(LEFT, 414, "a p b " + on(18.3, END), CLOSING))

    # The rail: one segment for each act, filling as it plays, and the clock. It shows only while the film moves.
    add('<g class="a ' + film.key([(0, "opacity:1"), (LOOP, "opacity:1")]) + '">')
    x, span = LEFT, 692 - 6 * (len(ACTS) - 1)
    for begin, finish, words in ACTS:
        width, stop = span * (finish - begin) / LOOP, min(finish, END)
        fill = film.key([(0, "transform:scaleX(0);opacity:1"), (begin, "transform:scaleX(0);opacity:1"),
                         (stop, "transform:scaleX(1);opacity:1"), (END, "transform:scaleX(1);opacity:1"),
                         (LOOP, "transform:scaleX(1);opacity:0")])
        lamp = film.key([(0, "opacity:.5"), (begin, "opacity:.5"), (begin + 0.3, "opacity:1"),
                         (stop - 0.3, "opacity:1"), (stop, "opacity:.5"), (LOOP, "opacity:.5")])
        add('<rect x="{0}" y="452" width="{1}" height="2" rx="1" fill="{2}"/>'.format(num(x), num(width), c["edge"]))
        add('<rect x="{0}" y="452" width="{1}" height="2" rx="1" fill="{2}" class="f {3}"/>'.format(num(x), num(width), c["ink"], fill))
        add(text(x, 470, "a mo l " + lamp, words))
        x += width + 6
    clock = film.key([(0, "opacity:1"), (1.0, "opacity:0"), (LOOP, "opacity:0")])
    for second in range(int(LOOP)):
        add(text(790, 457, "a st mo d " + clock, "0:{0:02d}".format(second),
                 ' text-anchor="end" style="animation-delay:{0}s"'.format(second)))
    add(text(RIGHT, 457, "mo d", "/ 0:{0:02d}".format(int(LOOP)), ' text-anchor="end"'))
    add("</g>")

    css = ["text{font-family:" + SANS + "}", ".mo{font-family:" + MONO + "}",
           ".l{font-size:10.5px;letter-spacing:.16em;fill:" + c["mute"] + "}",
           ".h{font-size:24px;font-weight:700;fill:" + c["ink"] + "}", ".i{font-style:italic}",
           ".b{font-size:14px;fill:" + c["soft"] + "}", ".w{font-size:22px;font-weight:700;fill:" + c["ink"] + "}",
           ".w2{font-size:15px;font-weight:600;fill:" + c["ink"] + "}",
           ".n{font-size:116px;font-weight:800;letter-spacing:-.02em;font-variant-numeric:tabular-nums;fill:" + c["ink"] + "}",
           ".o{fill:none;stroke:" + c["ink"] + ";stroke-width:1.6}",
           ".c{font-size:12.5px;fill:" + c["ink"] + "}", ".d{font-size:9.5px;fill:" + c["mute"] + "}",
           ".ch{font-size:11.5px}", ".q{font-size:16px;font-weight:800;fill:" + c["soft"] + "}"]
    css += [".v{0}{{fill:{1}}}".format(word, c[word]) for word in ANSWERS]
    parts = "".join(film.parts)
    if still:                                             # keep what the last frame shows and drop the rest
        css += [".a{display:none}", ".p{display:inline}"]
        parts = re.sub(r'<text[^>]*class="a (?!p )[^"]*"[^>]*>[^<]*</text>|<use[^>]*class="a [^"]*"[^>]*/>', "", parts)
        parts = re.sub(r' style="animation-delay:[^"]*"| k\d+(?=[ "])', "", parts)
    else:
        css += [".a{opacity:0;animation:" + num(LOOP) + "s linear infinite}", ".p{opacity:1}",
                ".st{animation-timing-function:step-end}",
                ".t,.f{transform-box:fill-box;animation:" + num(LOOP) + "s cubic-bezier(.3,.7,.2,1) infinite}",
                ".t{transform-origin:center}", ".f{transform-origin:0 50%;animation-timing-function:linear}"]
        css += [".{0}{{animation-name:{0}}}@keyframes {0}{{{1}}}".format(name, rule) for rule, name in film.rules.items()]
        css.append("@media (prefers-reduced-motion:reduce){*{animation:none!important}}")
    told = ("Day 19: nineteen pieces of work each say finished. Back on day 1 an AI agent changed one setting, "
            "{file}. With no record, nothing says which of the nineteen stood on it, so all nineteen are in question. "
            "The same day with ThesisAnalysisOS, asked `{command}`, the engine printed: {lines}").format(
                file=said["file"], command=said["command"], lines=" / ".join(said["lines"]))
    shapes = ('<pattern id="g" width="22" height="22" patternUnits="userSpaceOnUse"><circle cx="11" cy="11" r=".8" fill="{dot}"/></pattern>'
              '<g id="ta"><rect width="30" height="30" rx="7" fill="{tile}"/><path d="M9 15.5l4.2 4.2 8-9" fill="none" stroke="{on_tile}" '
              'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></g>'
              '<g id="tb"><rect x=".75" y=".75" width="28.5" height="28.5" rx="6.3" fill="none" stroke="{soft}" stroke-width="1.5"/>'
              '<text x="15" y="21" text-anchor="middle" class="q">?</text></g>'
              '<g id="td"><rect x=".6" y=".6" width="28.8" height="28.8" rx="6.4" fill="none" stroke="{mute}" stroke-width="1.2" stroke-dasharray="3 3" opacity=".55"/></g>'
              '<g id="ts"><rect width="30" height="30" rx="7" fill="{stale}"/>'
              '<text x="15" y="21" text-anchor="middle" class="q" style="fill:{on_stale}">!</text></g>').format(**c)
    picture = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-labelledby="t d">'
               '<title id="t">{title}</title><desc id="d">{told}</desc><style>{css}</style><defs>{shapes}</defs>'
               '<rect x=".5" y=".5" width="{iw}" height="{ih}" rx="16" fill="{card}" stroke="{edge}"/>'
               '<rect x="1" y="1" width="{gw}" height="{gh}" rx="16" fill="url(#g)"/>{parts}</svg>\n').format(
                   w=W, h=H, title=escape(TITLE), told=escape(told), css="".join(css), shapes=shapes, iw=W - 1, ih=H - 1,
                   gw=W - 2, gh=H - 2, card=c["card"], edge=c["edge"], parts=parts)
    found = problems(theme, picture)
    if still and ("animation" in picture or "@keyframes" in picture):
        found.append("a still picture has something that moves")
    if found:
        raise ValueError("the {0} picture is not fit to keep: {1}".format(theme, "; ".join(found)))
    return picture


def problems(theme, picture):
    """Why this picture should not be kept. An empty list when it is fit."""
    c = THEMES[theme]
    found = ["{0} on {1} has contrast {2:.2f}, under {3}".format(a, b, contrast(c[a], c[b]), LEGIBLE)
             for a, b in PAIRS if contrast(c[a], c[b]) < LEGIBLE]
    weight = len(picture.encode("utf-8"))
    if weight > LIMIT:
        found.append("it weighs {0} bytes, over {1}".format(weight, LIMIT))
    inside = picture.replace('xmlns="http://www.w3.org/2000/svg"', "").replace("url(#", "")
    found += ["it contains " + banned for banned in ("<script", "<image", "<foreignObject", "@import", "@font-face", "url(", "://")
              if banned in inside]
    return found


def main():
    parser = argparse.ArgumentParser(description="Draw the film at the top of README.md from the saved run of its story.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="draw both pictures again")
    mode.add_argument("--verify", action="store_true", help="fail if a saved picture is not what this draws now")
    args = parser.parse_args()
    said = heard()
    drawn = {}
    for theme in sorted(THEMES):
        drawn[PICTURES[theme]] = draw(theme, said)
        drawn[STILLS[theme]] = draw(theme, said, still=True)
    if args.write:
        for path, picture in drawn.items():
            path.write_text(picture, encoding="utf-8")
            print("wrote {0} ({1} bytes)".format(path.relative_to(REPO).as_posix(), len(picture.encode("utf-8"))))
        return 0
    drifted = [path.relative_to(REPO).as_posix() for path, picture in drawn.items()
               if not path.is_file() or path.read_text(encoding="utf-8") != picture]
    if drifted:
        print("{0} is not what the saved run draws now. Draw it again: python3 docs/story.py --write".format(" and ".join(drifted)),
              file=sys.stderr)
        return 1
    print("The film and its stills in docs/ are what the saved run draws now.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

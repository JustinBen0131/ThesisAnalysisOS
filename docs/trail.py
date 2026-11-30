#!/usr/bin/env python3
"""Close every page with the page that follows it, and check what each page cites.

    python3 docs/trail.py            say which pages would change, and write nothing
    python3 docs/trail.py --write    write the closing lines onto each page
    python3 docs/trail.py --verify   exit 1 unless every page carries the lines this script writes now
    python3 docs/trail.py --check    exit 1 and say where a page cites something that is not there

docs/trail.json holds the reading order. From it each page is told where it sits in the documentation
map and which page comes next, so no page is a dead end. The check follows every link to its file and
its heading, and every command to the file or the verb it names. tests/test_docs.py runs both, so a
moved file or a renamed verb fails the suite instead of stranding a reader.

Standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import unquote

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
CHART = HERE / "trail.json"

OPEN = "<!-- trail: written by docs/trail.py from docs/trail.json. Change the order there, not these lines. -->"
CLOSE = "<!-- /trail -->"
WRITTEN = re.compile(r"\s*<!-- trail:[^>]*-->.*?" + re.escape(CLOSE) + r"\s*\Z", re.S)

FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*(.*?)[ \t]*$")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$", re.M)
LINK = re.compile(r'\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)')
DEFINED = re.compile(r"^\[[^\]]+\]:[ \t]*<?(\S+?)>?[ \t]*$", re.M)
ATTRIBUTE = re.compile(r'\b(?:href|src|srcset)="([^"]+)"')
OUTSIDE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:|//")
COVERED = "\0"                                             # stands in for a line of code, so it is never read as prose


# ---- the order ---------------------------------------------------------------------------------------

def chart() -> dict:
    return json.loads(CHART.read_text(encoding="utf-8"))


def stops(said: dict) -> List[Tuple[str, Optional[dict]]]:
    """Every page that is closed by this script, in reading order, each with the section it sits in."""
    order: List[Tuple[str, Optional[dict]]] = [(said["front"], None)]
    for section in said["sections"]:
        order += [(page, section) for page in section["pages"]]
    return order + [(said["map"], None)]


def every_page() -> List[str]:
    """Every Markdown file of the repository: the tracked ones in a clone, the ones on disk in a download."""
    try:
        listed = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z", "*.md"], capture_output=True, text=True)
        if listed.returncode == 0 and listed.stdout:
            return sorted(name for name in listed.stdout.split("\0") if name and (REPO / name).is_file())
    except OSError:
        pass
    return sorted(path.relative_to(REPO).as_posix() for path in REPO.rglob("*.md")
                  if not {".git", ".taos", "__pycache__", "node_modules"} & set(path.relative_to(REPO).parts))


def unplaced(said: dict) -> List[str]:
    """Pages that are neither on the trail nor named as left out, and trail entries with no file."""
    on = [page for page, _ in stops(said)]
    wrong = ["%s is on the trail twice" % page for page in sorted(set(on)) if on.count(page) != 1]
    wrong += ["%s is on the trail and is not a file" % page for page in on if not (REPO / page).is_file()]
    left = tuple(said["left_as_written"])
    for page in every_page():
        named = page in left or page.startswith(tuple(name for name in left if name.endswith("/")))
        if page in on and named:
            wrong.append("%s is on the trail and also named as left out" % page)
        elif page not in on and not named:
            wrong.append("%s is not on the trail: add it to a section of docs/trail.json" % page)
    return wrong


# ---- reading a page ----------------------------------------------------------------------------------

def read(page: str) -> str:
    return (REPO / page).read_text(encoding="utf-8")


def body(text: str) -> str:
    """A page without the lines this script wrote onto it."""
    return WRITTEN.sub("", text).rstrip("\n") + "\n"


def split(text: str) -> Tuple[List[str], List[Tuple[int, str, List[str]]]]:
    """A page as its prose lines, with each line of code covered, and its code blocks as (line, language, lines)."""
    prose: List[str] = []
    blocks: List[Tuple[int, str, List[str]]] = []
    fence: Optional[str] = None
    for number, line in enumerate(text.split("\n"), 1):
        mark = FENCE.match(line)
        if fence is None and mark:
            fence = mark.group(1)
            blocks.append((number, mark.group(2), []))
            prose.append(COVERED)
        elif fence is not None:
            if mark and not mark.group(2) and mark.group(1)[0] == fence[0] and len(mark.group(1)) >= len(fence):
                fence = None
            else:
                blocks[-1][2].append(line)
            prose.append(COVERED)
        else:
            prose.append(line)
    return prose, blocks


def headings(text: str) -> List[Tuple[int, str]]:
    return [(len(found.group(1)), found.group(2)) for found in HEADING.finditer("\n".join(split(text)[0]))]


def title(page: str) -> str:
    """The name a page gives itself: its first heading."""
    first = [heading for level, heading in headings(read(page)) if level == 1]
    if not first:
        raise ValueError("%s has no first-level heading to be called by" % page)
    return first[0]


def address(heading: str) -> str:
    """The address GitHub gives a heading."""
    plain = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", re.sub(r"<[^>]+>", "", heading))
    return re.sub(r"[^\w\- ]", "", plain.strip().lower()).replace(" ", "-")


def addresses(text: str) -> Set[str]:
    """Every place in a page a link can land: its headings, and the anchors it names itself."""
    found: Set[str] = set()
    seen: Dict[str, int] = {}
    for _, heading in headings(text):
        base = address(heading)
        found.add(base if base not in seen else "%s-%d" % (base, seen[base]))
        seen[base] = seen.get(base, 0) + 1
    found.update(re.findall(r'<a\s+(?:id|name)="([^"]+)"', "\n".join(split(text)[0])))
    return found


def links(text: str) -> List[str]:
    """Every address a page points at, in its prose and in the pictures it embeds."""
    prose = re.sub(r"`[^`\n]*`", "``", "\n".join(split(text)[0]))
    found = LINK.findall(prose) + DEFINED.findall(prose)
    for value in ATTRIBUTE.findall(prose):
        found += [part.split()[0] for part in value.split(",") if part.split()]
    return found


def commands(text: str) -> List[List[str]]:
    """Every command a page shows that this repository can answer for: ./taos and python3 on one of its files."""
    prose, blocks = split(text)
    shown = [line for _, _, lines in blocks for line in lines]
    shown += re.findall(r"`([^`\n]+)`", "\n".join(prose))
    found = []
    for line in shown:
        for part in re.split(r"&&|\|\||[;|]", line):
            words = part.split()
            while words and (words[0] in ("$", "%") or re.fullmatch(r"[A-Z_][A-Z0-9_]*=\S*", words[0])):
                words = words[1:]
            if words[:1] == ["python3"]:
                index = 1
                while index < len(words) and words[index] in {"-B", "-I", "-u", "-E", "-s", "-S", "-O", "-OO"}:
                    index += 1
                words = ["python3"] + words[index:]
            if words[:1] == ["./taos"] or words[:2] == ["python3", "taos"]:
                found.append(["taos"] + words[1 + (words[0] == "python3"):])
            elif words[:1] == ["python3"] and len(words) > 1 and not words[1].startswith("-"):
                found.append(["python3", words[1]])
    return found


# ---- what a page cites, and whether it is there ------------------------------------------------------

def lands(page: str, target: str) -> Tuple[Path, str]:
    """Where a link written on a page points, and the heading it names there."""
    path, _, anchor = target.partition("#")
    path = unquote(path.split("?")[0])
    if not path:
        return REPO / page, anchor
    return Path(os.path.normpath((REPO / page).parent / path)), anchor


def the_command_line() -> argparse.ArgumentParser:
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from taos_core.cli import build_parser
    return build_parser()


def unknown(parser: argparse.ArgumentParser, words: List[str]) -> Optional[str]:
    """The first word of a command that the command line does not know, or None."""
    for word in words:
        verbs = next((action.choices for action in parser._actions
                      if isinstance(action, argparse._SubParsersAction)), None)
        if verbs is None or not re.fullmatch(r"[a-z][a-z0-9-]*", word):
            return None                                    # an option, a placeholder or a value: not a verb
        if word not in verbs:
            return word
        parser = verbs[word]
    return None


def answerable(file: str) -> bool:
    """True when python3 is shown running a file of this repository, and not one of the reader's own."""
    return (not Path(file).is_absolute() and "/" in file and not re.search(r"[<>$~*{}]", file)
            and (REPO / file.split("/")[0]).exists())


def cited(page: str, text: Optional[str] = None, parser: Optional[argparse.ArgumentParser] = None) -> List[str]:
    """What a page cites that is not there: a file, a heading or a command."""
    text = body(read(page)) if text is None else text
    wrong: List[str] = []
    known: Dict[Path, Set[str]] = {REPO / page: addresses(text)}
    for target in links(text):
        if OUTSIDE.match(target):
            continue
        where, anchor = lands(page, target)
        if REPO != where and REPO not in where.parents:
            wrong.append("%s links to %s, which is outside the repository" % (page, target))
        elif not where.exists():
            wrong.append("%s links to %s, and there is no such file" % (page, target))
        elif anchor and where.suffix == ".md":
            if where not in known:
                known[where] = addresses(where.read_text(encoding="utf-8"))
            if anchor not in known[where]:
                wrong.append("%s links to %s, and that page has no such heading" % (page, target))
    for words in commands(text):
        if words[0] == "python3":
            if answerable(words[1]) and not (REPO / words[1]).is_file():
                wrong.append("%s shows python3 %s, and there is no such file" % (page, words[1]))
        else:
            parser = parser or the_command_line()
            word = unknown(parser, words[1:])
            if word:
                wrong.append("%s shows ./taos %s, and the command line has no %r there" % (page, " ".join(words[1:4]), word))
    return wrong


def shape(page: str, text: Optional[str] = None) -> List[str]:
    """Where a page is not made the way every page here is made."""
    text = body(read(page)) if text is None else text
    prose, blocks = split(text)
    wrong: List[str] = []
    levels = [level for level, _ in headings(text)]
    first = next((line for line in prose if line.strip() and not line.lstrip().startswith("<!--")), "")
    if levels.count(1) != 1 or not first.startswith("# "):
        wrong.append("%s must open with its one first-level heading" % page)
    for before, after in zip(levels, levels[1:]):
        if after > before + 1:
            wrong.append("%s steps from a level %d heading straight to level %d" % (page, before, after))
    for number, language, _ in blocks:
        if not language:
            wrong.append("%s line %d opens a code block without naming its language" % (page, number))
        elif language.split()[0] in ("bash", "shell", "console", "zsh"):
            wrong.append("%s line %d names a shell block %s, and every page here says sh" % (page, number, language.split()[0]))
    for number, line in enumerate(prose, 1):
        if line != line.rstrip():
            wrong.append("%s line %d ends in spaces" % (page, number))
        if "\t" in line:
            wrong.append("%s line %d holds a tab" % (page, number))
        for picture in re.findall(r"<img\b[^>]*>", line):
            if not re.search(r'\balt="[^"]', picture):
                wrong.append("%s line %d shows a picture with no description" % (page, number))
        if re.search(r"!\[\s*\]\(", line):
            wrong.append("%s line %d shows a picture with no description" % (page, number))
    if re.search(r"\n\n\n", "\n".join(prose).rstrip("\n")):
        wrong.append("%s leaves two blank lines in a row" % page)
    return wrong


# ---- the closing lines -------------------------------------------------------------------------------

def link(name: str, here: str, there: str, anchor: str = "") -> str:
    path = os.path.relpath(REPO / there, (REPO / here).parent).replace(os.sep, "/")
    return "[%s](%s%s)" % (name.replace("[", "\\[").replace("]", "\\]"), path, "#" + anchor if anchor else "")


def closing(page: str, said: dict) -> str:
    """The lines that close a page: the page that follows it, and where it sits."""
    order = stops(said)
    place = [name for name, _ in order].index(page)
    section = order[place][1]
    front, guide = said["front"], said["map"]
    if page == guide:
        lines = ["<sub>Every page of this repository closes with the page that follows it. The order is in "
                 + link("`docs/trail.json`", page, "docs/trail.json") + ", and the "
                 + link("self-test suite", page, "tests/test_docs.py")
                 + " fails when a page cites a file, a heading or a command that is not there. "
                 + link("Front page", page, front) + "</sub>"]
    else:
        after = order[place + 1][0]
        lines = ["**Next** · " + link("Documentation map" if after == guide else title(after), page, after), ""]
        where = []
        if section is not None:
            where.append("Page %d of %d in %s" % (section["pages"].index(page) + 1, len(section["pages"]),
                                                  link(section["name"], page, guide, address(section["name"]))))
        if after != guide:
            where.append(link("Documentation map", page, guide))
        if page != front:
            where.append(link("Front page", page, front))
        lines.append("<sub>" + " · ".join(where) + "</sub>")
    return "\n".join([OPEN, "", "---", ""] + lines + [CLOSE])


def closed(page: str, said: dict, text: Optional[str] = None) -> str:
    """A page as it should stand: its own text, then the closing lines."""
    return body(read(page) if text is None else text) + "\n" + closing(page, said) + "\n"


def stale(said: dict) -> List[str]:
    """Pages whose closing lines are not the ones this script writes now."""
    return [page for page, _ in stops(said) if read(page) != closed(page, said)]


def missing_sections(said: dict) -> List[str]:
    """Sections the trail names that the documentation map has no heading for."""
    there = addresses(read(said["map"]))
    return ["%s has no heading for the section %r" % (said["map"], section["name"])
            for section in said["sections"] if address(section["name"]) not in there]


# ---- the command line --------------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--write", action="store_true", help="write the closing lines onto each page")
    parser.add_argument("--verify", action="store_true", help="fail unless every page carries what this script writes now")
    parser.add_argument("--check", action="store_true", help="fail when a page cites something that is not there")
    said_to = parser.parse_args(argv)
    said = chart()
    wrong = unplaced(said) + missing_sections(said)
    if said_to.check:
        verbs = the_command_line()
        for page in every_page():
            if page not in said["links_point_elsewhere"]:
                wrong += cited(page, parser=verbs)
        for page, _ in stops(said):
            wrong += shape(page)
    if wrong:
        print("\n".join(wrong))
        return 1
    behind = stale(said)
    if said_to.write:
        for page in behind:
            (REPO / page).write_text(closed(page, said), encoding="utf-8")
            print("closed %s" % page)
        print("Every page closes with the page that follows it." if not behind else "%d pages written." % len(behind))
        return 0
    if behind:
        print("\n".join("%s does not close with the lines docs/trail.py writes now" % page for page in behind))
        print("Run: python3 docs/trail.py --write")
        return 1 if said_to.verify else 0
    print("Every page closes with the page that follows it, and what the pages cite is there."
          if said_to.check else "Every page closes with the page that follows it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

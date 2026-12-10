#!/usr/bin/env python3
"""Narration of the book's chapters.

A chapter's readable text is read aloud as one audio file named by the hash
of that text, so audio rendered from other text never stands in for it.

Each unit, a heading, paragraph or list item, is read on its own, so an
edit re-reads only its paragraph. nix/tts.nix runs

    python3 tts.py units PAGE > UNITS

on a page of the built book to print the units as JSON, reads each unit to a
FLAC file with contrib/speak.py, then runs

    python3 tts.py join UNITS OUT FLAC...

to join them into OUT/<name>.mp3, with the timings of each section and unit
in OUT/<name>.json.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import unicodedata
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

# What words() leaves in place of an inline or symbol it drops, so that the
# space such an inline leaves before punctuation can be removed.
DROPPED = "\0"
# A run of inlines words() drops, with the spaces around them.
GAP = re.compile(f"[ {DROPPED}]*{DROPPED}[ {DROPPED}]*")
# Symbols read as a word.
SAID = {"°": "degrees", "©": "copyright", "®": "registered", "™": "trademark", "∈": "in",
        "÷": "divided by", "⇒": "implies"}
# Symbols left to Kokoro, which reads each of them right, as misaki turns
# them into phonemes: "≤" as "less or equal to", "$5" as "five dollars". Any
# other symbol, of any Unicode category S, is not read.
KOKORO_READS = set("+=←→≤≥≠≈≡±×−∞√$£€")
# Characters that join or style the symbol they follow: variation selectors,
# the zero-width joiner of emoji sequences and skin tone modifiers.
SYMBOL_JOINERS = "\ufe0e\ufe0f\u200d" + "".join(map(chr, range(0x1F3FB, 0x1F400)))

VOID = {"br", "img", "hr", "input", "meta", "link", "source", "wbr", "col", "area", "base", "embed",
        "param", "track"}
# The start tags that close an open paragraph, as in HTML, since a paragraph
# holds no block, unless one of P_SCOPE is open inside the paragraph.
CLOSES_P = {"address", "article", "aside", "blockquote", "details", "dialog", "div", "dl", "fieldset",
            "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header",
            "hgroup", "hr", "main", "menu", "nav", "ol", "p", "pre", "search", "section", "summary",
            "table", "ul"}
P_SCOPE = {"applet", "button", "caption", "html", "marquee", "object", "table", "td", "template", "th"}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
# The items of lists, read with a full stop at their end.
ITEMS = {"li", "dt", "dd"}
# Kokoro reads a lone "a" as the article unless told how to say the letter.
# math-speech marks the letter, as `[a](/ˈA/)`, for each identifier "a" or "A".
SAID_A = re.compile(r"\[([aA])\]\(/ˈA/\)")

# The endings a unit needs no full stop after, before any closing quotes or
# brackets. misaki, which turns text into phonemes for Kokoro, voices each of
# them (misaki.en.PUNCTS) and drops punctuation outside that set, so a unit
# ending in such punctuation, as in "‽", still gets a full stop.
ENDS = ".!?:…"
# Elements whose content is never read.
SKIPPED = {"table", "pre", "svg", "script", "style"}
# Elements inside a paragraph or item whose content is read in units of its
# own, or not at all.
BLOCKS = {"ul", "ol", "dl", "blockquote", "div", "img"} | SKIPPED


def name(units):
    """Return the audio file name of a chapter's units, without extension.

    The name changes when the narrated text or its sections change.
    """
    parts = [[unit["level"], unit["title"], unit["text"]] for unit in units]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:16]


class Node:
    """An element of a page, with the offsets of its start tag in the page:
    `start` is that of its `<` and `end` is just past its `>`. `end_tag` is
    the offsets of its end tag likewise, or None if it has none."""

    def __init__(self, tag, attrs, start, end, parent):
        self.tag, self.attrs, self.start, self.end, self.parent = tag, attrs, start, end, parent
        self.children = []
        self.end_tag = None

    def classes(self):
        return (self.attrs.get("class") or "").split()


class Run(Node):
    """The text of a unit between blocks inside it that hold units, as a
    list item's text after a heading in it, read as a unit of its own.
    narration.py puts a `<span>` around it, from `start` to `stop`."""

    def __init__(self, parent, children, start, stop):
        super().__init__("span", {}, start, start, parent)
        self.children, self.stop = children, stop


class Unread(Exception):
    """Text under `<main>` that no unit reads, as raw HTML may hold."""


class Tree(HTMLParser):
    """Build the elements of a page, tolerating raw HTML that mdbook passes
    through unclosed: an end tag closes the nearest open element with its
    tag, and is ignored if none is open. A block's start tag closes an open
    paragraph, as in a browser."""

    def __init__(self, page):
        super().__init__(convert_charrefs=True)
        # HTMLParser counts lines by "\n" alone.
        self.lines = [0]
        for line in page.split("\n"):
            self.lines.append(self.lines[-1] + len(line) + 1)
        self.page = page
        self.root = Node("", {}, 0, 0, None)
        self.open = [self.root]
        self.feed(page)
        self.close()

    def position(self):
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def add(self, tag, attrs):
        if tag in CLOSES_P:
            for i in range(len(self.open) - 1, 0, -1):
                if self.open[i].tag in P_SCOPE:
                    break
                if self.open[i].tag == "p":
                    del self.open[i:]
                    break
        start = self.position()
        node = Node(tag, dict(attrs), start, start + len(self.get_starttag_text()), self.open[-1])
        self.open[-1].children.append(node)
        return node

    def handle_starttag(self, tag, attrs):
        node = self.add(tag, attrs)
        if tag not in VOID:
            self.open.append(node)

    def handle_startendtag(self, tag, attrs):
        self.add(tag, attrs)

    def handle_endtag(self, tag):
        for i in range(len(self.open) - 1, 0, -1):
            if self.open[i].tag == tag:
                start = self.position()
                self.open[i].end_tag = (start, self.page.index(">", start) + 1)
                del self.open[i:]
                return

    def handle_data(self, data):
        self.open[-1].children.append(data)


def first(node, match):
    """Return the first element under node that matches, or None."""
    for child in node.children:
        if isinstance(child, Node):
            if match(child):
                return child
            if found := first(child, match):
                return found
    return None


def parse(page):
    """Return the page's `<main>` element, or None if it has none."""
    return first(Tree(page).root, lambda node: node.tag == "main")


def is_unit(node):
    """Return whether node is read as a unit: a heading, a paragraph, a
    defined term, or a list item or definition that has no paragraph."""
    return node.tag in HEADINGS or node.tag in ("p", "dt") or (
        node.tag in ("li", "dd") and not any(isinstance(c, Node) and c.tag == "p" for c in node.children))


def elements(main):
    """Return the elements that are read, by is_unit(), in the order they
    are read: each where its own text starts. The text of a unit around
    blocks inside it that hold units, as a list item's text before and after
    a heading in it, is read in Runs between them.

    words() leaves each of them out of the text of any other, so that each
    text is read in one unit at most.
    """
    out = []

    def walk(children):
        for child in children:
            if not isinstance(child, Node):
                continue
            if never_read(child):
                continue
            if not is_unit(child):
                walk(child.children)
                continue
            parts = split(child)
            if sum(map(read, parts)) > 1 and (pieces := runs(child, parts)):
                for piece in pieces:
                    if isinstance(piece, Run):
                        out.append(piece)
                        walk(piece.children)
                    else:
                        walk([piece])
                continue
            placed = False
            for part in parts:
                if isinstance(part, Node):
                    walk([part])
                    continue
                if not placed and read(part):
                    out.append(child)
                    placed = True
                walk(part)
            if not placed:
                out.append(child)

    walk(main.children)
    return out


def split(node):
    """Return the children of node as lists of what is between the blocks
    inside it that hold units, and those blocks, in order."""
    parts = [[]]
    for child in node.children:
        if isinstance(child, Node) and (is_unit(child) or child.tag in BLOCKS and holds(child)):
            parts += [child, []]
        else:
            parts[-1].append(child)
    return parts


def holds(node):
    """Return whether a unit is inside node, outside what is never read."""
    return any(isinstance(c, Node) and not never_read(c) and (is_unit(c) or holds(c)) for c in node.children)


def read(part):
    """Return whether a part from split() has text to read: an element, or
    more than spaces."""
    return isinstance(part, list) and any(isinstance(c, Node) or c.strip() for c in part)


def runs(node, parts):
    """Return the parts from split() of node with each list that has text as
    a Run, or None if an offset is unknown, as of raw HTML left unclosed."""
    out = []
    for i, part in enumerate(parts):
        if isinstance(part, Node):
            out.append(part)
        elif read(part):
            before = parts[i - 1] if i else None
            after = parts[i + 1] if i + 1 < len(parts) else None
            start = node.end if before is None else before.end_tag and before.end_tag[1]
            stop = node.end_tag and node.end_tag[0] if after is None else after.start
            if start is None or stop is None:
                return None
            out.append(Run(node, part, start, stop))
    return out


def text(node):
    """Return all the text under node."""
    return "".join(c if isinstance(c, str) else text(c) for c in node.children)


def unread(data):
    """Return data with each symbol, of any Unicode category S, that is in
    SAID as its word, those of KOKORO_READS as they are, and each run of the
    others as DROPPED.

    Kokoro reads some symbols by their Unicode names, which suits a few, as °
    for "degrees", but not emoji, as 🤖 for "robot face", and drops others, as
    ∈, so each symbol it reads is chosen here.
    """
    out = []
    symbol = said = False
    for c in data:
        if unicodedata.category(c).startswith("S") and c not in KOKORO_READS:
            if c in SAID:
                out.append(f" {SAID[c]}")
            elif not out or out[-1] != DROPPED:
                out.append(DROPPED)
            symbol, said = True, c in SAID
        elif not (c in SYMBOL_JOINERS and symbol):
            # A word follows a symbol's word after a space, punctuation
            # right after it.
            if said and c.isalnum():
                out.append(" ")
            out.append(c)
            symbol = said = False
    return "".join(out)


def words(node, say):
    """Return the text of node, with each formula as `say` reads its TeX,
    without nested units or blocks, images, footnote references, symbols such
    as emoji, formulas that have no TeX, struck-out text, or a link whose text
    is its own URL, and without the space they leave before closing
    punctuation or the punctuation they leave at the start. A `<br>` is a
    space.
    """
    out = " ".join(spans(node, say).split())

    def gap(match):
        after = out[match.end():match.end() + 1]
        if match.start() == 0 or not after or closing(after):
            return ""
        return " " if " " in match[0] else ""

    leading = out.startswith(DROPPED)
    out = GAP.sub(gap, out)
    while leading and out and (out[0] == " " or closing(out[0])):
        out = out[1:]
    return out


def closing(c):
    """Return whether c is punctuation written with no space before it: a
    closing quote or bracket, or a mark that ends a clause or a sentence."""
    return unicodedata.category(c) in ("Pe", "Pf") or c in ".,;:!?…"


def spans(node, say):
    """Return the text of node for words(), with DROPPED in place of each
    inline it drops."""
    out = []
    for child in node.children:
        if isinstance(child, str):
            # misaki, which turns text into phonemes for Kokoro, reads
            # [x](/y/) as x said as y; the page's text never means that.
            out.append(unread(child).replace("](", "] ("))
            continue
        if child.tag == "br":
            out.append(" ")
        elif "katex-src" in child.classes():
            # The reading keeps a formula's text, as of \text, as the page
            # shows it, which is read as the page's other text is.
            out.append(unread(say(child.attrs.get("value") or "")))
        elif apart(child):
            # A block, unlike an inline, is between words.
            out.append(f" {DROPPED} ")
        elif dropped(child):
            out.append(DROPPED)
        else:
            out.append(spans(child, say))
    return "".join(out)


def apart(node):
    """Return whether node is read apart from the text around it, or not at
    all: a block, a unit or a footnote."""
    return node.tag in BLOCKS or is_unit(node) or "footnote-definition" in node.classes()


def dropped(node):
    """Return whether node is an inline that is never read: a footnote
    reference, a formula as KaTeX draws it, struck-out text, as of ~~x~~,
    which is shown as no longer said, or a link whose text is its own URL."""
    href = node.attrs.get("href") or ""
    return ("footnote-reference" in node.classes() or "katex" in node.classes() or node.tag == "del"
            or (node.tag == "a" and text(node) in (href, unquote(href)) and absolute(href)))


def never_read(node):
    """Return whether nothing under node is read: it is SKIPPED, a footnote,
    or an inline dropped() names."""
    return node.tag in SKIPPED or "footnote-definition" in node.classes() or dropped(node)


def unread_text(main, reads):
    """Return the text under main that none of the elements `reads` reads,
    outside what never_read() names. A Run reads the text of its element."""
    reached = set()

    def reach(node):
        reached.add(id(node))
        for child in node.children:
            # A formula reads its TeX in place of its elements.
            if isinstance(child, Node) and not apart(child) and not never_read(child) and \
                    "katex-src" not in child.classes():
                reach(child)

    for node in reads:
        reach(node.parent if isinstance(node, Run) else node)
    out = []

    def walk(node):
        for child in node.children:
            if isinstance(child, str):
                if child.strip() and id(node) not in reached:
                    out.append(" ".join(child.split()))
            elif not never_read(child):
                walk(child)

    walk(main)
    return out


def absolute(url):
    """Return whether url is absolute: it has a scheme and a host."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return bool(parts.scheme and parts.netloc)


def full_stop(unit):
    """Return unit ending in a full stop, unless it ends in one of ENDS
    before any closing quotes or brackets."""
    end = len(unit)
    while end and (unicodedata.category(unit[end - 1]) in ("Pe", "Pf") or unit[end - 1] in "\"'"):
        end -= 1
    return unit if end and unit[end - 1] in ENDS else unit + "."


def stops(node):
    """Return whether node ends in a full stop, so that Kokoro pauses after
    it: a heading, a list item, a defined term or its definition, an
    alert's title, or a paragraph in an item or a definition."""
    if node.tag in HEADINGS or node.tag in ITEMS or "blockquote-tag-title" in node.classes():
        return True
    parent = node.parent
    while parent is not None:
        if parent.tag in ITEMS:
            return True
        parent = parent.parent
    return False


def readings(node):
    """Return the readings that the first `div` with `data-readings` under
    node carries, as contrib/book.py writes them, or {} if there is none."""
    div = first(node, lambda child: child.tag == "div" and "data-readings" in child.attrs)
    return json.loads(div.attrs["data-readings"]) if div else {}


def units(page):
    """Return the headings, list items and paragraphs of the page's `<main>`
    as plain text, formulas read as words, each with its heading level, 0 if
    it is not a heading, a heading's title, and the index in elements() of
    the element it reads. Formulas read as the chapter's readings declare.
    It fails on text that no unit reads, as raw HTML may hold.
    """
    main = parse(page)
    if main is None:
        return []
    reads = elements(main)
    if lost := unread_text(main, reads):
        raise Unread(f"text no unit reads: {lost[0]!r}")
    # The formulas that are read, gathered by reading each as nothing, so that
    # those the narration leaves out, as in tables or footnotes, are never
    # parsed.
    found = {}
    for node in reads:
        words(node, lambda tex: found.setdefault(tex, ""))
    speech = spoken(list(found), readings(main))
    out = []
    for index, node in enumerate(reads):
        wording = words(node, speech.get)
        # A unit without letters or digits has nothing for Kokoro to read.
        if any(c.isalnum() for c in wording):
            level = int(node.tag[1]) if node.tag in HEADINGS else 0
            unit = full_stop(wording) if stops(node) else wording
            # A heading's title is its text without the full stop added above.
            out.append({"level": level, "title": SAID_A.sub(r"\1", wording) if level else "",
                        "text": unit, "element": index})
    return out


def spoken(tex, readings=None):
    """Return the English reading of each formula, by its TeX, with the
    readings of standard commands that its chapter declares.

    One run of math-speech, from contrib/math-speech, reads them all. It
    returns the punctuation that ends a formula separately, which is read
    after it, as the sentence's. It runs when there are readings and no
    formulas, so that it checks the readings.
    """
    if not tex and not readings:
        return {}
    env = {**os.environ, "READINGS": json.dumps(readings)} if readings else None
    out = subprocess.run(["math-speech"], input=json.dumps(tex), env=env,
                         stdout=subprocess.PIPE, text=True, check=True).stdout
    # A formula of punctuation alone reads as nothing, which words() drops with
    # the space before it.
    return {t: (r["speech"] or DROPPED) + r["after"] for t, r in zip(tex, json.loads(out), strict=True)}


def timings(units, durations):
    """Return the chapter's sections, cut before each heading, with the start
    and end in seconds of each and of its units, the heading first.

    A unit's id is its index in the chapter.
    """
    cut, at = [], 0
    for i, (unit, seconds) in enumerate(zip(units, durations, strict=True)):
        start, end = round(at, 2), round(at + seconds, 2)
        at += seconds
        if unit["level"] or not cut:
            cut.append({"title": unit["title"], "level": unit["level"], "start": start,
                        "end": end, "paragraphs": []})
        cut[-1]["end"] = end
        cut[-1]["paragraphs"].append({"id": i, "start": start, "end": end})
    return cut


def join(units_path, out_dir, parts, duration=None):
    """Join the units' FLAC files into OUT_DIR/<name>.mp3 and .json.

    The JSON comes last, as it marks the audio done.
    """
    if duration is None:
        import soundfile

        def duration(path):
            return soundfile.info(path).duration

    chapter = json.loads(Path(units_path).read_text())
    if len(chapter) != len(parts):
        raise ValueError(f"{len(chapter)} units but {len(parts)} FLAC files")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if not parts:
        return
    stem = out_dir / name(chapter)
    inputs = [arg for p in parts for arg in ("-i", str(p))]
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs,
                    "-filter_complex", f"concat=n={len(parts)}:v=0:a=1",
                    "-ac", "1", "-b:a", "64k", str(stem.with_suffix(".mp3"))], check=True)
    stem.with_suffix(".json").write_text(
        json.dumps(timings(chapter, [duration(p) for p in parts])))


def main():
    command, args = sys.argv[1] if len(sys.argv) > 1 else None, sys.argv[2:]
    if command == "units" and len(args) == 1:
        with open(args[0], encoding="utf-8", newline="") as f:
            page = f.read()
        try:
            print(json.dumps(units(page)))
        except subprocess.CalledProcessError:
            # math-speech has printed why.
            sys.exit(f"{args[0]}: math-speech failed")
        except Unread as e:
            sys.exit(f"{args[0]}: {e}")
    elif command == "join" and len(args) >= 2:
        join(args[0], args[1], args[2:])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()

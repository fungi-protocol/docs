#!/usr/bin/env python3
"""Assemble the mdbook source from README.md and the docs/ bundle.

docs/index.md, the bundle's OKF index, states the chapter order: its
headings become the parts of SUMMARY.md and its entries the chapters,
without their descriptions, so an entry must name a chapter, by a path
relative to docs/, and every chapter must have an entry. The README is
the introduction, and the index, with its descriptions, is the contents
page. Frontmatter is checked and then dropped, as mdbook would render it
as text. The bundle's other files are copied as they are. notation.json
gives mdbook-katex the displays of the book's own commands, in
src/macros.txt.

    python3 book.py ROOT

With --pages, it writes nothing and prints, as JSON, the pages mdbook
renders from the introduction and the chapters.
"""
import argparse
import html
import json
import posixpath
import re
import shutil
from datetime import datetime
from pathlib import Path

import yaml

FRONTMATTER = re.compile(r"\A---\n(.*?)\n---[ \t]*(?:\n+|\Z)", re.DOTALL)
ENTRY = re.compile(r"\* \[([^\]]+)\]\(([^)\s]+)\)(?: - .*)?")
DOCS = "docs"
# As set in book.toml.
SRC = "src"
CONTENTS = "contents.md"
# Declares the book's own TeX commands, each with a display and a reading.
NOTATION = "notation.json"
# As set in book.toml, for mdbook-katex.
MACROS = "macros.txt"
COMMAND = re.compile(r"[A-Za-z]+")
# A chapter may read a command given as a symbol, `\|` included.
READABLE = re.compile(r"[A-Za-z]+|\|")
GENERATED = ("README.md", "SUMMARY.md", CONTENTS)
STATUSES = ("draft", "stable", "deprecated")
RESERVED = ("index.md", "log.md")


def strip_frontmatter(text):
    return FRONTMATTER.sub("", text, count=1)


def frontmatter(text):
    m = FRONTMATTER.match(text)
    fields = yaml.safe_load(m.group(1)) if m else None
    return fields if isinstance(fields, dict) else {}


def check(name, text):
    """A page must have a type and a status, and a draft the instant from
    which it is stale, where OKF makes both optional. Whether that instant
    has passed is not checked, so that a build does not depend on when it
    runs. A chapter may give, in `readings`, the reading of each standard
    command it uses as a symbol, as TeX without arguments."""
    try:
        fields = frontmatter(text)
    except (yaml.YAMLError, ValueError) as e:
        raise ValueError(f"{name}: {e}") from e
    if not fields.get("type"):
        raise ValueError(f"{name}: no type")
    status = fields.get("status")
    if status not in STATUSES:
        raise ValueError(f"{name}: status {status!r} is not one of {STATUSES}")
    if status == "draft":
        stale_after = fields.get("stale_after")
        if isinstance(stale_after, str):
            try:
                stale_after = datetime.fromisoformat(stale_after)
            except ValueError:
                stale_after = None
        if not isinstance(stale_after, datetime) or stale_after.tzinfo is None:
            raise ValueError(
                f"{name}: a draft needs stale_after, an ISO 8601 instant with an offset"
            )
    if "readings" in fields:
        check_readings(name, fields["readings"])


def check_readings(name, readings):
    if not isinstance(readings, dict):
        raise ValueError(f"{name}: readings must map commands to readings")
    for command, reading in readings.items():
        if not isinstance(command, str) or not READABLE.fullmatch(command):
            raise ValueError(f"{name}: readings: {command}: not a command name")
        if not isinstance(reading, str):
            raise ValueError(f"{name}: readings: {command}: needs a reading")


def embed_readings(text):
    """The chapter's text, after its frontmatter, led by a hidden element
    that carries its `readings`, if any, so that the rendered page does."""
    readings = frontmatter(text).get("readings")
    body = strip_frontmatter(text)
    if not readings:
        return body
    # mdbook-katex would read a `$` in the attribute as math.
    data = html.escape(json.dumps(readings, sort_keys=True)).replace("$", "&#36;")
    return f'<div hidden data-readings="{data}"></div>\n\n{body}'


def summary(index, pages):
    """SUMMARY.md from an OKF index: `# Part` headings and
    `* [Title](file.md) - description` entries, naming each of `pages`,
    the paths in docs/ of the pages the book is given."""
    out = ["# Summary", "", "[Introduction](README.md)", f"[Contents]({CONTENTS})"]
    listed = set()
    for line in strip_frontmatter(index).splitlines():
        if line.startswith("# "):
            out += ["", line, ""]
        elif m := ENTRY.fullmatch(line):
            chapter = posixpath.normpath(m.group(2))
            if chapter not in pages:
                raise ValueError(f"index entry is not a chapter: {line!r}")
            if chapter in listed:
                raise ValueError(f"index entry repeats a chapter: {line!r}")
            listed.add(chapter)
            out.append(f"- [{m.group(1)}]({chapter})")
        elif line.strip():
            raise ValueError(f"unexpected line in index: {line!r}")
    if unlisted := sorted(set(pages) - listed):
        raise ValueError(f"not in the index: {', '.join(unlisted)}")
    return "\n".join(out) + "\n"


def contents(index):
    """The contents page: the index with its descriptions, its parts one
    heading level down."""
    body = re.sub(r"^# ", "## ", strip_frontmatter(index), flags=re.MULTILINE)
    return "# Contents\n\n" + body


def chapters(docs):
    """The chapters, by their paths in docs/, with their text: every page
    but the reserved ones and docs/README.md, each checked, none named
    like a page book.py generates and no two rendering one page."""
    pages = {}
    for page in sorted(docs.rglob("*.md")):
        if page.name not in RESERVED:
            name = page.relative_to(docs).as_posix()
            pages[name] = page.read_text()
            check(name, pages[name])
    # docs/README.md directs readers of the repository to the book; as a
    # chapter it would overwrite the introduction.
    pages.pop("README.md", None)
    # Compared without case, as a case-insensitive filesystem would let a
    # chapter named like a generated page replace it.
    reserved = {name.casefold() for name in GENERATED}
    if clash := sorted(name for name in pages if name.casefold() in reserved):
        raise ValueError(f"generated by book.py: {', '.join(clash)}")
    # A README renders as index.html in any case, so two in one directory
    # would be one page.
    rendering = {}
    for name in pages:
        rendering.setdefault(rendered(name), []).append(name)
    if twice := [(page, names) for page, names in rendering.items() if len(names) > 1]:
        raise ValueError("; ".join(f"{', '.join(names)}: all render {page}" for page, names in twice))
    return pages


def rendered(chapter):
    """The page mdbook renders from a chapter: a README, in any case, is the
    index.html of its directory."""
    directory, name = posixpath.split(chapter)
    stem = "index" if name.casefold() == "readme.md" else name.removesuffix(".md")
    return posixpath.join(directory, stem + ".html")


def pages(root):
    """The pages mdbook renders from the introduction and the chapters."""
    return ["index.html"] + sorted(rendered(name) for name in chapters(root / DOCS))


def katex_macros(notation):
    """The displays of the commands in `notation`, as mdbook-katex reads
    them: a line `\\name:display` each, sorted by name."""
    if not isinstance(notation, dict):
        raise ValueError("notation.json must map command names to entries")
    lines = []
    for name, entry in sorted(notation.items()):
        if not COMMAND.fullmatch(name):
            raise ValueError(f"{name}: not a command name")
        fields = ("display", "reading")
        if not isinstance(entry, dict) or not all(isinstance(entry.get(k), str) for k in fields):
            raise ValueError(f"{name}: needs a display and a reading")
        # mdbook-katex reads one command per line.
        if any(c in entry[k] for k in fields for c in "\r\n"):
            raise ValueError(f"{name}: needs a display and a reading on one line")
        lines.append(f"\\{name}:{entry['display']}\n")
    return "".join(lines)


def assemble(root):
    docs, out = root / DOCS, root / SRC
    index = (docs / "index.md").read_text()
    pages = chapters(docs)
    notation = root / NOTATION
    generated = {
        MACROS: katex_macros(json.loads(notation.read_text()) if notation.exists() else {}),
        "README.md": re.sub(r"(?<=\]\()docs/", "", (root / "README.md").read_text()),
        "SUMMARY.md": summary(index, pages),
        CONTENTS: contents(index),
    }
    # mdbook serve watches src/ itself and skips what the root .gitignore
    # matches, so src/ is emptied rather than replaced, and ignores itself
    # before anything else is written to it.
    out.mkdir(exist_ok=True)
    (out / ".gitignore").write_text("*\n")
    for child in out.iterdir():
        if child.name == ".gitignore":
            continue
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()
    shutil.copytree(
        docs,
        out,
        ignore=shutil.ignore_patterns("*.md", ".gitignore"),
        dirs_exist_ok=True,
    )
    for name, text in generated.items():
        (out / name).write_text(text)
    for name, text in pages.items():
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_text(embed_readings(text))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--pages", action="store_true", help="print the pages, as JSON")
    p.add_argument("root", type=Path)
    args = p.parse_args(argv)
    if args.pages:
        print(json.dumps(pages(args.root)))
    else:
        assemble(args.root)


if __name__ == "__main__":
    main()

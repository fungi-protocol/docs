---
type: Readme
status: stable
description: The mdbook these chapters form, its introduction and its table of contents.
---

This directory holds the chapters of an mdbook published at
<https://fungi-protocol.github.io/docs/>. Its introduction is
[../README.md](../README.md), the repository's entry point, and its table of
contents is [index.md](index.md).

To preview the book, build its source from these chapters and serve it from
the development shell, at the root of the repository:

```sh
nix develop
python3 contrib/book.py .
mdbook serve
```

mdbook watches `src/`, so rerun `book.py` after editing a chapter.

## Notation

A command of the book's own notation is defined once in
[../notation.json](../notation.json), with its display and its reading, e.g.
`"covers": {"display": "\\mathrel{\\sqsubseteq_{#1}}", "reading": "\\mathrel{\\text{covers within}\\ #1}"}`.
A display takes its arguments as `#1` to `#n`, and its reading uses each of
them. `nix flake check` checks every entry, in the check `notation`.
Give such notation its own command rather than reusing a standard one, so
each chapter's symbols keep their meaning. Rerun `book.py` after editing it.

A chapter can give a standard symbol its reading for that chapter in its
front matter, e.g. `readings: {oplus: '\mathbin{\text{xor}}'}`. `notation.json`
is for the commands the book defines.

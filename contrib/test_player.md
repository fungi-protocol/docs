---
type: test
status: stable
readings: {oplus: '\mathbin{\text{xor}}'}
---

# Player test

A chapter for contrib/test_player.py, which the published book leaves out. It
has each construct the narration reads, so that the player's tests find every
unit of it on the page.

## Math

A fee of $f$ per input, with $n$ inputs, costs $n f$ in all.

$x + y$ starts this paragraph, before any of its words.

The narration reads $x \oplus y$ with the word this chapter declares for
the symbol.

$$
n = 3f + 1
$$

The bound above holds for every $f$ at least zero, and for no other.

Escaped punctuation reads as written: $\{0, 1\}$, $50\%$ of $\#S$, and $s \| t$.

## Punctuation

"Double quotes" and 'single quotes' turn curly -- as do dashes --- and the
reader's apostrophes.

It's the same text the narration reads, with or without them.

🤖 A paragraph marked as model output, which the narration reads without the mark.

## Lists

- A first item.
- A second item, with a nested list:
  - a nested item;
  - another nested item.
- A third item, with `inline code` in it.

1. A loose item.

   Its second paragraph, inside the same item.

2. Another loose item.

<ul><li><h4>A heading in an item</h4>The item's text, read after the heading.</li></ul>

Term
: A definition of the term.

## Notes

> [!NOTE]
> An alert, whose title the narration reads before its body.

A claim with a footnote, whose mark the narration skips.[^source]

<table><tr><td>

Example.

</td></tr></table>

The paragraph above is in an HTML table, which the narration leaves out,
like every table.

Example.

See <https://example.com>, a link the narration leaves out as it shows its
address.

See [`https://example.com`](https://example.com), an address in code that
the narration leaves out too.

This chapter is [test_player.md](test_player.md), a path the page shows and
the narration reads, as mdbook rewrites the link's address.

A line<br>break, which the narration reads as a space.

[^source]: The footnote, which the narration does not read.

## Fees of `$5` and `$10`

A heading with amounts in code, which the page shows as code and the
narration reads, not as math.

https://example.com/ is a bare address, which the page shows as text and
the narration reads, as it does https://example.com/docs

A node at http://localhost:8332/ answers, an address shown as text, which
the narration reads, like one in code: `curl https://example.com/api`

## Length

A paragraph long enough to read for a few seconds, so that the page has
somewhere to scroll.

Another paragraph long enough to read for a few seconds, below the one
before it.

A third paragraph long enough to read for a few seconds, which ends the
chapter's text.

A last short paragraph.

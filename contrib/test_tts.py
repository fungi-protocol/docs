import html
import json
from functools import reduce
import os
import re
import subprocess

import pytest
from hypothesis import given, settings, strategies as st

import book
import tts


def page(body):
    return f"<!DOCTYPE html><html><body><nav>Skip me</nav><main>\n{body}\n</main></body></html>"


def text(body):
    return "\n".join(u["text"] for u in tts.units(page(body)))


def katex(tex, display=False):
    """A formula as mdbook-katex writes it with MathML and its source. The
    annotation holds the TeX as markdown leaves it, without the backslash
    before punctuation."""
    parsed = re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", tex)
    math = (f'<span class="katex"><span class="katex-mathml"><math xmlns="http://www.w3.org/1998/Math/MathML">'
            f'<semantics><mrow></mrow><annotation encoding="application/x-tex">{html.escape(parsed)}</annotation>'
            f'</semantics></math></span><span class="katex-html" aria-hidden="true">drawn</span></span>')
    math = f'<span class="katex-display">{math}</span>' if display else math
    return f'<data class="katex-src" value="{html.escape(tex)}">{math}</data>'


def test_headings_paragraphs_and_list_items_are_units():
    body = ('<h2 id="t"><a class="header" href="#t">Trust scope</a></h2>\n'
            "<p>One.</p>\n<ul>\n<li>Creator</li>\n<li>Signer</li>\n</ul>")
    assert text(body) == "Trust scope.\nOne.\nCreator.\nSigner."
    assert [u["level"] for u in tts.units(page(body))] == [2, 0, 0, 0]
    assert tts.units(page(body))[0]["title"] == "Trust scope"


def test_a_loose_item_is_read_by_its_paragraphs():
    assert text("<ol>\n<li>\n<p>A loose item</p>\n<p>Its second paragraph</p>\n</li>\n</ol>") == (
        "A loose item.\nIts second paragraph.")


def test_a_nested_list_is_read_after_its_item():
    body = "<ul>\n<li>A second item:\n<ul>\n<li>a nested item;</li>\n</ul>\n</li>\n</ul>"
    assert text(body) == "A second item:\na nested item;."


def test_reads_a_definition_list():
    # As mdbook renders "Term" over ": A definition.", and a loose one.
    assert text('<dl>\n<dt id="term"><a class="header" href="#term">Term</a></dt>\n'
                "<dd>A definition</dd>\n</dl>") == "Term.\nA definition."
    assert text("<dl>\n<dt>Term</dt>\n<dd>\n<p>One</p>\n<p>Two</p>\n</dd>\n</dl>") == "Term.\nOne.\nTwo."


def test_a_unit_is_read_where_its_own_text_starts():
    # A tight item that opens with a heading, as `- # Heading` renders.
    assert text("<ul>\n<li>\n<h1>Heading</h1>\ntext after</li>\n</ul>") == "Heading.\ntext after."


def test_reads_the_text_around_a_block_in_a_unit_in_order():
    # A tight item with a heading in its middle, as `- Before`, `# Heading`
    # and `After` on three lines render.
    body = "<ul>\n<li>Before\n<h1>Heading</h1>\nAfter</li>\n</ul>"
    assert text(body) == "Before.\nHeading.\nAfter."
    # Raw HTML left unclosed has no offsets to mark the text by.
    assert text("<ul><li>Before<h1>Heading</h1>After") == "Before After.\nHeading."


def test_reads_each_text_in_one_unit_only():
    body = "<ul>\n<li>\n<h2>Heading</h2>\n</li>\n<li>An item\n<h3>Its heading</h3>\n</li>\n</ul>"
    assert text(body) == "Heading.\nAn item.\nIts heading."
    assert text("<ul><li>One<li>Two</ul>") == "One.\nTwo."
    assert text("<p>One<p>Two</p>") == "One\nTwo"
    assert text("<p>Text<script>run()</script>.</p>") == "Text."


def test_drops_code_tables_svg_and_footnote_definitions():
    body = ("<p>Intro.<sup class=\"footnote-reference\" id=\"fr-a-1\"><a href=\"#footnote-a\">1</a></sup></p>\n"
            "<pre><code>let x = 1;</code></pre>\n"
            "<table><tr><td>\n<p>Example.</p>\n</td></tr></table>\n"
            "<svg><text>diagram</text></svg>\n"
            "<ol class=\"footnote-definition\">\n<li id=\"footnote-a\">\n<p>A note.</p>\n</li>\n</ol>")
    assert text(body) == "Intro."


def test_reads_the_title_of_an_alert():
    body = ('<blockquote class="blockquote-tag blockquote-tag-note">\n'
            '<p class="blockquote-tag-title"><svg viewbox="0 0 16 16"><path d="M0"></path></svg>Note</p>\n'
            "<p>An alert.</p>\n</blockquote>")
    assert text(body) == "Note.\nAn alert."


def test_drops_a_link_that_shows_its_own_address():
    body = ('<p>See <a href="https://example.com">https://example.com</a>, '
            'and <a href="https://example.com"><code>https://example.com</code></a> now.</p>')
    assert text(body) == "See, and now."
    assert text('<p>See <a href="HTTPS://EXAMPLE.COM">HTTPS://EXAMPLE.COM</a>.</p>') == "See."
    assert text('<p>See <a href="sftp://host/f">sftp://host/f</a>.</p>') == "See."


def test_reads_a_link_whose_text_is_its_own_address_but_not_absolute():
    assert text('<p>Mail <a href="mailto:a@b.org">mailto:a@b.org</a>.</p>') == "Mail mailto:a@b.org."
    assert text('<p>See <a href="#notes">#notes</a>.</p>') == "See #notes."
    assert text('<p>See <a href="http://[x">http://[x</a>.</p>') == "See http://[x."


def test_reads_a_link_to_another_page_and_a_url_shown_as_text():
    body = ('<p>Its index is <a href="index.html">index.md</a>.</p>\n'
            "<p>A node at http://localhost:8332/ answers.</p>")
    assert text(body) == "Its index is index.md.\nA node at http://localhost:8332/ answers."


def test_reads_link_markup_in_the_text_as_text():
    assert text("<p>Write <code>[link](/ˈA/)</code> here.</p>") == "Write [link] (/ˈA/) here."


def test_reads_a_line_break_as_a_space_and_keeps_literal_spaces():
    assert text("<p>A line<br>break and <code>foo . bar</code> .</p>") == "A line break and foo . bar ."


def test_reads_inline_and_display_math():
    body = f"<p>A fee of {katex('f')} per input.</p>\n<p>{katex('x = y', True)}</p>"
    assert text(body) == "A fee of f per input.\nx equals y"


def test_reads_display_math_inside_a_list_item():
    assert text(f"<ol>\n<li>A bound: {katex('x = y', True)}</li>\n</ol>") == "A bound: x equals y."


def test_reads_the_source_not_the_annotation():
    # $u \in \{0, 1\}$ as mdbook-katex writes it: the annotation has lost
    # the backslashes that markdown drops.
    body = ('<p><data class="katex-src" value="u &#92;in &#92;{0, 1&#92;}"><span class="katex">'
            '<span class="katex-mathml"><math><semantics><mrow></mrow><annotation encoding="application/x-tex">'
            'u \\in {0, 1}</annotation></semantics></math></span></span></data></p>')
    assert text(body) == "u is a member of the set 0 comma 1"


def test_reads_commands_only_katex_defines():
    assert text(f"<p>{katex(r'x \in \R')}, {katex(r'\empty')}.</p>") == (
        "x is a member of the real numbers, empty set.")
    assert text(f"<p>{katex(r'\color{red}{x}')}</p>") == "x"
    assert "max" in text(f"<p>{katex(r'\argmax_x f(x)')}</p>")
    assert "2" in text(f"<p>{katex(r'\ce{H2O}')}</p>")


def test_drops_a_formula_without_its_source():
    drawn = '<span class="katex"><span class="katex-html" aria-hidden="true">x</span></span>'
    assert text(f"<p>A fee of {drawn} per input.</p>") == "A fee of per input."


def test_reads_math_in_a_heading_and_a_link():
    body = (f'<h2 id="b">Bound {katex("a")}</h2>\n'
            f'<p>See <a href="https://example.com">set {katex("D")}</a>.</p>')
    assert [(u["level"], u["title"], u["text"]) for u in tts.units(page(body))] == [
        (2, "Bound a", "Bound [a](/ˈA/)."),
        (0, "", "See set D."),
    ]


def test_reads_a_capital_a_in_a_heading_as_itself():
    [unit] = tts.units(page(f'<h2 id="s">Set {katex("A")}</h2>'))
    assert (unit["title"], unit["text"]) == ("Set A", "Set [A](/ˈA/).")


def test_reads_punctuation_that_ends_a_formula_after_it():
    assert text(f"<p>{katex('x,')} then {katex('y;.')}</p>") == "x, then y;."
    assert text(f"<p>{katex('x.,')}</p>") == "x.,"


def test_does_not_read_a_spacing_command_as_punctuation():
    body = f"<p>{katex(r'x\,', True)}</p>\n<p>{katex(r'y\;.', True)}</p>"
    assert text(body) == "x\ny."


def test_ends_a_formula_at_punctuation_after_a_line_break():
    assert text(f"<p>{katex(r'x \\,', True)}</p>") == "x,"


def test_reads_the_number_and_the_full_stop_of_a_number_ending_a_formula():
    assert text(f"<p>{katex('n = 3f + 1.', True)}</p>") == "n equals 3 f plus 1."


def test_ends_a_formula_at_punctuation_after_other_commands():
    assert text(f"<p>{katex(r'x \bigr .,', True)}</p>") == "x,"
    assert text(f"<p>{katex(r'x \\\,', True)}</p>") == "x"
    assert text(f"<p>{katex(r'\displaystyle x,', True)}</p>") == "x,"


def test_reads_a_formula_of_punctuation_only_without_a_space_before_it():
    assert text(f"<p>A word {katex(',')} next.</p>") == "A word, next."


@pytest.mark.parametrize("tex, speech", [
    (r"\text{aaa and a-priori}", "aaa and a-priori"),
    (r"\texttt{recovery-proposal}", "recovery-proposal"),
    (r"\text{the user's balance}", "the user’s balance"),
    (r"\text{50\%}", "50%"),
    (r"\text{e.g. (optional)}", "e.g. (optional)"),
    (r"\text{pre\textbf{fix}}", "prefix"),
    (r"\text{re}\text{do}", "redo"),
    ("\\text{\U0001F916 done}", "done"),
    (r"\text{[x](/y/)}", "[x] (/y/)"),
    # ClearSpeak's words are fixed, the text never.
    (r"\text{n-ary function, the metric of}", "n-ary function, the metric of"),
])
def test_reads_text_as_the_page_shows_it(tex, speech):
    assert text(f"<p>{katex(tex)}</p>") == speech


def test_reads_a_hyphen_in_math_as_minus():
    assert text(f"<p>{katex(r'a-b')}</p>") == "[a](/ˈA/) minus b"


@pytest.mark.parametrize("tex, speech", [
    (r"\begin{aligned} x &= y, \\ z &= w. \end{aligned}",
     "2 lines Line 1: x equals y Line 2: z equals w."),
    (r"\begin{cases} 1, & x>0, \\ 0, & \text{otherwise}. \end{cases}",
     "2 cases Case 1: 1 comma x is greater than 0 Case 2: 0 comma otherwise."),
    (r"x^2,\;", "x raised to the power 2,"),
    (r"1\text{.}", "1."),
    (r"x = {y.}", "x equals y."),
    (r"x.~", "x."),
    (r"x.\ ", "x."),
    (r"x.{}", "x."),
])
def test_reads_the_punctuation_that_ends_a_table_or_precedes_spacing_as_the_sentences(tex, speech):
    assert text(f"<p>{katex(tex, True)}</p>") == speech


def test_keeps_the_empty_delimiter_and_a_control_space():
    assert text(f"<p>{katex(r'\left. x \right.', True)}</p>") == "x"
    assert text(f"<p>{katex(r'x\ ', True)}</p>") == "x"
    assert text(f"<p>{katex(r'\left\{ x \right.', True)}</p>") == "open brace x"


def test_does_not_read_formulas_in_tables_or_footnotes():
    """math-speech fails on a macro it lacks, which a table or footnote may
    hold without being read."""
    macro = katex(r"\noSuchMacro{x}")
    body = (f"<p>Text.</p>\n<table><tr><td>{macro}</td></tr></table>\n"
            f'<ol class="footnote-definition">\n<li id="footnote-a">\n<p>{macro}</p>\n</li>\n</ol>')
    assert text(body) == "Text."


def test_fails_on_an_unknown_macro_it_reads(capfd):
    with pytest.raises(subprocess.CalledProcessError):
        text(f"<p>Read {katex(r'\noSuchMacro{x}')}.</p>")
    assert "Undefined control sequence \\noSuchMacro" in capfd.readouterr().err


def test_reads_a_variable_a_as_the_letter():
    assert text(f"<p>{katex(r'a \in A', True)}</p>") == "[a](/ˈA/) is a member of [A](/ˈA/)"


def test_reads_the_article_a_as_the_article():
    body = (f"<p>{katex(r'a \subseteq B')}, {katex(r'a \notin B')}, {katex(r'A \nsubseteq B')}"
            f" and {katex(r'\text{a coin}')}.</p>")
    assert text(body) == (
        "[a](/ˈA/) subset of or equal to B, [a](/ˈA/) is not a member of B,"
        " [A](/ˈA/) neither a subset of nor equal to B and a coin.")


def test_reads_an_identifier_a_as_the_letter_after_other_words():
    assert text(f"<p>{katex('x = A', True)}</p>") == "x equals [A](/ˈA/)"
    assert text(f"<p>{katex('a', True)}</p>") == "[a](/ˈA/)"


def test_does_not_read_symbols_by_name():
    units = tts.units(page("<h1>🤖 Validity proofs</h1>"))
    assert (units[0]["text"], units[0]["title"]) == ("Validity proofs.", "Validity proofs")
    assert text("<p>🤖 A paragraph.</p>") == "A paragraph."
    assert text("<ul><li>🤖 An item</li></ul>") == "An item."
    assert text("<p>Done ✓, then on.</p>") == "Done, then on."
    assert text("<p>Emoji 👍🏽 and ↩️ end.</p>") == "Emoji and end."


def test_reads_a_symbol_that_has_a_word_as_the_word():
    assert text("<p>Rotated 90°, ©️ 2026 Fungi™.</p>") == "Rotated 90 degrees, copyright 2026 Fungi trademark."
    assert text("<p>At 20°C.</p>") == "At 20 degrees C."
    assert text("<p>x ∈ S ⇒ y ÷ 2.</p>") == "x in S implies y divided by 2."


def test_leaves_kokoro_the_symbols_it_reads_and_drops_the_rest():
    assert text("<p>x ≤ y costs €5 − $2, a ⊕ b, a &lt; b, a | b.</p>") == "x ≤ y costs €5 − $2, a b, a b, a b."


@pytest.mark.parametrize("body, lost", [
    ("<div>Loose text.</div><p>Read.</p>", "Loose text."),
    ("<details><summary>A summary</summary><p>Read.</p></details>", "A summary"),
    ("<blockquote>Quoted without a paragraph.</blockquote>", "Quoted without a paragraph."),
    # A block closes an open paragraph, as in a browser, which leaves the
    # text after it outside the paragraph.
    ("<p>Before<hr>After</p>", "After"),
    ("<p>Text <table><tr><td>x</td></tr></table> more</p>", "more"),
    ("<p>Outer <p>Inner</p> tail</p>", "tail"),
    # A formula reads its TeX, not the text inside its element.
    ('<p>x <data class="katex-src" value="y">visible</data> z</p>', "visible"),
])
def test_fails_on_text_no_unit_reads(body, lost):
    with pytest.raises(tts.Unread, match=f"^text no unit reads: '{lost}'$"):
        tts.units(page(body))


def test_does_not_read_struck_out_blocks():
    assert text("<del><p>Old.</p></del><p>New.</p>") == "New."


def test_closing_quotes_after_an_ending_need_no_full_stop():
    assert text("<ul><li>He said «stop!»</li><li>(Done.)</li></ul>") == "He said «stop!»\n(Done.)"


def test_does_not_read_a_link_whose_text_is_its_decoded_url():
    assert text('<p>See <a href="https://example.com/%C3%A4">https://example.com/ä</a>.</p>') == "See."


def test_a_dropped_inline_leaves_no_space_before_closing_punctuation():
    ref = '<sup class="footnote-reference"><a href="#f">1</a></sup>'
    body = (f"<p>Wait {ref}… a “quote {ref}” (an aside {ref}) the signer {ref}’s key, "
            f"an {ref}(open) one {ref} — dashed {ref} \"plain\"</p>")
    assert text(body) == "Wait… a “quote” (an aside) the signer’s key, an (open) one — dashed \"plain\""


def test_a_unit_does_not_start_with_the_punctuation_of_a_dropped_inline():
    assert text("<ul><li>🤖, so every output</li><li>🤖 … then</li></ul>") == "so every output.\nthen."


def test_a_unit_of_only_a_symbol_is_not_a_unit():
    assert tts.units(page("<p>🤖</p>")) == []


def test_keeps_smart_punctuation():
    assert text("<p>It’s “quoted” – and — dashed.</p>") == "It’s “quoted” – and — dashed."


def test_no_second_full_stop_after_a_closing_quote_or_bracket():
    assert text('<ul>\n<li>He said “stop.”</li>\n<li>See (this)</li>\n</ul>') == 'He said “stop.”\nSee (this).'


def test_an_ellipsis_ends_a_sentence_and_stays_in_the_title():
    units = tts.units(page("<h2>Wait...</h2>\n<h2>Wait…</h2>\n<ul><li>Then…</li></ul>"))
    assert [(u["text"], u["title"]) for u in units] == [
        ("Wait...", "Wait..."), ("Wait…", "Wait…"), ("Then…", "")]


def test_drops_units_without_letters_or_digits_but_keeps_their_index():
    us = tts.units(page("<p>—</p>\n<p>Text.</p>"))
    assert [(u["text"], u["element"]) for u in us] == [("Text.", 1)]


def test_survives_unclosed_raw_html():
    assert text("<table><tr><td>\n<p>Cell.\n</table>\n<p>After.") == "After."


def test_no_main_or_nothing_narrated():
    assert tts.units("<html><body><p>Outside.</p></body></html>") == []
    assert tts.units(page("<pre><code>x</code></pre>")) == []


def test_does_not_read_struck_out_text():
    assert text("<p>It costs <del>10</del> 5 sats.</p>") == "It costs 5 sats."


def test_name_ignores_what_is_not_narrated():
    units = tts.units(page("<h1>Title</h1>\n<p>One.</p>\n<pre><code># not a heading</code></pre>"))
    assert tts.name(units) == tts.name(tts.units(page("<h1>Title</h1>\n<p>One.</p>")))
    assert tts.name(units) != tts.name(units[:-1] + [dict(units[-1], text="One!")])
    assert len(tts.name(units)) == 16


def test_name_depends_on_the_text_and_the_sections():
    para = {"level": 0, "title": "", "text": "Part."}
    head = {"level": 2, "title": "Part", "text": "Part."}
    body = {"level": 0, "title": "", "text": "Body."}
    assert tts.name([para, body]) != tts.name([head, body])
    assert tts.name([head, body]) == tts.name([dict(head), dict(body)])
    assert len(tts.name([head, body])) == 16


def test_offsets_delimit_the_start_tag():
    source = page('<p>It’s</p>\n<p title="a>b">Two.</p>')
    node = tts.elements(tts.parse(source))[1]
    assert source[node.start:node.end] == '<p title="a>b">'


def test_offsets_hold_with_crlf_line_endings():
    source = page("<p>One.</p>\r\n<p>Two.</p>").replace("\n<p>One", "\r\n<p>One")
    node = tts.elements(tts.parse(source))[1]
    assert source[node.start:node.end] == "<p>"


# Elements, closed or not, nested at random, around words w0, w1, ...
TREES = st.recursive(st.none(), lambda inner: st.tuples(
    st.sampled_from(["p", "li", "ul", "h2", "dl", "dt", "dd", "div", "blockquote", "span", "table",
                     "script", "del", "br", 'sup class="footnote-reference"',
                     'div class="footnote-definition"']),
    st.lists(inner, max_size=3), st.booleans()), max_leaves=12)


def markup(tree, words):
    if tree is None:
        words.append(f"w{len(words)}")
        return f" {words[-1]} "
    tag, children, closed = tree
    end = f"</{tag.split()[0]}>" if closed else ""
    return f"<{tag}>" + "".join(markup(c, words) for c in children) + end


def held(node, unit=False):
    """Return the words of node, as parsed, that a unit holds: those in it
    but not in a block inside it, as a list inside a paragraph, nor in what
    is never read. These are the words the narration has to read."""
    if isinstance(node, str):
        return node.split() if unit else []
    if tts.never_read(node):
        return []
    unit = tts.is_unit(node) or (unit and node.tag not in tts.BLOCKS)
    return [w for c in node.children for w in held(c, unit)]


def shown(node):
    """Return the words of node, as parsed, outside what is never read."""
    if isinstance(node, str):
        return node.split()
    return [] if tts.never_read(node) else [w for c in node.children for w in shown(c)]


@given(st.lists(TREES, max_size=4))
def test_every_word_is_read_once_or_the_page_fails(trees):
    words = []
    body = "".join(markup(t, words) for t in trees)
    main = tts.parse(page(body))
    try:
        read = [w for u in tts.units(page(body)) for w in u["text"].rstrip(".").split()]
    except tts.Unread:
        # Only for a word that no unit holds.
        assert sorted(held(main)) != sorted(shown(main))
        return
    assert sorted(read) == sorted(held(main)) == sorted(shown(main))


@given(st.text(st.sampled_from("ab .…!?:;,'\"”’)(‽"), max_size=12))
def test_a_heading_keeps_its_text_and_gains_one_full_stop_at_most(tail):
    shown = " ".join(f"a{tail}".split())
    unit, = tts.units(page(f"<h2>a{tail}</h2>"))
    assert unit["title"] == shown
    assert unit["text"] in (shown, shown + ".")
    assert tts.full_stop(unit["text"]) == unit["text"]


# Formulas from the draft chapters, with how they are read.
FORMULAS = [
    (r"\sum_{i=1}^n f(x_i)", "the sum from i equals 1 to n of f of x sub i"),
    (r"M = \sum_j M_j", "M equals the sum over j of M sub j"),
    (r"\sum_{h \le d} \binom{|X|}{h}",
     "the sum over h is less than or equal to d of the absolute value of X choose h"),
    (r"\lfloor (n-1)/3 \rfloor",
     "left floor open paren n minus 1 close paren divided by 3 right floor"),
    (r"\frac{n(n-1)}{2}", "n times open paren n minus 1 close paren over 2"),
    (r"U = \bigcup_{i \in I} O(i)", "U equals the union over i is a member of I of O of i"),
    (r"I' = I \setminus D'", "I prime equals I set minus D prime"),
    (r"(S\setminus K)\mathbin{\triangle}(T\setminus K)=S\mathbin{\triangle}T",
     "open paren S set minus K close paren white up pointing triangle open paren T set minus K"
     " close paren equals S white up pointing triangle T"),
    (r"|H_x|>f\ \Longrightarrow\ Q\cap H_x\neq\varnothing",
     "the absolute value of H sub x is greater than f implies Q intersection H sub x"
     " is not equal to empty set"),
    (r"X \sim \text{Binomial}(n_s, A_0 / N)",
     "X tilde Binomial open paren n sub s comma [A](/ˈA/) sub 0 divided by N close paren"),
    (r"H(\texttt{fungi/accept}, \mathit{sid})",
     "H of open paren fungi/accept comma sid close paren"),
    (r"T_{\mathrm{rec}}(\text{signatures}, 0)",
     "T sub rec of open paren signatures comma 0 close paren"),
    (r"\mathcal I(b)=\mathcal I(D(b))", "script I of b equals script I of D of b"),
    (r"E = \{A, B, C, D\}", "E equals the set [A](/ˈA/) comma B comma C comma D"),
    (r"u_2 \in \{0, 1\}", "u sub 2 is a member of the set 0 comma 1"),
    (r"x_i \oplus x_j", "x sub i circled plus x sub j"),
    (r"a\preceq b", "[a](/ˈA/) precedes or equals b"),
    (r"F\sqsubseteq G", "F square image of or equal to G"),
    (r"2(f+1)\Delta", "2 times open paren f plus 1 close paren times Delta"),
    (r"\eta = \min_{a \in I} f_a",
     "eta equals min over [a](/ˈA/) is a member of I of f sub [a](/ˈA/)"),
    (r"\mathrm{SHA256}(\mathit{tag}) \Vert m",
     "SHA 256 times open paren tag close paren double vertical bar m"),
    (r"\mathrm{SHA256}(\mathit{s} \| \mathit{id})",
     "SHA 256 times open paren s double vertical bar id close paren"),
    (r"\lVert x \rVert", "the norm of x"),
    (r"\boldsymbol{x} + \bm{y}", "bold italic x plus bold italic y"),
    (r"\cancel{x}", "crossed out x"),
    (r"a \coloneqq b", "[a](/ˈA/) colon equals b"),
    (r"\bigoplus_i x_i", "the circled plus over i of x sub i"),
]


@pytest.mark.parametrize("tex, speech", FORMULAS)
def test_reads_formulas(tex, speech):
    assert text(f"<p>{katex(tex, True)}</p>") == speech


def notation(tmp_path, monkeypatch, entries):
    path = tmp_path / "notation.json"
    path.write_text(json.dumps(entries))
    monkeypatch.setenv("NOTATION", str(path))


COVERS = {"display": r"\mathrel{\sqsubseteq_{#1}}", "reading": r"\mathrel{\text{covers within}\ #1}"}
BRICK = {"display": r"\square", "reading": r"\text{brick}"}


def test_reads_notation_by_its_reading(tmp_path, monkeypatch):
    notation(tmp_path, monkeypatch, {"covers": COVERS})
    assert text(f"<p>{katex(r'A \covers{\varepsilon} B.', True)}</p>") == (
        "[A](/ˈA/) covers within epsilon B.")


def test_reads_notation_without_arguments(tmp_path, monkeypatch):
    notation(tmp_path, monkeypatch, {"brick": BRICK})
    assert text(f"<p>{katex(r'A \brick B.', True)}</p>") == "[A](/ˈA/) brick B."


@pytest.mark.parametrize("entries, error", [
    ({"sqsubseteq": COVERS}, r"\\sqsubseteq redefines a standard command"),
    ({"frac": COVERS}, r"\\frac redefines a standard command"),
    ({"text": COVERS}, r"\\text redefines a standard command"),
    ({"covers": {**COVERS, "reading": r"\text{covers} #2"}},
     r"\\covers: the reading: Illegal macro parameter reference"),
    ({"covers": {**COVERS, "display": r"\frac{#1"}}, r"\\covers: the display"),
    # Commands only KaTeX defines.
    ({"sub": BRICK}, r"\\sub redefines a standard command"),
    ({"R": BRICK}, r"\\R redefines a standard command"),
    # MathJax takes \cancelto, KaTeX does not.
    ({"covers": {**COVERS, "display": r"\cancelto{0}{#1}"}}, r"\\covers: the display: KaTeX parse error"),
    ({"covers": {**COVERS, "display": r"\frac{a}{#2}", "reading": r"\text{covers} #2"}},
     r"\\covers: the display: KaTeX parse error"),
    # KaTeX counts \#1 as a parameter, which the display then drops.
    ({"tagged": {"display": r"\#1", "reading": r"\text{tag} #1"}}, r"\\tagged: the display leaves out #1"),
    ({"covers": {**COVERS, "reading": r"\text{covers}"}}, r"\\covers: the reading leaves out #1"),
])
def test_check_rejects_notation(tmp_path, monkeypatch, capfd, entries, error):
    notation(tmp_path, monkeypatch, entries)
    assert subprocess.run(["math-speech", "--check"]).returncode == 1
    assert re.search(error, capfd.readouterr().err)


# book.py and math-speech --check reject a malformed entry with the same
# message.
@pytest.mark.parametrize("entries, error", [
    ({"co-vers": COVERS}, "co-vers: not a command name"),
    ({"": COVERS}, ": not a command name"),
    ({"covers": {"reading": COVERS["reading"]}}, "covers: needs a display and a reading"),
    ({"covers": {"display": COVERS["display"]}}, "covers: needs a display and a reading"),
    ({"covers": {**COVERS, "reading": 1}}, "covers: needs a display and a reading"),
    ({"covers": 1}, "covers: needs a display and a reading"),
    ({"covers": None}, "covers: needs a display and a reading"),
    ({"covers": {**COVERS, "display": "\\sqsubseteq\n#1"}}, "covers: needs a display and a reading on one line"),
    ({"covers": {**COVERS, "reading": "\\text{covers}\r#1"}}, "covers: needs a display and a reading on one line"),
])
def test_book_and_check_reject_malformed_notation(tmp_path, monkeypatch, entries, error):
    with pytest.raises(ValueError) as raised:
        book.katex_macros(entries)
    assert str(raised.value) == error
    notation(tmp_path, monkeypatch, entries)
    run = subprocess.run(["math-speech", "--check"], capture_output=True, text=True)
    assert run.returncode == 1
    assert run.stderr == f"\\{error}\n"


@pytest.mark.parametrize("entries", [[], [COVERS], None, "covers", 1])
def test_book_and_check_reject_notation_that_is_not_a_mapping(tmp_path, monkeypatch, entries):
    with pytest.raises(ValueError, match="^notation.json must map command names to entries$"):
        book.katex_macros(entries)
    notation(tmp_path, monkeypatch, entries)
    run = subprocess.run(["math-speech", "--check"], capture_output=True, text=True)
    assert run.returncode == 1
    assert run.stderr == "notation.json must map command names to entries\n"


JSON = st.recursive(
    st.none() | st.booleans() | st.integers() | st.sampled_from(["", "x", "#1", "a\nb"]),
    lambda inner: st.lists(inner, max_size=2) | st.dictionaries(st.sampled_from(["display", "reading", "x"]), inner, max_size=3),
    max_leaves=4)
ENTRY = JSON | st.fixed_dictionaries({}, optional={
    "display": JSON | st.just(r"\square"), "reading": JSON | st.just(r"\text{brick}")})
NOTATION_FILES = JSON | st.dictionaries(st.sampled_from(["brick", "co-vers", "", "sqsubseteq"]), ENTRY, max_size=2)
# What only the format of notation.json causes, which book.py also reports.
FORMAT = ("not a command name", "needs a display and a reading", "must map command names")


# book.py and math-speech --check agree on the format of any notation.json:
# book.py rejects it with one of the problems --check reports, or neither
# reports a problem of its format. Each example starts math-speech, whose
# start-up time depends on the machine, so examples have no deadline.
@settings(deadline=None)
@given(NOTATION_FILES)
def test_book_and_check_agree_on_any_notation(tmp_path_factory, entries):
    path = tmp_path_factory.mktemp("notation") / "notation.json"
    path.write_text(json.dumps(entries))
    run = subprocess.run(["math-speech", "--check"], capture_output=True, text=True,
                         env={**os.environ, "NOTATION": str(path)})
    assert run.returncode in (0, 1), run.stderr
    found = [line for line in run.stderr.splitlines() if any(f in line for f in FORMAT)]
    try:
        book.katex_macros(entries)
    except ValueError as error:
        assert str(error) in [line.removeprefix("\\") for line in found]
    else:
        assert found == []


@pytest.mark.parametrize("entries", [
    {"covers": COVERS},
    {"brick": BRICK},
    # Notation may use other notation.
    {"covers": COVERS, "within": {"display": r"\covers{#1}", "reading": r"\covers{#1}"}},
    # Only KaTeX converts a display.
    {"numbers": {"display": r"\R", "reading": r"\text{the real numbers}"}},
    # A parameter needs no braces.
    {"rooted": {"display": r"\sqrt#1", "reading": r"\text{root of}\ #1"}},
])
def test_check_accepts_notation(tmp_path, monkeypatch, entries):
    notation(tmp_path, monkeypatch, entries)
    assert subprocess.run(["math-speech", "--check"]).returncode == 0


@pytest.mark.parametrize("entries, error", [
    ({"covers": 1}, "covers: needs a display and a reading"),
    ({"co-vers": COVERS}, "co-vers: not a command name"),
])
def test_narration_rejects_malformed_notation(tmp_path, monkeypatch, entries, error):
    notation(tmp_path, monkeypatch, entries)
    run = subprocess.run(["math-speech"], input='["x"]', capture_output=True, text=True)
    assert run.returncode == 1
    assert run.stderr == f"\\{error}\n"


def with_readings(readings, body):
    """A chapter's body led by its readings, as book.py writes them."""
    return f'<div hidden data-readings="{html.escape(json.dumps(readings))}"></div>\n{body}'


XOR = {"oplus": r"\mathbin{\text{xor}}"}


def test_reads_a_symbol_as_its_chapter_declares():
    formula = f"<p>{katex(r'x \oplus y', True)}</p>"
    assert text(with_readings(XOR, formula)) == "x xor y"
    assert text(formula) == "x circled plus y"


def test_readings_element_is_not_narrated():
    body = with_readings(XOR, "<p>Text.</p>")
    assert text(body) == "Text."
    assert [node.tag for node in tts.elements(tts.parse(page(body)))] == ["p"]


def test_reads_the_readings_book_writes():
    readings = {"lt": r'\text{"<&>"}', "oplus": "'", "S": r"\text{$}", "wedge": "\\text{and}\n"}
    chapter = book.embed_readings(f"---\nreadings: {json.dumps(readings)}\n---\n\nText.\n")
    assert "$" not in chapter.splitlines()[0]
    assert tts.readings(tts.parse(page(chapter))) == readings


def test_units_names_the_page_math_speech_fails_on(tmp_path, monkeypatch, capfd):
    path = tmp_path / "chapter.html"
    path.write_text(page(with_readings({"parcel": "x"}, "<p>Text.</p>")))
    monkeypatch.setattr(tts.sys, "argv", ["tts.py", "units", str(path)])
    with pytest.raises(SystemExit) as exited:
        tts.main()
    assert exited.value.code == f"{path}: math-speech failed"
    assert capfd.readouterr().err == "\\parcel: no such command\n"


def speak(monkeypatch, readings, tex="x"):
    monkeypatch.setenv("READINGS", json.dumps(readings))
    return subprocess.run(["math-speech"], input=json.dumps([tex]), capture_output=True, text=True)


def test_rejects_a_reading_for_notation(tmp_path, monkeypatch):
    notation(tmp_path, monkeypatch, {"covers": COVERS})
    run = speak(monkeypatch, {"covers": r"\text{covers}"})
    assert run.returncode == 1
    assert run.stderr == "\\covers: a command of notation.json\n"


@pytest.mark.parametrize("command", ["frac", "text"])
def test_rejects_a_reading_for_a_command_that_is_not_a_symbol(monkeypatch, command):
    run = speak(monkeypatch, {command: "x"})
    assert run.returncode == 1
    assert run.stderr == f"\\{command}: not a symbol\n"


def test_rejects_a_reading_that_does_not_convert(monkeypatch):
    run = speak(monkeypatch, {"oplus": r"\frac{x"})
    assert run.returncode == 1
    assert run.stderr == "\\oplus: the reading: Missing close brace\n"


def test_rejects_a_reading_that_takes_an_argument(monkeypatch):
    run = speak(monkeypatch, {"oplus": r"\text{xor} #1"})
    assert run.returncode == 1
    assert run.stderr == "\\oplus: the reading: You can't use 'macro parameter character #' in math mode\n"


def test_reads_a_reading_of_the_double_bar(monkeypatch):
    run = speak(monkeypatch, {"|": r"\mathrel{\text{parallel to}}"}, r"x \| y")
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout)[0]["speech"] == "x parallel to y"


UNITS = [
    {"level": 0, "title": "", "text": "Lead."},
    {"level": 2, "title": "Trust scope", "text": "Trust scope."},
    {"level": 0, "title": "", "text": "First."},
    {"level": 3, "title": "Roles", "text": "Roles."},
]


def test_timings_cut_sections_before_headings():
    assert tts.timings(UNITS, [1.5, 0.5, 1, 2]) == [
        {"title": "", "level": 0, "start": 0.0, "end": 1.5,
         "paragraphs": [{"id": 0, "start": 0.0, "end": 1.5}]},
        {"title": "Trust scope", "level": 2, "start": 1.5, "end": 3.0,
         "paragraphs": [{"id": 1, "start": 1.5, "end": 2.0}, {"id": 2, "start": 2.0, "end": 3.0}]},
        {"title": "Roles", "level": 3, "start": 3.0, "end": 5.0,
         "paragraphs": [{"id": 3, "start": 3.0, "end": 5.0}]},
    ]


def test_timings_start_at_a_leading_heading():
    assert [s["title"] for s in tts.timings(UNITS[1:], [1, 1, 1])] == [
        "Trust scope", "Roles"]


def test_timings_reject_a_unit_without_a_duration():
    with pytest.raises(ValueError):
        tts.timings(UNITS, [3, 1, 2])


def test_timings_round_each_end_to_the_next_start():
    marks = tts.timings([UNITS[0]] * 3, [1 / 3] * 3)[0]["paragraphs"]
    assert [(m["start"], m["end"]) for m in marks] == [(0.0, 0.33), (0.33, 0.67), (0.67, 1.0)]


@given(st.lists(st.tuples(st.sampled_from(UNITS), st.floats(0, 3600)), min_size=1))
def test_timings_cover_the_audio_in_order(read):
    chapter, durations = zip(*read)
    sections = tts.timings(chapter, durations)
    marks = [m for s in sections for m in s["paragraphs"]]
    assert [m["id"] for m in marks] == list(range(len(chapter)))
    assert all(a["end"] == b["start"] for a, b in zip(marks, marks[1:]))
    assert all(s["end"] == s["paragraphs"][-1]["end"] for s in sections)
    # Added in turn, as timings() adds them, which sum() does not.
    assert marks[-1]["end"] == round(reduce(lambda a, b: a + b, durations, 0), 2)
    opens = [s["paragraphs"][0]["id"] for s in sections]
    assert opens == [i for i, u in enumerate(chapter) if u["level"] or not i]


def test_join_writes_the_timings_after_the_audio(tmp_path, monkeypatch):
    units = tmp_path / "units.json"
    units.write_text(json.dumps(UNITS[:2]))
    stem = tmp_path / "out" / tts.name(UNITS[:2])
    calls = []

    def run(args, check):
        calls.append(args)
        assert not stem.with_suffix(".json").exists()

    monkeypatch.setattr(tts.subprocess, "run", run)
    tts.join(units, tmp_path / "out", ["a.flac", "b.flac"], duration={"a.flac": 1.0, "b.flac": 0.5}.get)
    [args] = calls
    assert args[:2] == ["ffmpeg", "-y"]
    assert args[-1] == str(stem.with_suffix(".mp3"))
    assert json.loads(stem.with_suffix(".json").read_text())[-1]["end"] == 1.5


def test_join_wants_one_flac_per_unit(tmp_path):
    units = tmp_path / "units.json"
    units.write_text(json.dumps(UNITS))
    with pytest.raises(ValueError, match="4 units but 1 FLAC files"):
        tts.join(units, tmp_path, ["a.flac"], duration=len)

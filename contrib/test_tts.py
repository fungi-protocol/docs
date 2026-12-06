import json
from functools import reduce

import pytest
from hypothesis import given, strategies as st

import tts


def page(body):
    return f"<!DOCTYPE html><html><body><nav>Skip me</nav><main>\n{body}\n</main></body></html>"


def text(body):
    return "\n".join(u["text"] for u in tts.units(page(body)))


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


def test_drops_formulas():
    katex = '<span class="katex"><span class="katex-html" aria-hidden="true">x</span></span>'
    assert text(f"<p>A fee of {katex} per input.</p>") == "A fee of per input."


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

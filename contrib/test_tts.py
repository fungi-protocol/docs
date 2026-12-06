import pytest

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

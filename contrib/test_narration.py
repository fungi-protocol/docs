import hashlib
import json
import sys

import pytest

import narration
import tts
from test_tts import page

# The hash of the bytes render() writes, which the player links the MP3 with.
DIGEST = hashlib.sha256(b"mp3").hexdigest()[:16]


BODY = "<h2>Trust scope</h2>\n<p>Every PSBT role inside it may observe the full PSBT.</p>"
PAGE = page(BODY)
STAMPED = page(
    '<h2 data-unit="0">Trust scope</h2>\n'
    '<p data-unit="1">Every PSBT role inside it may observe the full PSBT.</p>')


def render(audio_dir, voice, text, sections="[]"):
    mp3 = tts.name(tts.units(text)) + ".mp3"
    (audio_dir / voice).mkdir(parents=True, exist_ok=True)
    (audio_dir / voice / mp3).write_bytes(b"mp3")
    (audio_dir / voice / mp3).with_suffix(".json").write_text(sections)
    return mp3


def test_one_player_per_rendered_voice(tmp_path):
    mp3 = render(tmp_path, "af_heart", PAGE)
    render(tmp_path, "bf_emma", PAGE)
    block = (
        '<div class="narration">\n'
        '<figure><figcaption>af_heart</figcaption>'
        '<audio controls preload="none" title="af_heart" data-voice="af_heart" '
        f'data-sections="[]" src="tts/af_heart/{mp3}?{DIGEST}"></audio></figure>\n'
        '<figure><figcaption>bf_emma</figcaption>'
        '<audio controls preload="none" title="bf_emma" data-voice="bf_emma" '
        f'data-sections="[]" src="tts/bf_emma/{mp3}?{DIGEST}"></audio></figure>\n'
        '</div>')
    result = narration.narrate(PAGE, tts.units(PAGE), tmp_path, "")
    assert result == STAMPED.replace("<main>", block + "<main>", 1)


def test_player_carries_the_timings(tmp_path):
    timings = [{"title": "Trust scope", "start": 0.0, "paragraphs": [{"id": 0, "start": 0.0}]}]
    render(tmp_path, "af_heart", PAGE, json.dumps(timings))
    result = narration.block(tts.units(PAGE), tmp_path, "")
    expected = json.dumps(timings, separators=(",", ":"))
    assert f'data-sections="{expected.replace(chr(34), "&quot;")}"' in result


def test_links_audio_relative_to_the_page(tmp_path, monkeypatch):
    site = tmp_path / "site"
    (site / "bip-drafts").mkdir(parents=True)
    audio = tmp_path / "audio"
    mp3 = render(audio, "af_heart", PAGE)
    units = tmp_path / "units.json"
    units.write_text(json.dumps(tts.units(PAGE)))
    for name, src in [("bip-drafts/scrubber.html", f"../tts/af_heart/{mp3}?{DIGEST}"),
                      ("index.html", f"tts/af_heart/{mp3}?{DIGEST}")]:
        (site / name).write_text(PAGE)
        monkeypatch.setattr(sys, "argv", ["narration.py", str(site), name, str(units), str(audio)])
        narration.main()
        assert f'src="{src}"' in (site / name).read_text()


def test_links_the_audio_with_the_hash_of_its_bytes(tmp_path):
    mp3 = render(tmp_path, "af_heart", PAGE)
    (tmp_path / "af_heart" / mp3).write_bytes(b"other mp3")
    other = hashlib.sha256(b"other mp3").hexdigest()[:16]
    assert f'src="tts/af_heart/{mp3}?{other}"' in narration.narrate(PAGE, tts.units(PAGE), tmp_path, "")


def test_audio_without_timings_fails(tmp_path):
    mp3 = render(tmp_path, "af_heart", PAGE)
    (tmp_path / "af_heart" / mp3).with_suffix(".json").unlink()
    with pytest.raises(SystemExit, match="has no timings"):
        narration.block(tts.units(PAGE), tmp_path, "")


def test_text_not_rendered_gets_no_player(tmp_path):
    render(tmp_path, "af_heart", page("<p>Other text.</p>"))
    assert narration.narrate(PAGE, tts.units(PAGE), tmp_path, "") == PAGE
    assert narration.block(tts.units(PAGE), tmp_path, "") == ""


def test_no_player_without_units_or_main(tmp_path):
    render(tmp_path, "af_heart", PAGE)
    assert narration.narrate(PAGE, [], tmp_path, "") == PAGE
    bare = "<html><body><p>Every PSBT role.</p></body></html>"
    assert narration.narrate(bare, tts.units(PAGE), tmp_path, "") == bare


def test_cli_keeps_line_endings_and_non_ascii_text(tmp_path, monkeypatch):
    original = ("<html><body>\r\n<p>It\u2019s here \u2014 \r and there.</p>\r\n"
                "<main>\r\n<p>Every PSBT role.</p>\r\n</main></body></html>")
    units = tts.units(original)
    audio = tmp_path / "audio"
    render(audio, "af_heart", original)
    (tmp_path / "index.html").write_bytes(original.encode("utf-8"))
    (tmp_path / "units.json").write_text(json.dumps(units))
    monkeypatch.setattr(sys, "argv", ["narration.py", str(tmp_path), "index.html",
                                      str(tmp_path / "units.json"), str(audio)])
    narration.main()
    result = (tmp_path / "index.html").read_bytes().decode("utf-8")
    inserted = narration.block(units, audio, "")
    assert inserted
    stamped = original.replace("<p>Every", '<p data-unit="0">Every')
    assert result == stamped.replace("<main>", inserted + "<main>", 1)


def stamped(body):
    nodes = tts.units(page(body))
    return narration.stamp(page(body), nodes)


def test_stamps_each_unit_on_its_element():
    assert stamped("<h2>One</h2>\n<p>Two.</p>\n<p>\u2014</p>\n<ul>\n<li>Three</li>\n</ul>") == page(
        '<h2 data-unit="0">One</h2>\n<p data-unit="1">Two.</p>\n<p>\u2014</p>\n<ul>\n'
        '<li data-unit="2">Three</li>\n</ul>')


def test_stamps_after_the_tag_name():
    assert stamped('<p title="a>b">Text.</p>') == page('<p data-unit="0" title="a>b">Text.</p>')
    assert stamped("<p data-url=https://example.com/>Text.</p>") == page(
        '<p data-unit="0" data-url=https://example.com/>Text.</p>')


def test_stamps_a_run_of_text_with_a_span_around_it():
    assert stamped("<ul>\n<li>Before\n<h1>Heading</h1>\nAfter</li>\n</ul>") == page(
        '<ul>\n<li><span data-unit="0">Before\n</span><h1 data-unit="1">Heading</h1>'
        '<span data-unit="2">\nAfter</span></li>\n</ul>')


def test_stamps_units_read_out_of_document_order():
    assert stamped("<ul>\n<li>\n<h1>Heading</h1>\ntext after</li>\n</ul>") == page(
        '<ul>\n<li data-unit="1">\n<h1 data-unit="0">Heading</h1>\ntext after</li>\n</ul>')


def test_stamps_through_unclosed_raw_html():
    assert stamped("<p>One\n<p>Two.") == page('<p data-unit="0">One\n<p data-unit="1">Two.')

"""The narration player, driven in Chromium over a built book.

nix/site.nix runs these with NARRATED_SITE, the book narrated in silence with
contrib/test_player.md added, NARRATED, the pages it narrates, and AXE,
axe-core's axe.min.js. Without NARRATED_SITE they are skipped; the
accessibility tests need AXE.
"""
import os
import re
import socket
import subprocess
import time
from pathlib import Path

import pytest

if not os.environ.get("NARRATED_SITE"):
    pytest.skip("needs NARRATED_SITE, a built book", allow_module_level=True)

from playwright.sync_api import sync_playwright

import tts

SITE = Path(os.environ["NARRATED_SITE"])
CHAPTERS = sorted(p.relative_to(SITE).as_posix() for p in SITE.rglob("*.html")
                  if p.name != "print.html" and 'class="narration"' in p.read_text())
FIXTURE = "test_player.html"
NARRATED = sorted(os.environ.get("NARRATED", "").split() + [FIXTURE])
THEMES = ["light", "rust", "coal", "navy", "ayu"]
WCAG = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]

# The player's state: the time, the unit at that time, and the unit of the
# highlighted element.
STATE = """() => {
  const block = document.querySelector('.narration');
  const voice = document.querySelector('.narration-voice')?.value || block.querySelector('audio').dataset.voice;
  const sections = JSON.parse(block.querySelector(`audio[data-voice="${voice}"]`).dataset.sections);
  const timeline = document.querySelector('.narration-timeline');
  const t = Number(timeline.value);
  const unit = sections.flatMap(s => s.paragraphs).findLast(u => u.start <= t + 0.05);
  const node = document.querySelector('.narration-current');
  return {
    voice, t, url: location.href,
    sections: sections.map(s => [s.title, s.start]),
    unit: unit.id, element: node?.dataset.unit,
    index: [...document.querySelectorAll('.narration-unit')].indexOf(node),
    valuetext: timeline.getAttribute('aria-valuetext'),
    open: !document.querySelector('.narration-capsule').hidden,
  };
}"""

# The units with no element on the page, and those with more than one.
MATCHED = """() => {
  const units = JSON.parse(document.querySelector('.narration audio').dataset.sections).flatMap(s => s.paragraphs);
  const count = u => document.querySelectorAll(`main [data-unit="${u.id}"]`).length;
  return {
    missing: units.filter(u => count(u) === 0).map(u => u.id),
    duplicated: units.filter(u => count(u) > 1).map(u => u.id),
  };
}"""

# The text the browser shows for each unit's element, with what the narration
# does not read, by contrib/tts.py, in its place as U+E000: the elements
# is_unit() reads as units of their own, BLOCKS, footnotes, formulas,
# struck-out text and a link whose text is its own absolute URL. The copy is
# laid out, as innerText needs.
SHOWN = """() => {
  const dropped = 'h1, h2, h3, h4, h5, h6, p, dt, li:not(:has(> p)), dd:not(:has(> p)), ul, ol, dl, '
    + 'blockquote, div, img, '
    + 'table, pre, svg, script, style, .footnote-reference, .footnote-definition, .katex, del';
  const holder = document.body.appendChild(document.createElement('div'));
  holder.style.cssText = 'position: absolute; left: -10000px; width: 40em';
  const shown = {};
  for (const element of document.querySelectorAll('main [data-unit]')) {
    const copy = holder.appendChild(element.cloneNode(true));
    for (const d of copy.querySelectorAll(dropped)) d.replaceWith('\\ue000');
    for (const a of copy.querySelectorAll('a[href]')) {
      const href = a.getAttribute('href');
      let absolute = false;
      try { absolute = Boolean(new URL(href).host); } catch {}
      if (absolute && a.textContent === href) a.replaceWith('\\ue000');
    }
    shown[element.dataset.unit] = copy.innerText;
    copy.remove();
  }
  holder.remove();
  return shown;
}"""

# Keeps the player's audio, which it leaves out of the page, as narrationAudio,
# and its media session handlers, which only the system calls, as mediaActions.
AUDIO = """{
  const Audio = window.Audio;
  window.Audio = function (...args) { return (window.narrationAudio = new Audio(...args)); };
  window.mediaActions = {};
  navigator.mediaSession.setActionHandler = (action, handler) => (mediaActions[action] = handler);
}"""

# The contrast against the player of a section mark, the slider's track and
# the time, which axe does not see.
CONTRAST = """() => {
  const ctx = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
  const rgb = c => { ctx.clearRect(0, 0, 1, 1); ctx.fillStyle = c; ctx.fillRect(0, 0, 1, 1);
                     return [...ctx.getImageData(0, 0, 1, 1).data].slice(0, 3); };
  const lum = c => rgb(c).map(v => v / 255).map(v => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)
                         .reduce((a, v, i) => a + v * [0.2126, 0.7152, 0.0722][i], 0);
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const style = s => getComputedStyle(document.querySelector(s));
  const bg = style('.narration-capsule').backgroundColor;
  return {
    mark: ratio(getComputedStyle(document.querySelector('.narration-mark:not(.narration-mark-active)'), '::before').backgroundColor, bg),
    track: ratio(style('.narration-timeline').getPropertyValue('--narration-rest'), bg),
    time: ratio(style('.narration-time').color, bg),
  };
}"""


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    """The book served at /docs/, as the site is, by a server that answers
    range requests, which seeking needs."""
    root = tmp_path_factory.mktemp("root")
    (root / "docs").symlink_to(SITE)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = subprocess.Popen(["darkhttpd", root, "--addr", "127.0.0.1", "--port", str(port)],
                              stdout=subprocess.DEVNULL)
    deadline = time.monotonic() + 10
    while True:
        try:
            socket.create_connection(("127.0.0.1", port)).close()
            break
        except ConnectionRefusedError:
            assert time.monotonic() < deadline, "darkhttpd did not start"
            time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/docs/"
    server.terminate()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        yield browser
        browser.close()


@pytest.fixture
def player(browser, base):
    """Open the player on a chapter, the test chapter by default."""
    pages = []

    def open_(chapter=FIXTURE, theme=None, **options):
        page = browser.new_page(**options)
        pages.append(page)
        page.add_init_script(AUDIO)
        if theme:
            page.add_init_script(f"localStorage.setItem('mdbook-theme', '{theme}')")
        page.goto(base + chapter)
        page.click(".narration-toggle")
        page.wait_for_function("document.querySelector('.narration-timeline').max > 0")
        return page

    yield open_
    for page in pages:
        page.close()


def state(page):
    return page.evaluate(STATE)


def shows_its_unit(s):
    return s["element"] == str(s["unit"])


def seek(page, t):
    """Move the slider as a pointer would."""
    page.eval_on_selector(".narration-timeline",
                          "(s, t) => { s.value = t; s.dispatchEvent(new Event('input')); }", t)


def wait_for_unit(page, other):
    page.wait_for_function(f"() => ({STATE})().unit !== {other}")
    return state(page)


def test_every_narrated_chapter_has_a_player():
    assert CHAPTERS == NARRATED


# The narration reads the classes mdbook gives the page, which these pin:
# `footnote-definition`, `footnote-reference`, `blockquote-tag-title` and
# `katex`, and the MathML annotation KaTeX keeps for a formula.
@pytest.fixture(scope="module")
def fixture_units():
    return [u["text"] for u in tts.units((SITE / FIXTURE).read_text(encoding="utf-8"))]


def test_the_narration_leaves_out_footnote_definitions(fixture_units):
    assert not any("The footnote" in u for u in fixture_units)


def test_the_narration_skips_footnote_marks(fixture_units):
    claim = [u for u in fixture_units if u.startswith("A claim with a footnote")]
    assert len(claim) == 1 and claim[0].endswith("mark the narration skips."), claim


def test_the_narration_reads_the_title_of_an_alert(fixture_units):
    assert "Note." in fixture_units


def test_the_narration_leaves_out_html_tables(fixture_units):
    assert "Example." in fixture_units
    assert fixture_units.count("Example.") == 1


def test_the_narration_reads_formulas_in_words(fixture_units):
    fee = [u for u in fixture_units if u.startswith("A fee of")]
    assert len(fee) == 1 and not re.search(r"[$\\^_{}]", fee[0]), fee
    assert re.match(r"A fee of \w+ per input, with \w+ inputs, costs ", fee[0]), fee


def test_the_narration_reads_a_symbol_as_the_chapter_declares(fixture_units):
    assert any("x xor y" in u for u in fixture_units), fixture_units


def test_the_narration_reads_a_definition_list(fixture_units):
    assert "Term." in fixture_units and "A definition of the term." in fixture_units, fixture_units


def test_the_narration_reads_formulas_as_written(fixture_units):
    # Markdown drops the backslash before punctuation in a formula's MathML
    # annotation, so these read only from the source mdbook-katex keeps.
    unit = next(u for u in fixture_units if u.startswith("Escaped punctuation"))
    assert "the set 0 comma 1" in unit and "50 percent" in unit, unit


def test_the_narration_does_not_read_symbols(fixture_units):
    marked = [u for u in fixture_units if u.endswith("which the narration reads without the mark.")]
    assert marked == ["A paragraph marked as model output, which the narration reads without the mark."]
    assert not any("robot" in u.lower() for u in fixture_units)


@pytest.mark.parametrize("chapter", CHAPTERS)
def test_every_unit_has_its_element(player, chapter):
    found = player(chapter).evaluate(MATCHED)
    assert found == {"missing": [], "duplicated": []}, found


def as_read(shown):
    """Return text the browser shows as words() reads it, U+E000 as DROPPED."""
    node = tts.Node("p", {}, 0, 0, None)
    node.children = [shown.replace("\ue000", tts.DROPPED)]
    return tts.words(node, lambda tex: tts.DROPPED)


# The narration builds each unit's text from the page on its own; the browser
# is the reference for which text the page shows and how its spaces fall.
@pytest.mark.parametrize("chapter", CHAPTERS)
def test_each_unit_reads_the_text_its_element_shows(player, chapter):
    source = (SITE / chapter).read_text(encoding="utf-8")
    nodes = tts.elements(tts.parse(source))
    shown = player(chapter).evaluate(SHOWN)
    for i, unit in enumerate(tts.units(source)):
        read = tts.words(nodes[unit["element"]], lambda tex: tts.DROPPED)
        assert read == as_read(shown[str(i)]), (chapter, i)


@pytest.mark.parametrize("chapter", CHAPTERS)
def test_marks_keep_apart_from_the_start(player, chapter):
    marks = player(chapter).eval_on_selector_all(
        ".narration-mark", "ms => ms.map(m => parseFloat(m.style.insetInlineStart))")
    assert marks[0] < 2 and all(b - a >= 2 for a, b in zip(marks, marks[1:])), marks


@pytest.mark.parametrize("theme", THEMES)
def test_accessible_in_every_theme(player, theme):
    page = player(theme=theme)
    page.focus(".narration-timeline")
    page.keyboard.press("PageDown")
    page.add_script_tag(path=os.environ["AXE"])
    result = page.evaluate(
        """tags => axe.run(
             { include: [['.narration-capsule'], ['.narration-toggle'], ['.narration-current'], ['.narration-from']] },
             { runOnly: { type: 'tag', values: tags } })""", WCAG)
    violations = [f"{v['id']} on {', '.join(t for n in v['nodes'] for t in n['target'])}: {v['help']}"
                  for v in result["violations"]]
    assert not violations, "\n".join(violations)
    ratios = page.evaluate(CONTRAST)
    assert all(r >= 3 for r in ratios.values()), ratios


def test_arrows_seek_without_leaving_the_page(player):
    page = player()
    page.focus(".narration-timeline")
    before = state(page)
    page.keyboard.press("ArrowRight")
    after = state(page)
    assert after["t"] == pytest.approx(before["t"] + 5, abs=0.1)
    assert re.fullmatch(r"5 seconds of \d+ (minutes?|seconds?)( \d+ seconds?)?, .+", after["valuetext"])
    # mdbook turns to the chapter before, which the test chapter, the last,
    # has, on an ArrowLeft it sees.
    page.keyboard.press("ArrowLeft")
    page.wait_for_function(
        "t => Math.abs(document.querySelector('.narration-timeline').value - t) < 0.1", arg=before["t"])
    back = state(page)
    assert back["url"] == before["url"], "ArrowLeft on the slider turned the page"
    assert back["t"] == pytest.approx(before["t"], abs=0.1)


@pytest.mark.parametrize("control", [".narration-rate", ".narration-play"])
def test_arrows_on_other_controls_stay_on_the_page(player, control):
    page = player()
    url = page.url
    page.focus(control)
    page.evaluate("window.stayed = true")
    # The test chapter is the last, so only ArrowLeft has a chapter to turn to.
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(500)
    assert page.url == url and page.evaluate("window.stayed === true"), f"an arrow on {control} turned the page"


@pytest.mark.parametrize("back, forward", [("PageUp", "PageDown"), ("previoustrack", "nexttrack")])
def test_keys_move_between_sections(player, back, forward):
    # The slider's keys and the system's media keys.
    page = player()
    page.focus(".narration-timeline")

    def press(key):
        if key.startswith("Page"):
            page.keyboard.press(key)
        else:
            page.evaluate(f"mediaActions.{key}()")

    starts = [start for _, start in state(page)["sections"]]
    press(forward)
    s = state(page)
    assert s["t"] == pytest.approx(starts[1], abs=0.05)
    assert s["valuetext"].endswith(", " + s["sections"][1][0])
    press(forward)
    press(back)
    assert state(page)["t"] == pytest.approx(starts[1], abs=0.05), "a section's start goes to the one before"
    press(back)
    assert state(page)["t"] == pytest.approx(starts[0], abs=0.05)
    page.keyboard.press("End")
    assert page.get_attribute(".narration-skip[aria-label='Next section']", "aria-disabled") == "true"


def test_media_skips_before_the_player_opens_do_nothing(browser, base):
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.add_init_script(AUDIO)
    page.goto(base + FIXTURE)
    page.evaluate("mediaActions.previoustrack(); mediaActions.nexttrack()")
    assert errors == [] and page.evaluate("narrationAudio?.currentTime ?? 0") == 0
    page.close()


def spoken(seconds):
    s = int(seconds + 0.5)
    unit = lambda n, word: f"{n} {word}{'' if n == 1 else 's'}"
    return " ".join(([unit(s // 60, "minute")] if s >= 60 else []) +
                    ([unit(s % 60, "second")] if s % 60 or s < 60 else []))


def test_the_highlight_follows_playback_and_voices(player):
    page = player()
    page.focus(".narration-timeline")
    page.keyboard.press("PageDown")
    first = state(page)
    assert shows_its_unit(first), first
    end = next(p["end"] for p in page.evaluate("""() => JSON.parse(
        document.querySelector('.narration audio').dataset.sections).flatMap(s => s.paragraphs)""")
        if p["id"] == first["unit"])
    seek(page, end - 0.3)
    page.click(".narration-play")
    moved = wait_for_unit(page, first["unit"])
    page.click(".narration-play")
    assert moved["unit"] != first["unit"] and shows_its_unit(moved), moved
    paused = state(page)

    # Each voice reads at its own pace, so the paragraph stays and the time moves.
    voices = page.eval_on_selector_all(".narration-voice option", "os => os.map(o => o.value)")
    other = next(v for v in voices if v != paused["voice"])
    page.select_option(".narration-voice", other)
    page.wait_for_function(
        "v => narrationAudio.currentSrc.includes(`/${v}/`) && narrationAudio.readyState >= 1", arg=other)
    switched = state(page)
    assert switched["voice"] == other
    assert switched["unit"] == paused["unit"] and shows_its_unit(switched), switched
    assert abs(switched["t"] - paused["t"]) > 1, (paused, switched)
    duration = page.evaluate("narrationAudio.duration")
    assert switched["valuetext"].startswith(f"{spoken(switched['t'])} of {spoken(duration)}, "), switched

    page.focus(".narration-voice")
    page.keyboard.press("Escape")
    assert state(page)["open"], "Escape on a select closes its list, not the player"


def test_seeking_moves_the_audio(player):
    page = player()
    units = page.evaluate("""() => JSON.parse(document.querySelector('.narration audio')
        .dataset.sections).slice(1).flatMap(s => s.paragraphs)""")
    target = max(units, key=lambda u: u["end"] - u["start"])
    t = (target["start"] + target["end"]) / 2
    page.click(".narration-play")
    # Wait for the audio to play on from where it started, so that the seek
    # to that start, whose seeked event comes before any timeupdate of
    # playback, cannot stand in for the seek below.
    page.evaluate("""() => new Promise(resolve => {
      narrationAudio.addEventListener('timeupdate', function played() {
        if (narrationAudio.currentTime > 0 && !narrationAudio.seeking) {
          narrationAudio.removeEventListener('timeupdate', played);
          resolve();
        }
      });
    })""")
    page.evaluate("""() => {
      window.seeked = false;
      narrationAudio.addEventListener('seeked', () => { window.seeked = true; }, { once: true });
    }""")
    seek(page, t)
    page.wait_for_function("window.seeked")
    assert abs(page.evaluate("narrationAudio.currentTime") - t) < 0.5
    s = state(page)
    assert s["unit"] == target["id"] and shows_its_unit(s), s


def test_play_from_here_starts_at_the_caret(player):
    page = player()
    # A nested item, inside a unit of its own.
    target = page.evaluate("""() => {
      const units = [...document.querySelectorAll('.narration-unit')];
      const node = document.querySelector('main li li:last-child');
      node.scrollIntoView({ block: 'center' });
      const text = [...node.childNodes].find(n => n.nodeType === 3 && n.textContent.trim());
      getSelection().collapse(text || node, 0);
      return units.indexOf(node);
    }""")
    page.click(".narration-here")
    s = state(page)
    page.click(".narration-play")
    assert s["index"] == target and shows_its_unit(s), s


def test_from_here_by_keyboard_starts_at_the_caret(player):
    page = player()
    # Focus moving to the button takes the caret along, and Tab scrolls.
    target = page.evaluate("""() => {
      const units = [...document.querySelectorAll('.narration-unit')];
      const node = units.at(-2);
      const text = [...node.childNodes].find(n => n.nodeType === 3 && n.textContent.trim());
      getSelection().collapse(text, 0);
      scrollTo(0, 0);
      return units.indexOf(node);
    }""")
    assert page.eval_on_selector_all(
        ".narration-unit", "(us, i) => us[i].getBoundingClientRect().top > innerHeight", target)
    page.focus(".narration-here")
    page.keyboard.press("Enter")
    s = state(page)
    page.click(".narration-play")
    assert s["index"] == target and shows_its_unit(s), s


def test_play_from_here_starts_at_a_heading_in_an_item_in_view(player):
    page = player()
    # The item's unit holds the heading's, which is read first.
    target = page.evaluate("""() => {
      const units = [...document.querySelectorAll('.narration-unit')];
      const heading = document.querySelector('main li h4');
      // Just below the top, as the heading's margin goes above the item.
      heading.closest('li').scrollIntoView({ block: 'start' });
      scrollBy(0, -4);
      getSelection().removeAllRanges();
      return units.indexOf(heading);
    }""")
    page.click(".narration-here")
    s = state(page)
    assert s["index"] == target and shows_its_unit(s), s


# A tight item is a unit; a loose item's paragraphs are; a heading at the
# start of an item is read before the item's text.
@pytest.mark.parametrize("item", ["main ul > li:nth-child(2)", "main ol > li:first-child", "main li:has(h4)"])
def test_from_here_by_keyboard_starts_at_a_caret_on_a_list(player, item):
    page = player()
    # Chromium puts a screen reader's caret on a list, at an item's offset.
    target = page.evaluate("""(selector) => {
      const units = [...document.querySelectorAll('.narration-unit')];
      const item = document.querySelector(selector);
      getSelection().collapse(item.parentNode, [...item.parentNode.childNodes].indexOf(item));
      scrollTo(0, 0);
      const first = units.filter((unit) => item.contains(unit))
        .reduce((a, b) => (Number(a.dataset.unit) <= Number(b.dataset.unit) ? a : b));
      return units.indexOf(first);
    }""", item)
    page.focus(".narration-here")
    page.keyboard.press("Enter")
    s = state(page)
    page.click(".narration-play")
    assert s["index"] == target and shows_its_unit(s), s


def test_paragraph_buttons_reach_screen_readers(player):
    page = player()
    units = page.locator(".narration-unit").count()
    assert page.locator("main").get_by_role("button", name="Play from here", exact=True).count() == units
    assert page.eval_on_selector_all(".narration-from", "bs => bs.every(b => b.tabIndex === -1)")


def test_headings_keep_their_names(player):
    page = player()
    texts = page.eval_on_selector_all("main :is(h1, h2, h3, h4, h5, h6)",
                                      "hs => hs.map(h => h.textContent.trim())")
    names = re.findall(r'^\s*- heading "(.*)" \[level=\d\]', page.locator("main").aria_snapshot(), re.M)
    assert names == texts


def test_the_slider_holds_still_while_playing(player):
    # A screen reader repeats the slider at every change, so playback leaves
    # it alone while it has focus, and only seeks move it.
    page = player()
    page.click(".narration-play")
    page.focus(".narration-timeline")
    slider = """() => { const t = document.querySelector('.narration-timeline');
                        return [t.value, t.getAttribute('aria-valuetext'), t.style.getPropertyValue('--progress')]; }"""
    first = page.evaluate(slider)
    start = page.evaluate("narrationAudio.currentTime")
    for _ in range(20):
        page.wait_for_timeout(100)
        assert page.evaluate(slider)[:2] == first[:2]
    assert page.evaluate("narrationAudio.currentTime") - start > 1
    assert page.evaluate(slider)[2] != first[2], "the fill stopped"
    page.keyboard.press("ArrowRight")
    moved = page.evaluate(slider)
    page.click(".narration-play")
    assert moved[0] != first[0] and moved[1] != first[1], (first, moved)


def test_the_page_follows_the_narration_above_the_player(player):
    page = player()
    # The first paragraph of the last section, some seconds long, and the
    # next, under the player once the first is scrolled to the bottom.
    start, hidden = page.evaluate("""() => {
      const sections = JSON.parse(document.querySelector('.narration audio').dataset.sections);
      const id = sections.at(-1).paragraphs[1].id;
      const node = id => document.querySelector(`.narration-unit[data-unit="${id}"]`);
      node(id).scrollIntoView({ block: 'end' });
      const player = document.querySelector('.narration-capsule').getBoundingClientRect();
      return [id, node(id + 1).getBoundingClientRect().top >= player.top];
    }""")
    assert hidden
    page.click(f'.narration-unit[data-unit="{start}"] .narration-from')
    page.wait_for_function(
        f"document.querySelector('.narration-current')?.dataset.unit === '{start + 1}'", timeout=15000)
    page.wait_for_function(CURRENT_IN_SIGHT, timeout=3000)


# A unit past the middle of the chapter and the next, both on the page.
UNIT_AND_NEXT = """() => {
  const units = JSON.parse(document.querySelector('.narration audio').dataset.sections).flatMap(s => s.paragraphs);
  const shown = u => u && document.querySelector(`.narration-unit[data-unit="${u.id}"]`);
  const i = units.findIndex((u, i) => i >= units.length / 2 && shown(u) && shown(units[i + 1]));
  return [units[i], units[i + 1]].map(u => [u.id, u.start]);
}"""
# Scrolls a unit's top just above the player, so that the next unit is under
# it, or the unit out of sight, just under the player or above the page.
PLACE = """([id, where]) => {
  const box = () => document.querySelector(`.narration-unit[data-unit="${id}"]`).getBoundingClientRect();
  const bottom = document.querySelector('.narration-capsule').getBoundingClientRect().top;
  scrollBy(0, where === 'above the page' ? box().bottom + 10 : box().top - bottom + (where === 'above the player' ? 8 : -8));
  const { top, bottom: end } = box();
  return where === 'above the page' ? end < 0 : top < innerHeight && (top < bottom) === (where === 'above the player');
}"""
CURRENT_IN_SIGHT = """() => {
  const box = document.querySelector('.narration-current').getBoundingClientRect();
  return box.top >= 0 && box.bottom <= document.querySelector('.narration-capsule').getBoundingClientRect().top;
}"""


@pytest.mark.parametrize("where, follows", [("above the player", True), ("under the player", False),
                                            ("above the page", False)])
def test_the_page_follows_only_a_narration_in_sight(player, where, follows):
    page = player(reduced_motion="reduce")
    (current, start), (following, later) = page.evaluate(UNIT_AND_NEXT)
    seek(page, start)
    assert state(page)["unit"] == current
    assert page.evaluate(PLACE, [current, where])
    before = page.evaluate("scrollY")
    seek(page, later)
    assert state(page)["unit"] == following
    if follows:
        assert page.evaluate(CURRENT_IN_SIGHT)
    else:
        assert page.evaluate("scrollY") == before


def test_the_page_follows_a_dragged_slider_on_release(player):
    page = player(reduced_motion="reduce")
    (current, start), (following, later) = page.evaluate(UNIT_AND_NEXT)
    seek(page, start)
    assert page.evaluate(PLACE, [current, "above the player"])
    before = page.evaluate("scrollY")
    page.dispatch_event(".narration-timeline", "pointerdown")
    seek(page, later)
    assert state(page)["unit"] == following
    assert page.evaluate("scrollY") == before
    page.dispatch_event(".narration-timeline", "pointerup")
    page.dispatch_event(".narration-timeline", "change")
    assert page.evaluate(CURRENT_IN_SIGHT)


def test_narrow_screens_wrap_the_timeline(player):
    page = player(viewport={"width": 360, "height": 700})
    layout = page.evaluate("""() => {
      const box = s => document.querySelector(s).getBoundingClientRect();
      const capsule = box('.narration-capsule'), track = box('.narration-track'), time = box('.narration-time');
      return {
        inside: [...document.querySelectorAll('.narration-capsule > *')].every(n => {
          const b = n.getBoundingClientRect(); return !b.width || (b.left >= capsule.left && b.right <= capsule.right); }),
        ownRow: track.bottom <= time.top,
        time: time.width > 0,
        noScroll: document.documentElement.scrollWidth <= innerWidth,
      };
    }""")
    assert all(layout.values()), layout


def test_focus_moves_into_and_out_of_the_player(browser, base):
    page = browser.new_page()
    page.goto(base + FIXTURE)
    page.focus(".narration-toggle")
    page.keyboard.press("Enter")
    assert page.evaluate("document.activeElement.classList.contains('narration-play')"), "Enter focuses Play"
    page.keyboard.press("Escape")
    assert page.evaluate("document.activeElement.classList.contains('narration-toggle')"), "Escape focuses the toggle"
    assert page.is_hidden(".narration-capsule")
    page.close()

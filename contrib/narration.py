#!/usr/bin/env python3
"""Put the narration's audio players in the built book's pages.

For each page it is given, it inserts a block of audio elements right before
<main>, out of the chapter's text, one for each voice whose AUDIO_DIR/<voice>/<name>.mp3
exists, as nix/tts.nix renders them, with the timings of each section from
AUDIO_DIR/<voice>/<name>.json, which must exist with it. A page whose text
was not rendered, like the generated contents page, gets none.

It lives apart from tts.py, which renders the audio, so that changing the
player does not re-render the book.

usage: narration.py SITE PAGE UNITS AUDIO_DIR
"""
import hashlib
import html
import json
import sys
from pathlib import Path

import tts


def block(units, audio_dir, prefix):
    """Return an audio player per rendered voice, each carrying its timings,
    or "" if no voice has the audio.

    The audio is linked from PREFIX, the path from the page to the site root.
    """
    mp3 = tts.name(units) + ".mp3"
    players = [
        player(voice, mp3, prefix)
        for voice in sorted(Path(audio_dir).iterdir())
        if (voice / mp3).exists()
    ]
    if not players:
        return ""
    return '<div class="narration">\n' + "\n".join(players) + "\n</div>"


def player(voice, mp3, prefix):
    """An audio element for the voice's MP3, captioned with the voice's name.
    tts.py writes the MP3's timings last, so an MP3 without them is
    unfinished, and the build fails. The MP3 is linked with the hash of its
    bytes, so that a browser never plays one it cached from another
    rendering of the same text, as by another model."""
    timings = (voice / mp3).with_suffix(".json")
    if not timings.exists():
        sys.exit(f"{voice / mp3} has no timings, {timings.name}")
    sections = html.escape(json.dumps(json.loads(timings.read_text()), separators=(",", ":")))
    return (f'<figure><figcaption>{voice.name}</figcaption>'
            f'<audio controls preload="none" title="{voice.name}" data-voice="{voice.name}"'
            f' data-sections="{sections}"'
            f' src="{prefix}tts/{voice.name}/{mp3}?{digest(voice / mp3)}"></audio></figure>')


def digest(path):
    """The hash of the file's bytes, as linked."""
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def narrate(page, units, audio_dir, prefix):
    """Return the page with its players right before <main>, so that the
    page holds the same units, or unchanged if it has none to add."""
    main = tts.parse(page)
    if not units or main is None:
        return page
    players = block(units, audio_dir, prefix)
    if not players:
        return page
    return page[:main.start] + players + page[main.start:]


def main():
    site, page, units, audio_dir = sys.argv[1:]
    path = Path(site) / page
    prefix = "../" * page.count("/")
    # Bytes, so that line endings in the page's raw HTML stay as they are.
    text = path.read_bytes().decode("utf-8")
    path.write_bytes(
        narrate(text, json.loads(Path(units).read_text()), audio_dir, prefix).encode("utf-8"))


if __name__ == "__main__":
    main()

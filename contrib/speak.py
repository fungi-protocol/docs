#!/usr/bin/env python3
"""Read a unit of text, a heading, paragraph or list item, aloud with Kokoro.

    python3 speak.py TEXT VOICE OUT

reads the text file TEXT to the FLAC file OUT, taking the model from
KOKORO_CONFIG, KOKORO_MODEL and KOKORO_VOICES (a directory of <voice>.pt
files). It lives apart from tts.py so that changes there leave the rendered
units cached.

Kokoro adds random noise to its output, so a fixed seed and one thread make
it repeatable. nix/tts.nix reads units in parallel instead.
"""
import os
import sys
from pathlib import Path

import numpy
import soundfile
import torch
from kokoro import KModel, KPipeline


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    text, voice, out = Path(sys.argv[1]).read_text(), sys.argv[2], sys.argv[3]
    torch.set_num_threads(1)
    model = KModel(repo_id="hexgrad/Kokoro-82M",
                   config=os.environ["KOKORO_CONFIG"], model=os.environ["KOKORO_MODEL"]).eval()
    # The voice's first letter is its language: a for American, b for British
    # English.
    pipeline = KPipeline(lang_code=voice[0], repo_id="hexgrad/Kokoro-82M", model=model)
    pack = torch.load(Path(os.environ["KOKORO_VOICES"]) / (voice + ".pt"), weights_only=True)
    torch.manual_seed(0)
    audio = [a for _, _, a in pipeline(text, voice=pack, speed=1) if a is not None]
    if not audio:
        sys.exit(f"Kokoro read no audio for {text!r} in voice {voice}")
    soundfile.write(out, numpy.concatenate(audio), 24000, format="FLAC")


if __name__ == "__main__":
    main()

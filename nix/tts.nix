{ ... }:
{
  perSystem =
    { pkgs, lib, mathSpeech, ... }:
    let
      # Kokoro's weights, config and voice packs, pinned to one revision of
      # the model repository.
      revision = "f3ff3571791e39611d31c381e3a41a3af07b4987";
      fetchModelFile =
        path: hash:
        pkgs.fetchurl {
          url = "https://huggingface.co/hexgrad/Kokoro-82M/resolve/${revision}/${path}";
          inherit hash;
        };
      config = fetchModelFile "config.json" "sha256-WrsB4kA7ByvwPQT94WBEPiCdeg2tSaQjvhUZa5tDwX8=";
      model = fetchModelFile "kokoro-v1_0.pth" "sha256-SW26EY0aWPXz2y78iNvcIW4Eg/yJ/m5H7h8sU/GK0eQ=";

      # The voices the book is read in. The first, by name, is the default.
      voiceHashes = {
        af_heart = "sha256-CrVwm4/6sZv9hJzRHZj3W2CvdzMlOtDWexI4KhAstP8=";
        am_echo = "sha256-i8/chSvJhftFw5bFYeVx/7kYOTAHH5YvG1DfXJexYeg=";
        bf_emma = "sha256-0KQj3qv0pStPSTGMUXQsVOIbuJu76aEhQed1jdtdpwE=";
        bf_isabella = "sha256-zdTDcAOAUQTR0I+x4FhVyPssaN4kym5x8mSjCqpZ7v0=";
      };
      voices = builtins.attrNames voiceHashes;
      # A directory with one voice's pack, so adding a voice leaves the others
      # cached.
      voicePack =
        voice:
        pkgs.linkFarm "kokoro-voice-${voice}" [
          {
            name = "${voice}.pt";
            path = fetchModelFile "voices/${voice}.pt" voiceHashes.${voice};
          }
        ];

      python =
        (pkgs.python3.override {
          packageOverrides = final: prev: {
            # spaCy's loggers import wandb only for the WandbLogger, which upstream
            # leaves optional. Kokoro never logs to it.
            # https://github.com/explosion/spacy-loggers/blob/v1.0.5/setup.cfg
            spacy-loggers = prev.spacy-loggers.overridePythonAttrs (old: {
              dependencies = lib.remove final.wandb old.dependencies;
            });
          };
        }).withPackages
          (ps: [
            ps.kokoro
            ps.soundfile
            ps.spacy-models.en_core_web_sm
          ]);

      tts = ../contrib/tts.py;

      # A page's units, its headings, paragraphs and list items, as JSON from
      # a derivation that needs only Python and math-speech. Reading it is
      # import from derivation: evaluation waits for the page, which comes from
      # the built book, and needs allow-import-from-derivation.
      unitsJson =
        page:
        pkgs.runCommand "units.json" { nativeBuildInputs = [ pkgs.python3 mathSpeech ]; } ''
          python ${tts} units ${lib.escapeShellArg page} > $out
        '';
      # The same JSON, addressed by its content, so that a change to the page
      # that leaves its units alone, or to the book elsewhere, leaves what is
      # rendered from it cached.
      narrationUnits =
        page:
        builtins.toFile "units.json" (builtins.unsafeDiscardStringContext (builtins.readFile (unitsJson page)));
      units = page: lib.importJSON (narrationUnits page);

      # One derivation per unit and voice, whose inputs are the unit's text,
      # the voice and the speaking script, so edits elsewhere in the book, or
      # in the chapter, leave it cached.
      kokoro =
        voice: text:
        pkgs.runCommand "narration-${voice}-${builtins.substring 0 12 (builtins.hashString "sha256" text)}.flac"
          {
            nativeBuildInputs = [ python ];
            KOKORO_CONFIG = config;
            KOKORO_MODEL = model;
            KOKORO_VOICES = voicePack voice;
            HF_HUB_OFFLINE = "1";
            passAsFile = [ "text" ];
            inherit text;
          }
          ''
            export HOME=$(mktemp -d)
            python ${../contrib/speak.py} $textPath ${voice} $out
          '';

      # Silence as long as the unit would take to read, for tests that need
      # the narration's timings but not its voice. The voice at index i takes
      # 1 + i/4 times as long, so that, as with Kokoro, no two voices share
      # their timings.
      silence =
        voice: text:
        let
          pace = 1 + 0.25 * lib.lists.findFirstIndex (v: v == voice) null voices;
          seconds = lib.max 1.0 (builtins.length (lib.splitString " " text) / 2.5) * pace;
        in
        pkgs.runCommand "silence-${voice}-${builtins.substring 0 12 (builtins.hashString "sha256" text)}.flac"
          { nativeBuildInputs = [ pkgs.ffmpeg ]; }
          ''
            ffmpeg -loglevel error -f lavfi -i anullsrc=r=24000:cl=mono -t ${toString seconds} -f flac $out
          '';

      # The page's units, read by `speak`, joined into one file per voice.
      render =
        speak: page: voice:
        pkgs.runCommand "narration-${voice}-${builtins.substring 0 12 (builtins.hashFile "sha256" (narrationUnits page))}"
          {
            nativeBuildInputs = [
              (pkgs.python3.withPackages (ps: [ ps.soundfile ]))
              pkgs.ffmpeg
            ];
          }
          ''
            python ${tts} join ${narrationUnits page} $out/${voice} ${toString (map (u: speak voice u.text) (units page))}
          '';

      narrationWith =
        speak: pages:
        pkgs.symlinkJoin {
          name = "narration";
          paths = lib.concatMap (page: map (render speak page) voices) pages;
        };
    in
    {
      _module.args = {
        # The narration of these pages of the built book, as <voice>/<name>.mp3, with
        # the timings of each section and unit in <voice>/<name>.json.
        narration = narrationWith kokoro;
        # A page's units as a file addressed by its content.
        inherit narrationUnits;
        silentNarration = narrationWith silence;
      };
    };
}

{ ... }:
{
  perSystem =
    { pkgs, lib, ... }:
    let
      modules = pkgs.importNpmLock.buildNodeModules {
        npmRoot = ../contrib/math-speech;
        inherit (pkgs) nodejs;
      };
      # Reads TeX formulas aloud as words, for contrib/tts.py.
      mathSpeech = pkgs.writeShellScriptBin "math-speech" ''
        export NOTATION=''${NOTATION:-${../notation.json}}
        NODE_PATH=${modules}/node_modules exec ${pkgs.nodejs}/bin/node ${../contrib/math-speech}/math_speech.js "$@"
      '';
      # The KaTeX math-speech checks notation with.
      katex = (lib.importJSON ../contrib/math-speech/package.json).dependencies.katex;
    in
    {
      _module.args.mathSpeech = mathSpeech;
      checks.notation = pkgs.runCommand "notation" { nativeBuildInputs = [ mathSpeech ]; } "math-speech --check && touch $out";
      # The KaTeX that renders the book, inside mdbook-katex's katex crate, is
      # the one math-speech checks notation with.
      checks.katex-version = pkgs.runCommand "katex-version" { } ''
        for js in $(find ${pkgs.mdbook-katex.cargoDeps}/ -path "*/katex-*/vendor/katex.min.js"); do
          grep -q 'version:"${katex}"' "$js" || { echo "$js is not KaTeX ${katex}"; exit 1; }
          touch $out
        done
        test -e $out || { echo "mdbook-katex vendors no KaTeX"; exit 1; }
      '';
    };
}

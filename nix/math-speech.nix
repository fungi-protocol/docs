{ ... }:
{
  perSystem =
    { pkgs, ... }:
    let
      modules = pkgs.importNpmLock.buildNodeModules {
        npmRoot = ../contrib/math-speech;
        inherit (pkgs) nodejs;
      };
    in
    {
      # Reads TeX formulas aloud as words, for contrib/tts.py.
      _module.args.mathSpeech = pkgs.writeShellScriptBin "math-speech" ''
        NODE_PATH=${modules}/node_modules exec ${pkgs.nodejs}/bin/node ${../contrib/math-speech}/math_speech.js "$@"
      '';
    };
}

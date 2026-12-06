{ ... }:
{
  perSystem =
    { pkgs, mmdc, mathSpeech, ... }:
    {
      devShells.default = pkgs.mkShell {
        packages = [ mmdc mathSpeech ] ++ (with pkgs; [
          mdbook
          mdbook-graphviz
          mdbook-katex
          graphviz
          (python3.withPackages (ps: [ ps.hypothesis ps.pytest ps.pyyaml ]))
        ]);
      };
    };
}

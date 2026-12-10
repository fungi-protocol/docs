{
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";
    flake-parts.url = "github:hercules-ci/flake-parts";
  };

  outputs =
    inputs:
    inputs.flake-parts.lib.mkFlake { inherit inputs; } {
      systems = [
        "aarch64-darwin"
        "aarch64-linux"
        "x86_64-linux"
      ];

      imports = [
        ./nix/math-speech.nix
        ./nix/mermaid.nix
        ./nix/preprocessors.nix
        ./nix/site.nix
        ./nix/devshell.nix
        ./nix/spellcheck.nix
        ./nix/tts.nix
        ./nix/apps/validate-commits
      ];
    };
}

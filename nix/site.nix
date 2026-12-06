{ ... }:
{
  perSystem =
    {
      pkgs,
      lib,
      fontconfig,
      mathSpeech,
      mermaidSvgs,
      narration,
      narrationUnits,
      ...
    }:
    let
      # The markdown the book's chapters come from.
      markdown = [
        ../README.md
      ]
      ++ lib.filter (f: lib.hasSuffix ".md" (toString f)) (lib.filesystem.listFilesRecursive ../docs);

      # Only what the book is built from, so that changes to the nix files,
      # the narration scripts, the tests or the spelling dictionaries do not
      # rebuild it.
      src = lib.fileset.toSource {
        root = ../.;
        fileset = lib.fileset.unions [
          ../README.md
          ../book.toml
          ../docs
          ../theme
          ../contrib/book.py
          ../contrib/mermaid_ssr.py
        ];
      };

      # The book.
      book = pkgs.stdenvNoCC.mkDerivation {
        name = "fungi-docs";
        inherit src;

        nativeBuildInputs = with pkgs; [
          mdbook
          mdbook-graphviz
          mdbook-katex
          graphviz
          (python3.withPackages (ps: [ ps.pyyaml ]))
        ];

        MERMAID_SVG_DIR = mermaidSvgs markdown;

        buildPhase = ''
          export FONTCONFIG_FILE=${fontconfig}
          python3 contrib/book.py .
          mdbook build -d $out
        '';

        dontInstall = true;
      };

      # The pages read aloud, those of the introduction and the chapters, as
      # contrib/book.py names them, relative to the site root. Reading them is
      # import from derivation, as is reading their units in nix/tts.nix.
      pages = lib.importJSON (
        pkgs.runCommand "pages.json" { nativeBuildInputs = [ (pkgs.python3.withPackages (ps: [ ps.pyyaml ])) ]; }
          ''
            python3 ${../contrib/book.py} --pages ${src} > $out
          ''
      );

      # The `pages` in the built book `b`. Reading the units from them makes
      # evaluation wait for the book.
      pagesIn = b: map (page: "${b}/${page}");

      # The book with an audio player on each narrated page. The players are
      # added to the built pages, which hold the text as it is narrated.
      siteWith =
        { narration }:
        let
          audio = narration (pagesIn book pages);
        in
        pkgs.runCommand "fungi-docs" { nativeBuildInputs = [ pkgs.python3 ]; } ''
          export PYTHONPATH=${../contrib}
          cp -r ${book} $out
          chmod -R u+w $out
          ${lib.concatMapStrings (page: ''
            python3 ${../contrib/narration.py} $out ${lib.escapeShellArg page} ${narrationUnits "${book}/${page}"} ${audio}
          '') pages}
          cp -rL ${audio} $out/tts
        '';

      site = siteWith { inherit narration; };
    in
    {
      checks = {
        inherit site;
        book =
          pkgs.runCommand "book-tests"
            { nativeBuildInputs = [ mathSpeech (pkgs.python3.withPackages (ps: [ ps.hypothesis ps.pytest ps.pyyaml ])) ]; }
            ''
              cd ${../contrib}
              pytest -p no:cacheprovider
              touch $out
            '';
        # lychee loads CA certificates to build its HTTP client even with --offline.
        links = pkgs.runCommand "links" { nativeBuildInputs = [ pkgs.lychee pkgs.cacert ]; } ''
          # The site is served from /docs/, so a link from the root leaves it.
          mkdir root && ln -s ${site} root/docs
          # The 404 page needs <base href="/docs/"> for browsers to find its assets.
          # Lychee does not check this, so verify it separately.
          grep -qF '<base href="/docs/">' root/docs/404.html
          lychee --offline --include-fragments --no-progress --root-dir $PWD/root root/docs
          touch $out
        '';
      };

      packages = {
        inherit site;
        narration = narration (pagesIn book pages);
        default = site;
      };
    };
}

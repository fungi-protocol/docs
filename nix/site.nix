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
      silentNarration,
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
          ../notation.json
          ../theme
          ../contrib/book.py
          ../contrib/mermaid_ssr.py
        ];
      };

      # The book, with `extra` chapters added at the end of its index.
      book =
        extra:
        pkgs.stdenvNoCC.mkDerivation {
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
            ${lib.concatMapStrings (f: ''
              cp ${f} docs/${baseNameOf f}
              echo "* [${baseNameOf f}](${baseNameOf f})" >> docs/index.md
            '') extra}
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

      # The book with an audio player on each narrated page: those of the
      # chapters, and one for each of the `extra` files. The players are added
      # to the built pages, which hold the text as it is narrated.
      siteWith =
        {
          narration,
          extra ? [ ],
        }:
        let
          b = book extra;
          narrated = pages ++ map (f: lib.removeSuffix ".md" (baseNameOf f) + ".html") extra;
          audio = narration (pagesIn b narrated);
        in
        pkgs.runCommand "fungi-docs" { nativeBuildInputs = [ pkgs.python3 ]; } ''
          export PYTHONPATH=${../contrib}
          cp -r ${b} $out
          chmod -R u+w $out
          ${lib.concatMapStrings (page: ''
            python3 ${../contrib/narration.py} $out ${lib.escapeShellArg page} ${narrationUnits "${b}/${page}"} ${audio}
          '') narrated}
          cp -rL ${audio} $out/tts
        '';

      site = siteWith { inherit narration; };

      # axe-core, the accessibility engine, for the player check only.
      axe = pkgs.fetchzip {
        url = "https://registry.npmjs.org/axe-core/-/axe-core-4.14.1.tgz";
        hash = "sha256-tQAUrNS7wjTaawUcHiSxFmRl7GkJ9vr2740iiTtdIBk=";
      };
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
        # The player, driven by a browser over the book narrated in silence,
        # with a chapter of every construct the narration reads.
        player =
          pkgs.runCommand "player"
            {
              nativeBuildInputs = [
                pkgs.darkhttpd
                mathSpeech
                (pkgs.python3.withPackages (ps: [ ps.playwright ps.pytest ]))
              ];
              NARRATED_SITE = siteWith {
                narration = silentNarration;
                extra = [ ../contrib/test_player.md ];
              };
              NARRATED = pages;
              AXE = "${axe}/axe.min.js";
              PLAYWRIGHT_BROWSERS_PATH = pkgs.playwright-driver.browsers;
              PLAYWRIGHT_SKIP_VALIDATE_HOST_REQUIREMENTS = "1";
              __darwinAllowLocalNetworking = true;
            }
            ''
              export HOME=$(mktemp -d) FONTCONFIG_FILE=${fontconfig}
              cd ${../contrib}
              pytest -p no:cacheprovider test_player.py
              touch $out
            '';
      };

      packages = {
        inherit site;
        narration = narration (pagesIn (book [ ]) pages);
        default = site;
      };
    };
}

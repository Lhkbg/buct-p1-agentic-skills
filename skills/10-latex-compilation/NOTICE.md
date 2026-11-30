# Third-party notices and license compliance

This Skill is an independent Python implementation. No source code, templates, logos, binaries, test cases or substantial text were copied from the researched repositories. Only general methods were studied: structured root discovery, file-stack diagnostics, bounded rebuilds, dependency records, untrusted-input handling and deterministic-build options.

Research snapshots were taken on 2026-11-30 at these commits:

| Project | Commit | License verified | Use in this Skill |
|---|---|---|---|
| James-Yu/LaTeX-Workshop | `b0e7d024dff985d3f4047fc5f9b1f6a1b4be6b4c` | MIT, repository `LICENSE.txt` | Concepts only; no VS Code integration or TypeScript code included |
| tectonic-typesetting/tectonic | `d2224d9ba4185f952fd3d982eccd1f444dbdf895` | MIT for Tectonic; its license notes varied licenses in derived system elements | Documentation concepts only; no Tectonic code, bundle or derived components included |
| latex-lsp/texlab | `e4cae29a052a81820c07b3ab544ee699134bf084` | GPL-3.0 | Concepts only; no Rust/LSP source copied or linked |

Upstream license pages:

- https://github.com/James-Yu/LaTeX-Workshop/blob/master/LICENSE.txt
- https://github.com/tectonic-typesetting/tectonic/blob/master/LICENSE
- https://github.com/latex-lsp/texlab/blob/master/LICENSE

Because no upstream code or substantial protected expression is redistributed here, this bundle does not incorporate MIT notice text or GPL-covered code. If future development copies or adapts upstream code, the applicable copyright/license notices and, for GPL-covered derivatives, source and copyleft obligations must be reviewed before distribution. The synthetic TeX/Bib fixtures are original and contain no external scientific claims.

Detailed evidence, advantages, limitations and adopted design optimizations are in the separate `review/github-research.md`; that report is not part of the runtime Skill bundle.

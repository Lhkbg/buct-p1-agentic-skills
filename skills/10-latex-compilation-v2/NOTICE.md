# Third-party notices and license compliance

This Skill is an independent Python implementation. No source code, templates, logos, binaries, official test cases or substantial protected text were copied from the researched repositories. Only general methods were studied: structured root discovery, file-stack diagnostics, bounded rebuilds, dependency records, untrusted-input handling, deterministic-build options, structured diagnostics, conservative staging and source-difference review.

The v1 research snapshots were taken on 2026-11-30:

| Project | Commit | License verified in v1 research | Use in this Skill |
|---|---|---|---|
| James-Yu/LaTeX-Workshop | `b0e7d024dff985d3f4047fc5f9b1f6a1b4be6b4c` | MIT, repository `LICENSE.txt` | Concepts only; no VS Code integration or TypeScript code included |
| tectonic-typesetting/tectonic | `d2224d9ba4185f952fd3d982eccd1f444dbdf895` | MIT for Tectonic; its license notes varied licenses in derived system elements | Documentation concepts only; no Tectonic code, bundle or derived components included |
| latex-lsp/texlab | `e4cae29a052a81820c07b3ab544ee699134bf084` | GPL-3.0 | Concepts only; no Rust/LSP source copied or linked |

The v2 research on 2026-12-02 additionally studied official documentation or repository sources for latexmk, arara, ChkTeX, texlogsieve, latexdiff, latexpand, arxiv-latex-cleaner and the CTAN snapshot package. Those projects are not runtime dependencies and no upstream code or fixture was imported. No new license identifier is asserted where the v2 research did not independently verify it.

Upstream project/documentation links are recorded in the package-external `review/github-research-v2.md`. Because no upstream code or substantial protected expression is redistributed here, this bundle does not incorporate their notice texts or licensed source. If future development copies or adapts upstream code, the applicable copyright and license obligations must be reviewed before distribution. The synthetic TeX/Bib/BST fixtures are original and contain no external scientific claims.

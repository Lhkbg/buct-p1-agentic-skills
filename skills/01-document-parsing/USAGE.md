# Scientific PDF evidence parser — usage

## Purpose and boundary

This package converts one or more **actual supplied PDFs** into ordered, editable text plus JSON evidence anchors. Its main optimization is deterministic two-column reading order with page/bounding-box provenance. It also inventories headings, captions, formula candidates, table candidates, references, running headers/footers, empty pages, uncertainties, and partial failures. It does not answer a scientific question until the Agent reads the case task and the extracted evidence.

Closest non-use cases: ordinary web research without a supplied document; summarizing an already clean text when no layout, citation anchor, or document audit is needed; semantic mathematical proof or scientific interpretation of figures.

## Files

- `SKILL.md`: Agent operating procedure and task-specific completion rules.
- `scripts/parse_pdf.py`: standalone PDF parser; Python standard library plus Poppler, optional Tesseract.
- `scripts/run_case.py`: dynamic case/material discovery, early result checkpoints, and output-contract preservation.
- `scripts/finalize_result.py`: task-result merge and evidence-anchor verification.
- `references/method.md`: algorithms, coordinate conventions, schemas, and limits.
- `references/dependencies.md`: required/optional tools, versions, fallback behavior, and exits.
- `examples/synthetic/`: explicitly synthetic, self-generating minimal invocation; not a benchmark case or formal result.
- `NOTICE.md`: upstream research attribution; no upstream source code is bundled.

## Default platform invocation

The evaluator's normal paths are defaults, so no path rewriting is needed:

```bash
export SKILL_DIR=/skills/weekly-skill
python3 "$SKILL_DIR/scripts/run_case.py"
```

The script reads `/input/case.json`, `/input/task.md`, `/input/output_contract.json` when present (otherwise `case.json.output_contract`), and every actual file below `/input`. It writes checkpoints and editable artifacts below `/app/output`, with intermediate files below `/app/work`.

For a non-platform invocation, all paths are explicit:

```bash
python3 scripts/run_case.py \
  --input-dir ./case-input --work-dir ./work --output-dir ./output \
  --ocr auto --language eng --render-pages first
```

`--render-pages` accepts `first`, a comma-separated list such as `1,3`, or an empty string. Each PDF has its own collision-resistant output directory based on its name and content digest.

After parsing, the Agent must read the real `task.md` and `document.json`, complete the requested answer/translation/extraction in a new JSON object, and run:

```bash
python3 scripts/finalize_result.py /app/output/result.json /app/work/task_result.json \
  --status success --reason "Completed from cited material; see residual uncertainty"
```

Use `--status partial`, `unable_to_determine`, `refused`, or `failed` when warranted. The finalizer rejects fabricated/misspelled evidence quotes, unknown line/block anchors, and boxes outside their cited anchors instead of silently accepting them.

## Standalone PDF invocation

```bash
python3 scripts/parse_pdf.py ./paper.pdf ./parsed \
  --ocr auto --language eng --render-pages first --timeout 120
```

Outputs:

| File | Editable purpose |
|---|---|
| `document.json` | Full pages, lines, blocks, tables, formula candidates, references, confidence, roles, and provenance |
| `document.md` | Human/LLM-editable ordered extraction with HTML-comment evidence anchors |
| `blocks.jsonl` | One processing-friendly block per line |
| `tables.json` | Candidate rows and cells; unresolved merges remain explicit |
| `manifest.json` | Source SHA-256, local tool versions, status, statistics, previews, uncertainty |
| `previews/*.png` | Optional page renders for visual inspection |
| `failure.json` | Fatal diagnostic when parsing could not complete |

Within the runtime workflow these are copied under `/app/output/parsed/`, while `result.json` retains `case_id`, the **entire original** `output_contract`, dynamically discovered contract fields, `status`, `status_reason`, `documents`, `sources`, `evidence`, `uncertainty`, and sequential `change_records`.

## OCR and degraded operation

Native text is always attempted first. `--ocr auto` only targets empty pages; `--ocr always` replaces display lines with OCR lines and preserves native lines under `native_lines_preserved`; `--ocr never` disables OCR. Tesseract languages must already be installed (inspect with `tesseract --list-langs`). Chinese documents commonly need `chi_sim+eng`, but availability must be checked rather than assumed.

If Tesseract or `pdftoppm` is absent, the parser still returns native results and marks empty pages as partial/OCR-unavailable. Corrupt or password-protected PDFs and absent Poppler tools produce a nonzero exit and `failure.json` where possible. A valid PDF with no text layer is a **partial result**, not a fabricated successful OCR result.

## Self-checks and maintenance

1. Check `manifest.json` for actual tool versions and input hash.
2. Inspect `statistics`: unexpected empty pages, zero body lines, or very few blocks require visual review.
3. Compare multi-column order and all table/formula candidates against rendered pages before using them in an answer.
4. Keep running headers/footers for audit even though they are excluded from body order.
5. Treat table merges, multi-level headers, cross-page continuations, and LaTeX as unresolved unless separately verified; never infer unreported scientific values.
6. Changes should pin/document dependency versions, re-run the normal and failure examples, inspect a fresh render, and update `references/method.md` when heuristic thresholds change.

## Important limits

The layout heuristic primarily detects one- and two-column scientific pages, not arbitrary magazines or every three-column layout. It does not perform neural layout detection, semantic figure interpretation, scientific table validation, true MathML/LaTeX reconstruction, or guaranteed cross-page table merging. Repeated-header detection needs recurrence in page-edge zones and may fail on irregular headers, single-page files, or page-number-only footers. Encoding-damaged PDFs can remain garbled. OCR quality depends on local language data, resolution, orientation, and scan quality. These limitations are intentionally emitted as uncertainty instead of being filled by plausible text.

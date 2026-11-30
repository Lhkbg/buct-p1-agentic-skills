---
name: evidence-anchored-pdf-parsing
description: Parse supplied scientific PDF articles into ordered, editable chapters/blocks with page and bounding-box evidence, especially two-column papers, captions, formulas, tables, references, headers/footers, or scanned pages needing OCR. Use for PDF-based reading, translation, question answering, extraction, verification, or knowledge structuring that must cite original document locations. Do not use for ordinary web research without supplied documents or for summarizing clean plain text when no PDF layout parsing or document evidence audit is requested.
---

# Evidence-anchored scientific PDF parsing

Optimize reading order and provenance first; perform the case's scientific reading task second. Never use example text, a filename, a topic label, or prior knowledge as a substitute for supplied material.

## Runtime workflow

1. **Read the real case before parsing.** Read `/input/case.json`, `/input/task.md`, every listed/actual material, and `output_contract.json` if present (otherwise `case.json.output_contract`). Do not assume fixed contract or answer fields. Inventory actual PDFs rather than trusting metadata. Begin an honest partial result early.
2. **Run the deterministic workflow.** With this Skill installed as `SKILL_DIR` (normally `/skills/weekly-skill`):

   ```bash
   python3 "$SKILL_DIR/scripts/run_case.py"
   ```

   Defaults read `/input`, work under `/app/work`, and write `/app/output`. For OCR language selection, first inspect `tesseract --list-langs`; rerun, for example, with `--language chi_sim+eng` only when installed. The workflow parses every discovered PDF, keeps per-file hashes and local tool versions, renders a first-page preview, and preserves partial artifacts after errors. See `USAGE.md` and `references/dependencies.md` for flags and exits.
3. **Inspect the actual parsed documents.** Read `/app/output/result.json`, then each copied `document.json` and editable `document.md`. Use `blocks.jsonl` for processing and `tables.json` for cell candidates. Within each page, body lines follow `reading_order`; running headers/footers remain separately flagged rather than deleted. Every substantive result must retain source path, PDF page, line/block ID, and bounding box when available.
4. **Visually verify high-risk structures.** Read generated previews. If a selected page lacks a preview, render the actual source with `pdftoppm -f PAGE -l PAGE -singlefile -r 160 -png INPUT OUTPUT_PREFIX`. Check gutter boundaries, cross-column spans, caption continuation, table cells, formula symbols/numbers, and pages with OCR warnings. OCR is optional: missing tools or empty OCR output must remain an explicit limitation, never imagined text. Raw formula candidates are not LaTeX; merged table cells and multi-level headers are unresolved unless independently verified.
5. **Perform only the requested task.** Use the real `task.md` to answer, translate, extract, verify, or structure knowledge. Preserve exact wording where requested; clearly separate translation/interpretation from source quotes. Do not silently repair apparent source errors. State `not reported`, `unable to determine`, conflicting evidence, unreadable regions, and unresolved structures explicitly. Do not fabricate DOI, values, citations, table merges, OCR characters, or a complete answer from partial pages.
6. **Create a task-result JSON and validate evidence.** Save the task-specific object under `/app/work`, then merge it:

   ```bash
   python3 "$SKILL_DIR/scripts/finalize_result.py" \
     /app/output/result.json /app/work/task_result.json \
     --status success --reason "Completed from the supplied material; see uncertainty"
   ```

   `evidence` should be a list of objects with `source_path`, `page`, `line_id` or `block_id`, `bbox`, and verbatim `quote`. The finalizer rejects unknown anchors, non-verbatim anchored quotes, and evidence boxes outside their source anchors. Use `--status partial`, `unable_to_determine`, `refused`, or `failed` when appropriate, with a concrete reason and human-takeover location. A valid parse alone does not prove the scientific task is complete.
7. **Final self-check.** Confirm final `/app/output/result.json` has the unchanged `case_id`, complete original `output_contract` plus all dynamically discovered fields, honest `status`/`status_reason`, `documents`, hashed `sources`, resolved `evidence`, `uncertainty`, and appended `change_records`. Confirm editable results exist under `/app/output` and every key claim is supported by retained anchors. Do not claim official benchmark, baseline-gain, or OCR success unless it actually ran.

For standalone use or examples, follow `USAGE.md` and `examples/synthetic/EXAMPLE.md`. The synthetic example is not a formal case and must never be used to supply an official answer. Method thresholds and output details are in `references/method.md`.

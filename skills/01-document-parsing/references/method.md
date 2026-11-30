# Method, schemas, and review checkpoints

## Design invariant

Extract first, interpret second. Original words and coordinates are retained; normalization is only used to detect recurring running matter, not to replace source text. No task label, filename, or example supplies scientific content.

## Evidence coordinates

- Page numbers are one-based PDF page indices, not guessed printed page labels.
- Every line has `page` through its containing page, a stable `pNNNN-bNNNN` reading ID or `pNNNN-sNNNN` source ID, and `bbox=[x0,y0,x1,y1]` in PDF points, origin at the **top left** as emitted by `pdftotext -bbox-layout`.
- A body line has `reading_order`, `column`, `block_id`, `kind`, words and per-word boxes. Running headers/footers remain in the page with `excluded_from_body=true` and `reading_order=null`.
- A block stores `line_ids`, its union bounding box, exact extracted `text` with line boundaries, section path, and kind. `blocks.jsonl` and Markdown derive from the same objects.
- An evidence object for final answers preferably contains `source_path`, `page`, `line_id` or `block_id`, `bbox`, and an exact `quote`. `finalize_result.py` resolves IDs against the copied actual document, verifies quotes as verbatim substrings, and requires any supplied anchor-specific box to lie within that anchor (0.75-point numerical tolerance).

## Reading-order procedure

1. Extract word/line boxes with Poppler; XML entity decoding preserves Unicode and special characters delivered by the PDF text layer.
2. Normalize case/whitespace and mask digit runs **only for matching**. Mark repeated lines in the top/bottom 12% zones when they occur on at least half of pages (minimum two distinct pages; no rule fires on a single page).
3. Split vertically at span lines crossing the page-central gutter region (including centered subtitles narrower than the full text width). In each intervening band, evaluate central gutter candidates from the 10th/90th percentile line edges. Require two populated sides, a real whitespace gap, outer-page coverage, and vertical overlap. Read the left group top-to-bottom, then the right; otherwise read the band top-to-bottom. Span lines remain separators.
4. Group neighboring lines by column, kind, and vertical gap. Heading numbering determines section depth; a References/Bibliography heading changes subsequent reference handling. Each newly numbered reference starts a new block.
5. Preserve extracted line boundaries in JSON and Markdown. No spelling correction, dehyphenation, claim repair, or hidden reflow is performed.

This is explainable and dependency-light, but the geometric rules can fail on rotated text, overlapping objects, asymmetric layouts, side notes, or more than two columns. Inspect `previews/` before high-stakes use.

## Structure extraction

### Front matter and abstract

On page one, up to twelve blocks before the next section are exposed as `front_matter_candidates`; the first is a title candidate and remaining blocks may contain authors, affiliations, dates, or other front matter. Blocks under an `Abstract`/`摘要` section path are listed as `abstract_blocks`. These are review candidates, not externally validated bibliographic metadata, and their original blocks remain unchanged.

### Captions and footnotes

`Figure/Fig/Table/Scheme/Chart` and `图/表` prefixes produce caption kinds. Marker-based footnotes are candidates, not a claim of complete footnote semantics. Cross-page continuation and caption-to-image semantic association are not asserted.

### Formulas

A formula candidate requires mathematical characters/operators and an equation number, including the common case where Poppler splits the number onto another same-block line. Output retains `raw_text_verbatim`, `formula_number`, and line anchors. `latex` is deliberately `null`; `structure_status=raw_text_only_not_semantic_latex`. Greek letters/operators already present in extracted Unicode are not transliterated.

### Tables

A table caption starts a bounded candidate scan. Pipe rows and multiword rows with large geometric gaps can form cells. Every cell stores row/column and, when geometrically available, a box. All candidates remain `status=partial`; `merge_status` and `header_levels` are `unresolved`. A caption without at least two detected tabular rows is retained as an unresolved candidate with an explanation. Raw lines remain available even when cell reconstruction fails.

### References

References follow an explicit heading and use marker-aware block splitting. Each retains its page/block/box and exact extracted text. No DOI completion, external consolidation, or author/title inference is performed.

## Runtime result behavior

`run_case.py` discovers contract names at runtime. A standalone `output_contract.json` takes precedence over `case.json.output_contract`; the complete original object is retained under `output_contract`. If it is a schema with `properties`, those property names are initialized as null. Otherwise direct non-metadata keys are initialized as null. The Agent must populate only fields relevant to the actual task, without inventing fixed case fields. The early checkpoint is updated after every PDF.

Suggested evidence list entry:

```json
{
  "source_path": "paper.pdf",
  "page": 2,
  "line_id": "p0002-b0007",
  "bbox": [54.0, 121.0, 270.0, 131.0],
  "quote": "exact extracted words"
}
```

Use real values from generated `document.json`; the illustrative numbers above are not a document result. Unsupported or unreported content belongs in `uncertainty`, not in a constructed quote. `change_records` append meaningful parse/edit/finalize actions, not fabricated timings or benchmark scores.

## Status and failure policy

- `success`: requested operation completed with evidence; residual limitations may still be listed.
- `partial`: some requested material, pages, structures, or contract fields remain incomplete; reason and takeover artifacts are explicit.
- `unable_to_determine`: evidence is present but insufficient for the task judgment.
- `refused`: the task requests something impermissible; unrelated parsed material can remain.
- `failed`: required input/tool failure prevented a usable result.

Standalone fatal exits: 2 missing/invalid input or rendering arguments, 3 missing executable, 4 `pdfinfo`/timeout failure, 5 extraction/render failure, 6 output or conversion error. A valid empty-text PDF exits 0 with `partial`, because an honest partial artifact is useful. `run_case.py` exits nonzero when no document is usable; OCR unavailability never becomes a fabricated full success.

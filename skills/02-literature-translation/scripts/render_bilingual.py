#!/usr/bin/env python3
"""Render editable paragraph-aligned Markdown without dropping or reordering IDs.

This renderer deliberately refuses mismatched ID sets. Run translation_qa.py for
full literal and lexical checks. Only Python's standard library is required.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any


def load(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def unique_rows(data: Any, text_key: str) -> dict[str, dict[str, Any]]:
    if not isinstance(data, dict) or not isinstance(data.get("segments"), list):
        raise ValueError("Expected an object with a segments array")
    result: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(data["segments"]):
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"]:
            raise ValueError(f"Invalid segment id at row {index}")
        if row["id"] in result:
            raise ValueError(f"Duplicate segment id: {row['id']}")
        if not isinstance(row.get(text_key), str) or not row[text_key].strip():
            raise ValueError(f"Empty/non-string {text_key} at {row['id']}")
        result[row["id"]] = row
    return result


def location(row: dict[str, Any]) -> str:
    parts = [f"segment_id={row['id']}"]
    for key in ("page_start", "page_end", "section", "kind", "continues_from"):
        if key in row:
            parts.append(f"{key}={row[key]}")
    if "source_block_ids" in row:
        parts.append("source_block_ids=" + ",".join(str(x) for x in row["source_block_ids"]))
    if "locator" in row:
        parts.append("locator=" + json.dumps(row["locator"], ensure_ascii=False, sort_keys=True))
    return "; ".join(parts)


def render(source_data: Any, translation_data: Any, glossary_data: Any, title: str) -> str:
    sources = unique_rows(source_data, "source")
    translations = unique_rows(translation_data, "translation")
    if sources.keys() != translations.keys():
        missing = sorted(sources.keys() - translations.keys())
        extra = sorted(translations.keys() - sources.keys())
        raise ValueError(f"ID set mismatch; missing={missing}, extra={extra}")
    source_text = json.dumps(source_data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    lines = [
        f"# {title}", "",
        "Each translation is keyed to the source segment. Page and block locators are evidence metadata, not inferred page numbers.",
        f"Source-map canonical SHA-256: `{hashlib.sha256(source_text).hexdigest()}`", "",
        "## Bilingual segments", "",
    ]
    for segment_id, source in sources.items():
        target = translations[segment_id]
        lines.extend([
            f"### {segment_id}", "",
            f"**Evidence:** {location(source)}", "",
            "**Source**", "", source["source"], "",
            "**Translation**", "", target["translation"], "",
        ])
        notes = target.get("translation_basis", [])
        if isinstance(notes, str):
            notes = [notes]
        if notes:
            lines.extend(["**Translation basis**", ""])
            lines.extend(f"- {note}" for note in notes)
            lines.append("")
        else:
            lines.extend(["**Translation basis:** Not recorded; human review required for this segment.", ""])
    if glossary_data is not None:
        if not isinstance(glossary_data, dict) or not isinstance(glossary_data.get("terms"), list):
            raise ValueError("Invalid glossary")
        lines.extend(["## Terminology ledger", "", "| Status | Source | Locked/proposed target | Evidence segments | Notes |", "|---|---|---|---|---|"])
        for term in glossary_data["terms"]:
            status = term.get("status", "locked")
            evidence = term.get("evidence_segment_ids", term.get("segment_ids", []))
            if not isinstance(evidence, list):
                evidence = [evidence]
            values = [status, term.get("source", ""), term.get("target", ""), ", ".join(map(str, evidence)), term.get("notes", "Not reported")]
            values = [str(value).replace("|", "\\|").replace("\n", " ") for value in values]
            lines.append("| " + " | ".join(values) + " |")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--translation", required=True)
    parser.add_argument("--glossary")
    parser.add_argument("--title", default="Bilingual scientific literature translation")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        text = render(load(args.source), load(args.translation), load(args.glossary) if args.glossary else None, args.title)
        target = Path(args.output)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print(f"Wrote aligned bilingual Markdown: {target}")
        return 0
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"Render failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Merge a task-specific JSON result while preserving case metadata and checking anchors."""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import re
import sys

PROTECTED = {"case_id", "output_contract", "sources", "change_records", "workflow_version", "output_contract_source"}


def load_object(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


def atomic_write(path: Path, value: dict) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def validate_evidence(result: dict, output_dir: Path) -> list[str]:
    anchors = {}
    pages = {}
    for document in result.get("documents", []):
        relative = document.get("structured_json")
        if not relative:
            continue
        path = output_dir / relative
        try:
            parsed = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        source_path = document.get("source_path")
        page_numbers = set()
        for page in parsed.get("pages", []):
            page_numbers.add(page.get("page"))
            for line in page.get("lines", []):
                anchors[(source_path, line.get("id"))] = (line.get("text", ""), line.get("bbox"))
            for block in page.get("blocks", []):
                anchors[(source_path, block.get("id"))] = (block.get("text", ""), block.get("bbox"))
        pages[source_path] = page_numbers
    problems = []
    for index, evidence in enumerate(result.get("evidence", [])):
        prefix = f"evidence[{index}]"
        if not isinstance(evidence, dict):
            problems.append(prefix + " must be an object")
            continue
        source = evidence.get("source_path")
        identifiers = [evidence.get(k) for k in ("line_id", "block_id") if evidence.get(k)]
        if not identifiers and not (source and evidence.get("page") and evidence.get("bbox")):
            problems.append(prefix + " needs line_id/block_id or source_path+page+bbox")
            continue
        matched_texts, matched_boxes = [], []
        for identifier in identifiers:
            key = (source, identifier)
            if key not in anchors:
                problems.append(prefix + f" has unknown anchor {source!r} {identifier!r}")
            else:
                text, anchor_box = anchors[key]
                matched_texts.append(text)
                if anchor_box:
                    matched_boxes.append(anchor_box)
        page = evidence.get("page")
        if page is not None and (source not in pages or page not in pages[source]):
            problems.append(prefix + f" has unknown page {page!r} for {source!r}")
        bbox = evidence.get("bbox")
        bbox_valid = isinstance(bbox, list) and len(bbox) == 4 and all(
            isinstance(x, (int, float)) and not isinstance(x, bool) for x in bbox)
        if bbox is not None and (not bbox_valid or bbox[0] > bbox[2] or bbox[1] > bbox[3]):
            problems.append(prefix + " has invalid bbox [x0,y0,x1,y1]")
        elif bbox is not None and matched_boxes:
            tolerance = 0.75
            contained = any(outer[0] - tolerance <= bbox[0] and outer[1] - tolerance <= bbox[1] and
                            outer[2] + tolerance >= bbox[2] and outer[3] + tolerance >= bbox[3]
                            for outer in matched_boxes)
            if not contained:
                problems.append(prefix + " bbox lies outside its source anchor")
        quote = evidence.get("quote")
        if quote and matched_texts and not any(quote in text for text in matched_texts):
            problems.append(prefix + " quote is not a verbatim substring of its anchor")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("result", type=Path, help="existing /app/output/result.json")
    ap.add_argument("task_result", type=Path, help="JSON object created from actual task.md and parsed evidence")
    ap.add_argument("--status", choices=("success", "partial", "unable_to_determine", "refused", "failed"))
    ap.add_argument("--reason")
    args = ap.parse_args(argv)
    try:
        result_path = args.result.resolve()
        result = load_object(result_path)
        payload = load_object(args.task_result.resolve())
        if PROTECTED & payload.keys():
            raise ValueError("task result may not replace protected fields: " + ", ".join(sorted(PROTECTED & payload.keys())))
        merged = copy.deepcopy(result)
        merged["task_result"] = copy.deepcopy(payload.get("task_result", payload))
        for key, value in payload.items():
            if key in {"task_result", "status", "status_reason", "uncertainty", "evidence"}:
                continue
            merged[key] = copy.deepcopy(value)
        if isinstance(payload.get("uncertainty"), list):
            merged["uncertainty"] = list(dict.fromkeys(list(merged.get("uncertainty", [])) + payload["uncertainty"]))
        if "evidence" in payload:
            if not isinstance(payload["evidence"], list):
                raise ValueError("evidence must be a list")
            merged["evidence"] = copy.deepcopy(payload["evidence"])
        merged["status"] = args.status or payload.get("status") or "success"
        merged["status_reason"] = args.reason or payload.get("status_reason") or "task-specific result merged; see uncertainty for limitations"
        merged["output_contract"] = copy.deepcopy(result.get("output_contract", {}))
        merged["case_id"] = result.get("case_id")
        merged["sources"] = copy.deepcopy(result.get("sources", []))
        merged["change_records"] = copy.deepcopy(result.get("change_records", []))
        merged["change_records"].append({"sequence": len(merged["change_records"]), "action": "merge_task_result_and_validate_evidence",
                                         "artifact": args.task_result.name, "status": "completed"})
        problems = validate_evidence(merged, result_path.parent)
        if problems:
            raise ValueError("evidence validation failed: " + "; ".join(problems))
        atomic_write(result_path, merged)
        print(json.dumps({"status": merged["status"], "evidence": len(merged.get("evidence", [])),
                          "result": str(result_path)}, ensure_ascii=False))
        return 0
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Two-phase runner: inspect real sources, render agent writing, then independently audit it."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from common import InputError, build_anchor_registry, discover_materials, failure_result, load_case, text_digest, write_json
from qa import finalize, validate
from render import render_case


def inspect(input_dir: Path, work: Path) -> dict:
    case, task = load_case(input_dir)
    work.mkdir(parents=True, exist_ok=True)
    records = discover_materials(case, input_dir, work)
    anchors = build_anchor_registry(records, input_dir, work)
    inspection = {
        "case_id": case["case_id"],
        "output_contract": case.get("output_contract", {}),
        "task_path": "task.md",
        "task_sha256": text_digest(task),
        "materials": records,
        "anchors": anchors,
        "next_steps": [
            "Read task.md and every relevant actual source, not filenames or domain labels.",
            "Create /app/work/writing_plan.json from rules/evidence-schema.md and the empty template.",
            "Create /app/work/manuscript.md with one claim anchor per cited block and explicit group/gap/contribution anchors.",
            "Run this command without --inspect-only; then read qa_report.json and uncertainty before revising.",
        ],
    }
    write_json(work / "inspection.json", inspection)
    return inspection


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("/input"))
    parser.add_argument("--work", type=Path, default=Path("/app/work"))
    parser.add_argument("--output", type=Path, default=Path("/app/output"))
    parser.add_argument("--inspect-only", action="store_true", help="Only inventory materials and anchors; do not render a draft")
    args = parser.parse_args()
    try:
        found = inspect(args.input, args.work)
        print(json.dumps({"phase": "inspect", "status": "success", "case_id": found["case_id"],
                          "materials": len(found["materials"]), "anchors": len(found["anchors"])}, ensure_ascii=False))
        if args.inspect_only:
            return 0
        context = render_case(args.input, args.work, args.output)
        report = validate(args.input, args.work, args.output)
        result = finalize(args.output, context["result"], report)
        print(json.dumps({"phase": "render_and_qa", "status": result["status"], "case_id": result["case_id"],
                          "artifacts": result["artifacts"], "uncertainty": len(result["uncertainty"])}, ensure_ascii=False))
        return 0
    except (InputError, OSError, ValueError, KeyError) as exc:
        failure_result(args.input, args.output, exc)
        print(f"ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

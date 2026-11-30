#!/usr/bin/env python3
"""Inspect real materials, then render agent writing and run independent deterministic QA."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import json
from pathlib import Path

from common import discover_materials, failure_result, InputError, load_case, text_digest, write_json
from qa import finalize, validate
from render import render_case


def inspect(input_dir: Path, work: Path) -> dict:
    case, task = load_case(input_dir)
    work.mkdir(parents=True, exist_ok=True)
    records = discover_materials(case, input_dir, work)
    inspection = {
        "case_id": case["case_id"], "output_contract": case.get("output_contract", {}),
        "task_path": "task.md", "task_sha256": text_digest(task), "materials": records,
        "next_steps": [
            "Read task.md and every relevant actual source; never infer values from filenames or domain labels.",
            "For PDF extraction errors, use the platform PDF tool and preserve page locators in the documented extracted text.",
            "Create work/methods_plan.json using rules/evidence-schema.md and templates/methods_plan.template.json.",
            "Create work/manuscript.md with param/step/setting/dataset/evaluation/baseline/command/limitation/gap anchors.",
            "Run without --inspect-only, read qa_report.json, revise writing or plan, and rerun; do not weaken QA to hide errors.",
        ],
    }
    write_json(work / "inspection.json", inspection)
    return inspection


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("/input"))
    parser.add_argument("--work", type=Path, default=Path("/app/work"))
    parser.add_argument("--output", type=Path, default=Path("/app/output"))
    parser.add_argument("--inspect-only", action="store_true")
    args = parser.parse_args()
    try:
        found = inspect(args.input, args.work)
        print(json.dumps({"phase": "inspect", "status": "success", "case_id": found["case_id"],
                          "materials": len(found["materials"])}, ensure_ascii=False))
        if args.inspect_only:
            return 0
        context = render_case(args.input, args.work, args.output)
        report = validate(args.input, args.work, args.output)
        result = finalize(args.output, context["result"], report)
        print(json.dumps({"phase": "render_and_independent_qa", "status": result["status"],
                          "case_id": result["case_id"], "artifacts": result["artifacts"],
                          "qa_errors": result["qa"]["errors"], "open_questions": result["qa"]["open_questions"]},
                         ensure_ascii=False))
        return 0
    except (InputError, OSError, ValueError, KeyError) as exc:
        failure_result(args.input, args.output, exc)
        print(f"ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

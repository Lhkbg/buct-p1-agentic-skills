#!/usr/bin/env python3
"""Portable two-phase case runner for the reference-citation-manager Skill."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Import beside this script without installing anything or creating package caches.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from refman import InputError, apply_case, failure_result, inspect_case  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("/input"))
    parser.add_argument("--work", type=Path, default=Path("/app/work"))
    parser.add_argument("--output", type=Path, default=Path("/app/output"))
    parser.add_argument("--inspect-only", action="store_true", help="Write inspection and wait for semantic decisions")
    parser.add_argument("--verify-online", action="store_true", help="Explicitly query Crossref; never implied by default")
    args = parser.parse_args()
    try:
        inspection = inspect_case(args.input, args.work)
        print(json.dumps({"phase":"inspect", "status":"success", "claims":len(inspection["claims"]), "entries":len(inspection["entries"]), "dedup_candidates":len(inspection["dedup_candidates"])}, ensure_ascii=False))
        if args.inspect_only: return 0
        result = apply_case(args.input, args.work, args.output, args.verify_online)
        print(json.dumps({"phase":"apply", "status":result["status"], "case_id":result.get("case_id"), "artifacts":result.get("artifacts", {}), "uncertainty":len(result.get("uncertainty", []))}, ensure_ascii=False))
        return 0 if result["status"] != "failed" else 1
    except (InputError, OSError, ValueError, KeyError) as exc:
        if not args.inspect_only: failure_result(args.input, args.output, exc)
        print(f"ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__": raise SystemExit(main())

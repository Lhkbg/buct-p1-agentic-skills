#!/usr/bin/env python3
"""Portable two-phase case runner for reference-citation-manager 2.0.

Apply deliberately requires a previously saved inspection.  This runner never
regenerates inspection immediately before applying decisions.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Import beside this script without installing anything or creating package caches.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from refman import apply_case, failure_result, inspect_case  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("/input"))
    parser.add_argument("--work", type=Path, default=Path("/app/work"))
    parser.add_argument("--output", type=Path, default=Path("/app/output"))
    parser.add_argument("--inspect-only", action="store_true", help="Write inspection and wait for semantic decisions")
    parser.add_argument("--verify-online", action="store_true", help="Explicitly query Crossref; never implied by default")
    parser.add_argument("--office-preview", action="store_true", help="Render DOCX with local LibreOffice/soffice and pdftoppm")
    args = parser.parse_args()
    try:
        if args.inspect_only:
            inspection = inspect_case(args.input, args.work)
            status = "partial" if inspection.get("diagnostics") else "success"
            print(json.dumps({"phase": "inspect", "status": status, "claims": len(inspection["claims"]), "entries": len(inspection["entries"]), "dedup_candidates": len(inspection["dedup_candidates"]), "input_fingerprint": inspection["input_fingerprint"]}, ensure_ascii=False))
            return 0
        # Do not inspect here: doing so would silently bless changed inputs and
        # stale claim/block/candidate IDs.  Apply verifies the saved fingerprint.
        result = apply_case(
            args.input,
            args.work,
            args.output,
            verify_online=args.verify_online,
            office_preview=True if args.office_preview else None,
        )
        print(json.dumps({"phase": "apply", "status": result["status"], "case_id": result.get("case_id"), "artifacts": result.get("artifacts", {}), "uncertainty": len(result.get("uncertainty", []))}, ensure_ascii=False))
        return 0 if result["status"] != "failed" else 1
    except Exception as exc:
        # InputError plus ordinary TypeError/AttributeError/XML/ZIP/runtime
        # failures all become a failed result instead of a traceback-only run.
        failure_result(args.input, args.output, exc, args.work)
        print(f"ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

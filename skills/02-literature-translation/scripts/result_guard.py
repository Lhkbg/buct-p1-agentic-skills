#!/usr/bin/env python3
"""Validate case identity, output-contract coverage, status coupling, and artifacts.

The contract is read at run time; this script never supplies scientific values.
Exit codes: 0 = valid, 1 = validation errors, 2 = unreadable/invalid input.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

UNIVERSAL = {"case_id", "status", "sources", "uncertainty", "change_records"}
SUCCESS = {"success", "completed", "complete"}
HONEST_NON_SUCCESS = {"partial", "failed", "not_determinable", "refused"}


def load(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def required_fields(contract: Any) -> set[str]:
    if isinstance(contract, list) and all(isinstance(x, str) for x in contract):
        return set(contract)
    if not isinstance(contract, dict):
        raise ValueError("output_contract must be a field array or an object")
    for key in ("required_fields", "required"):
        if isinstance(contract.get(key), list) and all(isinstance(x, str) for x in contract[key]):
            return set(contract[key])
    fields = contract.get("fields")
    if isinstance(fields, list):
        names = set()
        for item in fields:
            if isinstance(item, str):
                names.add(item)
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                names.add(item["name"])
            else:
                raise ValueError("Each fields entry must be a name or an object with name")
        return names
    if isinstance(fields, dict):
        return set(fields)
    if isinstance(contract.get("properties"), dict):
        required = set(contract.get("required", [])) if isinstance(contract.get("required"), list) else set()
        return required or set(contract["properties"])
    metadata = {"$schema", "title", "description", "type", "additionalProperties", "metadata"}
    names = set(contract) - metadata
    if not names:
        raise ValueError("Could not determine required fields from output_contract")
    return names


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, help="Actual case.json")
    parser.add_argument("--contract", required=True, help="Actual output_contract JSON")
    parser.add_argument("--result", required=True, help="Candidate result.json")
    parser.add_argument("--qa", help="Actual deterministic QA JSON")
    parser.add_argument("--editable", action="append", default=[], help="Required editable artifact; repeatable")
    parser.add_argument("--report", required=True, help="Validation report JSON to write")
    args = parser.parse_args()
    errors: list[dict[str, Any]] = []
    try:
        case = load(args.case)
        contract = load(args.contract)
        result = load(args.result)
        qa = load(args.qa) if args.qa else None
        case_id = case.get("case_id") if isinstance(case, dict) else None
        if not isinstance(case_id, str) or not case_id:
            errors.append({"code": "CASE_ID_UNAVAILABLE", "message": "Actual case.json has no non-empty case_id; do not invent one"})
        if not isinstance(result, dict):
            raise ValueError("result.json must be an object")
        required = required_fields(contract) | UNIVERSAL | ({"case_id"} if isinstance(case, dict) else set())
        for name in sorted(required - result.keys()):
            errors.append({"code": "MISSING_CONTRACT_FIELD", "field": name, "message": "Required field is absent"})
        for name in sorted(required & result.keys()):
            if result[name] is None:
                errors.append({"code": "NULL_CONTRACT_FIELD", "field": name, "message": "Required field is null; represent unknowns explicitly in uncertainty instead"})
        if isinstance(case_id, str) and result.get("case_id") != case_id:
            errors.append({"code": "CASE_ID_MISMATCH", "expected": case_id, "actual": result.get("case_id")})
        status = result.get("status")
        if status not in SUCCESS | HONEST_NON_SUCCESS:
            errors.append({"code": "INVALID_STATUS", "actual": status, "accepted": sorted(SUCCESS | HONEST_NON_SUCCESS)})
        if not isinstance(result.get("sources"), (list, dict)):
            errors.append({"code": "INVALID_SOURCES", "message": "sources must be an array or object with actual material locators"})
        if not isinstance(result.get("uncertainty"), (list, dict, str)):
            errors.append({"code": "INVALID_UNCERTAINTY", "message": "uncertainty must be an array, object, or explicit string"})
        if not isinstance(result.get("change_records"), list):
            errors.append({"code": "INVALID_CHANGE_RECORDS", "message": "change_records must be an array, including an empty array when no changes occurred"})
        if qa is not None:
            if not isinstance(qa, dict) or qa.get("status") not in {"pass", "warning", "fail", "input_error"}:
                errors.append({"code": "INVALID_QA", "message": "Unrecognized QA status"})
            elif qa["status"] in {"fail", "input_error"} and status in SUCCESS:
                errors.append({"code": "STATUS_QA_CONFLICT", "message": "A successful result cannot hide failing/input-error QA"})
            elif qa["status"] in {"fail", "input_error"} and status not in HONEST_NON_SUCCESS:
                errors.append({"code": "STATUS_QA_CONFLICT", "message": "Failed QA requires partial, failed, not_determinable, or refused status"})
        for filename in args.editable:
            path = Path(filename)
            if not path.is_file() or path.stat().st_size == 0:
                errors.append({"code": "MISSING_EDITABLE_ARTIFACT", "path": filename, "message": "Editable artifact is absent or empty"})
        report = {"status": "pass" if not errors else "fail", "required_fields": sorted(required), "error_count": len(errors), "errors": errors}
        target = Path(args.report)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"Result guard {report['status']}: {len(errors)} errors")
        return 1 if errors else 0
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"Result guard input error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

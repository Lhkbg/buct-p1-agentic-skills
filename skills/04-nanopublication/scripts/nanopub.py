#!/usr/bin/env python3
"""Evidence-bound local nanopublication workflow; never calls a network service."""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any

from common import (
    ID_RE, PREDICATES, RESERVED, STATUSES, SUPPORT, UNCERTAINTY_TYPES, VERSION,
    anchors_for, build_source, context_public, digest_bytes, digest_text, dumps,
    finding, material_files, normalize_metadata, parse_contract, public_source,
    read_json, safe_id, write_json,
)
from rdf_export import read_back, write_dataset

CAUSAL = {"causes", "prevents", "inhibits", "activates"}
ASSERTION_KEYS = {
    "assertion_id", "statement", "subject", "predicate", "object", "relation_label",
    "conditions", "negated", "qualifiers", "causal", "support_type", "evidence",
    "inference_rationale", "unassessed_reason", "evidence_sufficiency", "confidence", "uncertainty_ids",
}
EVIDENCE_KEYS = {"source_id", "anchor_id", "quote", "quote_start", "quote_end", "page", "paragraph", "covers", "minimal_rationale", "position"}


def issue_sort(issues: list[dict]) -> list[dict]:
    return sorted(issues, key=lambda x: (x.get("path", ""), x.get("code", ""), x.get("message", "")))


def schema_check(draft: Any, schema_path: Path) -> tuple[list[dict], str]:
    issues: list[dict] = []
    try:
        import jsonschema
        from importlib.metadata import version as package_version
        schema = read_json(schema_path)
        validator = jsonschema.Draft202012Validator(schema)
        for error in sorted(validator.iter_errors(draft), key=lambda e: list(e.absolute_path)):
            path = "$" + "".join(f"[{p}]" if isinstance(p, int) else f".{p}" for p in error.absolute_path)
            finding(issues, "SCHEMA_VIOLATION", path, error.message)
        return issues, "jsonschema " + package_version("jsonschema")
    except ImportError:
        pass
    if not isinstance(draft, dict):
        finding(issues, "SCHEMA_ROOT", "$", "draft must be a JSON object")
        return issues, "builtin structural fallback (jsonschema unavailable)"
    for key in ("case_id", "task_response", "contract_values", "assertions", "uncertainty", "change_records", "requested_status"):
        if key not in draft:
            finding(issues, "MISSING_DRAFT_FIELD", "$." + key, "required by draft.schema.json")
    if not isinstance(draft.get("assertions"), list):
        finding(issues, "SCHEMA_TYPE", "$.assertions", "must be an array")
    if not isinstance(draft.get("uncertainty"), list):
        finding(issues, "SCHEMA_TYPE", "$.uncertainty", "must be an array")
    if not isinstance(draft.get("contract_values"), dict):
        finding(issues, "SCHEMA_TYPE", "$.contract_values", "must be an object")
    return issues, "builtin structural fallback (jsonschema unavailable)"


def usable_assertion(assertion: Any) -> bool:
    return isinstance(assertion, dict) and ASSERTION_KEYS.issubset(assertion) and isinstance(assertion.get("evidence"), list) and isinstance(assertion.get("confidence"), dict)


def semantic_check(context: dict, draft: dict) -> tuple[list[dict], set[str]]:
    issues: list[dict] = []
    exportable: set[str] = set()
    case_id = context["case_id"]
    if draft.get("case_id") != case_id:
        finding(issues, "CASE_ID_MISMATCH", "$.case_id", "draft must retain input case_id")
    if draft.get("requested_status") not in STATUSES:
        finding(issues, "INVALID_REQUESTED_STATUS", "$.requested_status", "use success/partial/unable_to_determine/refused")
    assertions = draft.get("assertions", []) if isinstance(draft.get("assertions"), list) else []
    uncertainty = draft.get("uncertainty", []) if isinstance(draft.get("uncertainty"), list) else []
    sources = {source["source_id"]: source for source in context["sources"]}
    anchors = {a["anchor_id"]: a for source in context["sources"] for a in source.get("anchors", [])}
    aid_map = {a.get("assertion_id"): a for a in assertions if isinstance(a, dict) and isinstance(a.get("assertion_id"), str)}
    uid_map = {u.get("uncertainty_id"): u for u in uncertainty if isinstance(u, dict) and isinstance(u.get("uncertainty_id"), str)}
    if len(aid_map) != len(assertions):
        finding(issues, "DUPLICATE_OR_INVALID_ASSERTION_ID", "$.assertions", "IDs must be unique strings")
    if len(uid_map) != len(uncertainty):
        finding(issues, "DUPLICATE_OR_INVALID_UNCERTAINTY_ID", "$.uncertainty", "IDs must be unique strings")
    if not assertions:
        finding(issues, "MISSING_ASSERTIONS", "$.assertions", "finalize requires at least one atomic or explicitly unsupported assertion")

    for index, source in enumerate(context["sources"]):
        path = context["input_dir"] / source["material_path"]
        if not path.is_file():
            finding(issues, "MATERIAL_MISSING", f"$.sources[{index}]", source["material_path"])
        elif digest_bytes(path.read_bytes()) != source["sha256"]:
            finding(issues, "SOURCE_HASH_MISMATCH", f"$.sources[{index}]", source["material_path"] + " changed after initialization")

    for index, item in enumerate(uncertainty):
        path = f"$.uncertainty[{index}]"
        if not isinstance(item, dict):
            finding(issues, "INVALID_UNCERTAINTY", path, "must be an object")
            continue
        uid = item.get("uncertainty_id")
        if not isinstance(uid, str) or not ID_RE.match(uid):
            finding(issues, "INVALID_UNCERTAINTY_ID", path + ".uncertainty_id", "unsafe or missing ID")
        if item.get("type") not in UNCERTAINTY_TYPES:
            finding(issues, "INVALID_UNCERTAINTY_TYPE", path + ".type", "invalid controlled value")
        if not isinstance(item.get("description"), str) or not item["description"].strip():
            finding(issues, "MISSING_UNCERTAINTY_DESCRIPTION", path + ".description", "explain the boundary")
        if item.get("resolution") not in {"open", "resolved"}:
            finding(issues, "INVALID_RESOLUTION", path + ".resolution", "open or resolved")
        linked = item.get("assertion_ids")
        if not isinstance(linked, list):
            finding(issues, "INVALID_UNCERTAINTY_LINKS", path + ".assertion_ids", "must be an array")
        else:
            for aid in linked:
                if aid not in aid_map:
                    finding(issues, "UNKNOWN_ASSERTION_REFERENCE", path + ".assertion_ids", str(aid))
        if item.get("type") in {"unsupported", "not_reported"} and (not isinstance(item.get("search_scope"), str) or not item["search_scope"].strip()):
            finding(issues, "MISSING_SEARCH_SCOPE", path + ".search_scope", "record material/sections actually searched")

    seen_statements: dict[str, int] = {}
    for index, assertion in enumerate(assertions):
        path = f"$.assertions[{index}]"
        before = len(issues)
        if not usable_assertion(assertion):
            finding(issues, "INVALID_ASSERTION_SHAPE", path, "missing required assertion/evidence/confidence fields; see schema")
            continue
        aid = assertion["assertion_id"]
        if not isinstance(aid, str) or not ID_RE.match(aid):
            finding(issues, "INVALID_ASSERTION_ID", path + ".assertion_id", "1-128 ASCII letters/digits/dot/underscore/hyphen")
            continue
        atomic_fields_valid = True
        for key in ("statement", "subject", "object", "evidence_sufficiency"):
            if not isinstance(assertion.get(key), str) or not assertion[key].strip():
                finding(issues, "MISSING_ATOMIC_FIELD", path + "." + key, "non-empty string required")
                atomic_fields_valid = False
        if not atomic_fields_valid:
            continue
        normalized = " ".join(assertion["statement"].split()).casefold()
        if normalized in seen_statements:
            finding(issues, "DUPLICATE_STATEMENT", path + ".statement", f"same as assertion index {seen_statements[normalized]}")
        else:
            seen_statements[normalized] = index
        if ";" in assertion["statement"] or "；" in assertion["statement"]:
            finding(issues, "ATOMICITY_REVIEW", path + ".statement", "semicolon often hides multiple assertions", "warning")
        if assertion["subject"] == assertion["object"]:
            finding(issues, "SELF_RELATION_REVIEW", path, "verify subject/object direction and distinct roles", "warning")
        predicate = assertion["predicate"]
        if predicate not in PREDICATES:
            finding(issues, "INVALID_PREDICATE", path + ".predicate", "not in controlled relation vocabulary")
        if predicate == "other" and (not isinstance(assertion["relation_label"], str) or not assertion["relation_label"].strip()):
            finding(issues, "MISSING_RELATION_LABEL", path + ".relation_label", "required for predicate=other")
        for key in ("conditions", "qualifiers", "uncertainty_ids"):
            if not isinstance(assertion[key], list) or not all(isinstance(x, str) for x in assertion[key]):
                finding(issues, "INVALID_STRING_ARRAY", path + "." + key, "must contain only strings")
        if not isinstance(assertion["negated"], bool) or not isinstance(assertion["causal"], bool):
            finding(issues, "INVALID_BOOLEAN", path, "negated and causal must be Boolean")
        if assertion["causal"] and predicate not in CAUSAL:
            finding(issues, "CAUSAL_PREDICATE_MISMATCH", path + ".causal", "causal=true requires causes/prevents/inhibits/activates")
        if predicate in CAUSAL and not assertion["causal"]:
            finding(issues, "CAUSAL_FLAG_MISSING", path + ".causal", "preserve explicit causal meaning")
        if predicate in {"no_association_with", "not_different_from"} and not assertion["negated"]:
            finding(issues, "NEGATION_FLAG_MISSING", path + ".negated", "negative relation needs negated=true")
        support = assertion["support_type"]
        if support not in SUPPORT:
            finding(issues, "INVALID_SUPPORT_TYPE", path + ".support_type", "direct/indirect_inference/unsupported")
        confidence = assertion["confidence"]
        if confidence.get("level") not in {"high", "moderate", "low", "unassessed"} or not isinstance(confidence.get("basis"), str) or not confidence["basis"].strip():
            finding(issues, "INVALID_CONFIDENCE", path + ".confidence", "level plus material-specific basis required")
        if support == "unsupported":
            if assertion["evidence"]:
                finding(issues, "UNSUPPORTED_WITH_EVIDENCE", path + ".evidence", "unsupported must not masquerade as evidence-backed")
            if confidence.get("level") != "unassessed":
                finding(issues, "UNSUPPORTED_CONFIDENCE", path + ".confidence.level", "must be unassessed")
            if assertion["unassessed_reason"] not in {"not_reported", "insufficient_evidence", "conflicting_material", "extraction_unreadable", "out_of_scope"}:
                finding(issues, "INVALID_UNASSESSED_REASON", path + ".unassessed_reason", "controlled reason required")
            linked = [uid_map.get(uid) for uid in assertion["uncertainty_ids"]]
            if not any(u and u.get("type") in {"unsupported", "not_reported", "material_conflict", "extraction_loss"} for u in linked):
                finding(issues, "MISSING_UNSUPPORTED_UNCERTAINTY", path + ".uncertainty_ids", "link explicit uncertain/not-reported record")
        else:
            if not assertion["evidence"]:
                finding(issues, "MISSING_EVIDENCE", path + ".evidence", "direct and inferred assertions need minimal sufficient short quotes")
            if assertion["unassessed_reason"] is not None:
                finding(issues, "UNEXPECTED_UNASSESSED_REASON", path + ".unassessed_reason", "must be null when evidence is used")
        if support == "indirect_inference":
            if not isinstance(assertion["inference_rationale"], str) or not assertion["inference_rationale"].strip():
                finding(issues, "MISSING_INFERENCE_RATIONALE", path + ".inference_rationale", "separate premises from reader inference")
            if confidence.get("level") == "high":
                finding(issues, "INFERENCE_HIGH_CONFIDENCE", path + ".confidence.level", "indirect inference cannot claim high confidence")
        elif not isinstance(assertion["inference_rationale"], str) or assertion["inference_rationale"]:
            finding(issues, "UNEXPECTED_INFERENCE_RATIONALE", path + ".inference_rationale", "only indirect_inference may use this field")

        required_coverage = {"subject", "object"}
        if support == "direct":
            required_coverage.add("predicate")
        if support == "indirect_inference":
            required_coverage.add("premises")
        if assertion["conditions"]:
            required_coverage.add("conditions")
        if assertion["qualifiers"]:
            required_coverage.add("qualifiers")
        if assertion["negated"]:
            required_coverage.add("negation")
        if assertion["causal"]:
            required_coverage.add("causal")
        coverage = set()
        spans = set()
        for ei, evidence in enumerate(assertion["evidence"]):
            epath = path + f".evidence[{ei}]"
            if not isinstance(evidence, dict) or not EVIDENCE_KEYS.issubset(evidence):
                finding(issues, "INVALID_EVIDENCE_SHAPE", epath, "missing evidence keys")
                continue
            source_id, anchor_id = evidence["source_id"], evidence["anchor_id"]
            if source_id not in sources:
                finding(issues, "UNKNOWN_SOURCE", epath + ".source_id", str(source_id))
                continue
            if anchor_id not in anchors:
                finding(issues, "UNKNOWN_ANCHOR", epath + ".anchor_id", str(anchor_id))
                continue
            anchor = anchors[anchor_id]
            if anchor["source_id"] != source_id:
                finding(issues, "ANCHOR_SOURCE_MISMATCH", epath, "anchor belongs to another source")
                continue
            quote, start, end = evidence["quote"], evidence["quote_start"], evidence["quote_end"]
            valid_range = isinstance(start, int) and not isinstance(start, bool) and isinstance(end, int) and not isinstance(end, bool) and start >= 0 and end > start and end <= len(anchor["text"])
            if not valid_range:
                finding(issues, "INVALID_QUOTE_RANGE", epath, "offsets must be zero-based, end-exclusive and inside anchor")
                continue
            if not isinstance(quote, str) or not quote.strip() or quote != anchor["text"][start:end]:
                finding(issues, "INVALID_QUOTE", epath + ".quote", "quote/offsets are not an exact substring of the registered anchor")
                continue
            if evidence["page"] != anchor["page"] or evidence["paragraph"] != anchor["paragraph"]:
                finding(issues, "LOCATOR_MISMATCH", epath, "page/paragraph must match the registered anchor")
            span = (anchor_id, start, end)
            if span in spans:
                finding(issues, "DUPLICATE_EVIDENCE_SPAN", epath, "same source span repeated")
            spans.add(span)
            covers = evidence["covers"]
            if not isinstance(covers, list) or not all(isinstance(x, str) for x in covers):
                finding(issues, "INVALID_COVERAGE", epath + ".covers", "string array required")
            else:
                coverage.update(covers)
                unknown = set(covers) - {"subject", "predicate", "object", "conditions", "qualifiers", "negation", "causal", "premises"}
                if unknown:
                    finding(issues, "UNKNOWN_COVERAGE_LABEL", epath + ".covers", ",".join(sorted(unknown)))
            if not isinstance(evidence["minimal_rationale"], str) or not evidence["minimal_rationale"].strip():
                finding(issues, "MISSING_MINIMALITY_RATIONALE", epath + ".minimal_rationale", "justify why included clauses are necessary")
            if len(quote) > 2000:
                finding(issues, "EVIDENCE_TOO_LONG_REVIEW", epath + ".quote", "shorten to the minimum sufficient clause(s)", "warning")
            if not isinstance(evidence["position"], dict):
                finding(issues, "INVALID_POSITION", epath + ".position", "use {} or optional section/figure/table/field/formula strings")
        missing_coverage = required_coverage - coverage
        if missing_coverage and assertion["evidence"]:
            finding(issues, "INCOMPLETE_EVIDENCE_COVERAGE", path + ".evidence", "not covered: " + ",".join(sorted(missing_coverage)))
        for uid in assertion["uncertainty_ids"]:
            if uid not in uid_map:
                finding(issues, "UNKNOWN_UNCERTAINTY_REFERENCE", path + ".uncertainty_ids", uid)
            elif aid not in uid_map[uid].get("assertion_ids", []):
                finding(issues, "ASYMMETRIC_UNCERTAINTY_LINK", path + ".uncertainty_ids", uid + " must link back to assertion")
        assertion_errors = [i for i in issues[before:] if i["severity"] == "error"]
        if not assertion_errors:
            exportable.add(aid)
    return issue_sort(issues), exportable


def contract_check(context: dict, draft: dict, issues: list[dict]) -> None:
    values = draft.get("contract_values", {}) if isinstance(draft.get("contract_values"), dict) else {}
    for key in values.keys() - RESERVED - {f["name"] for f in context["output_contract_fields"]}:
        finding(issues, "UNDECLARED_CONTRACT_VALUE", "$.contract_values." + key, "not present in original output_contract")
    for field in context["output_contract_fields"]:
        name = field["name"]
        if name in RESERVED:
            continue
        if name not in values:
            finding(issues, "MISSING_CONTRACT_FIELD", "$.contract_values." + name, "original contract key absent")
        elif field.get("required", True) and values[name] in (None, "", [], {}):
            finding(issues, "EMPTY_CONTRACT_FIELD", "$.contract_values." + name, "required field is empty; use an explicit not_reported explanation when appropriate")


def compose(context: dict, draft: dict, issues: list[dict], exportable: set[str], output: Path, write: bool) -> dict:
    assertions = draft.get("assertions", []) if isinstance(draft.get("assertions"), list) else []
    assertions = [a for a in assertions if isinstance(a, dict)]
    exported = [copy.deepcopy(a) for a in assertions if a.get("assertion_id") in exportable]
    source_map = {s["source_id"]: s for s in context["sources"]}
    used_anchors = {e["anchor_id"] for a in exported for e in a["evidence"]}
    paths = ["result.json", "assertions.jsonl"]
    parser = "not_run"
    quad_count = 0
    rdf_paths = ([f"rdf/{safe_id(a['assertion_id'])}/{role}.ttl" for a in exported for role in ("head", "assertion", "provenance", "pubinfo")] + ["nanopublications.jsonld", "rdf-manifest.json"])
    paths.extend(rdf_paths)
    if write:
        (output / "assertions.jsonl").write_text("".join(json.dumps(a, ensure_ascii=False, sort_keys=True) + "\n" for a in assertions), encoding="utf-8", newline="\n")
        if exported:
            write_dataset(output, context["case_id"], exported, source_map)
        else:
            empty_dataset(output)
    if exported:
        # Expected quads are rebuilt even during guard mode, then compared with disk.
        from rdf_export import build_quads
        expected = build_quads(context["case_id"], exported, source_map)
        quad_count = len(expected)
        if (output / "nanopublications.jsonld").is_file():
            readback = read_back(output, expected)
            parser = readback["parser"]
            for error in readback["errors"]:
                finding(issues, error["code"], error.get("path", "$.artifacts"), error["message"])
        else:
            finding(issues, "MISSING_JSONLD", "$.artifacts", "nanopublications.jsonld missing")
    else:
        parser = "empty dataset (no assertion passed validation)"
    uncertainty = copy.deepcopy(draft.get("uncertainty", [])) if isinstance(draft.get("uncertainty"), list) else []
    changes = copy.deepcopy(draft.get("change_records", [])) if isinstance(draft.get("change_records"), list) else []
    changes.append({"change_id": "chg-export", "action": "validated_and_exported", "target": "result.json/assertions.jsonl/nanopublications.jsonld/rdf", "detail": f"{len(exported)} of {len(assertions)} assertions exported; invalid assertions withheld from RDF"})
    requested = draft.get("requested_status")
    status = requested if requested in STATUSES else "partial"
    if any(i["severity"] == "error" for i in issues) and status in {"success", "refused"}:
        status = "partial"
    error_count = sum(i["severity"] == "error" for i in issues)
    warning_count = sum(i["severity"] == "warning" for i in issues)
    result: dict[str, Any] = {
        "case_id": context["case_id"], "status": status,
        "task_response": copy.deepcopy(draft.get("task_response", {})),
        "assertions": copy.deepcopy(assertions),
        "sources": [public_source(s, used_anchors) for s in context["sources"]],
        "uncertainty": uncertainty, "change_records": changes,
        "run_context": context_public(context),
        "artifacts": sorted(set(paths)),
        "validation": {
            "skill_version": VERSION, "passed": error_count == 0, "errors": error_count,
            "warnings": warning_count, "findings": issue_sort(issues),
            "schema_validator": getattr(compose, "schema_validator", "unknown"),
            "rdf_parser": parser, "expected_quads": quad_count,
            "exported_assertion_ids": [a["assertion_id"] for a in exported],
            "publication_scope": "local reproducible URIs only; no Trusty URI, signature, DOI, or network publication",
        },
    }
    values = draft.get("contract_values", {}) if isinstance(draft.get("contract_values"), dict) else {}
    for field in context["output_contract_fields"]:
        name = field["name"]
        if name not in RESERVED:
            result[name] = copy.deepcopy(values.get(name, field.get("default")))
    if write:
        write_json(output / "result.json", result)
    return result


def empty_dataset(output: Path) -> list[str]:
    rdf_root = output / "rdf"
    if rdf_root.exists():
        for old in rdf_root.rglob("*.ttl"):
            if old.is_file() and not old.is_symlink():
                old.unlink()
    (output / "nanopublications.jsonld").write_text("[]\n", encoding="utf-8", newline="\n")
    write_json(output / "rdf-manifest.json", {"dataset": "nanopublications.jsonld", "uri_scope": "local-unpublished", "graphs": []})
    return ["nanopublications.jsonld", "rdf-manifest.json"]


def evaluate(context: dict, draft: dict, schema_path: Path, output: Path, write: bool) -> dict:
    schema_issues, validator = schema_check(draft, schema_path)
    compose.schema_validator = validator
    issues, exportable = semantic_check(context, draft)
    issues = schema_issues + issues
    contract_check(context, draft, issues)
    return compose(context, draft, issue_sort(issues), exportable, output, write)


def load_context(work: Path) -> dict:
    context = read_json(work / "run_context.json")
    context["input_dir"] = Path(context["input_dir"])
    return context


def initialize(args: argparse.Namespace) -> int:
    input_dir, work, output = args.input.resolve(), args.work.resolve(), args.output.resolve()
    if (work / "run_context.json").exists():
        print("input error: run_context already exists; choose new work directory", file=sys.stderr)
        return 2
    case_path, task_path = input_dir / "case.json", input_dir / "task.md"
    if not case_path.is_file() or not task_path.is_file():
        print("input error: /input/case.json and task.md are required", file=sys.stderr)
        return 2
    case = read_json(case_path)
    if not isinstance(case, dict):
        raise ValueError("case.json must be an object")
    task = task_path.read_text(encoding="utf-8")
    case_id = case.get("case_id", case.get("id"))
    if not isinstance(case_id, (str, int)) or not str(case_id).strip():
        raise ValueError("case.json requires case_id or id")
    case_id = str(case_id)
    contract = parse_contract(case, input_dir)
    sources = [build_source(input_dir, path, i) for i, path in enumerate(material_files(input_dir), 1)]
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    context = {
        "format_version": VERSION, "case_id": case_id, "input_dir": str(input_dir),
        "case_sha256": digest_bytes(case_path.read_bytes()), "task_sha256": digest_text(task),
        "output_contract_fields": contract, "sources": sources,
    }
    write_json(work / "run_context.json", context)
    draft = {
        "schema_version": VERSION, "case_id": case_id, "requested_status": "partial",
        "task_response": {"answer": "TODO: read task.md and supplied materials; do not invent missing findings", "scope_notes": []},
        "contract_values": {f["name"]: copy.deepcopy(f.get("default")) for f in contract if f["name"] not in RESERVED},
        "assertions": [], "uncertainty": [{"uncertainty_id": "unc-init", "type": "not_reported", "assertion_ids": [], "search_scope": "workflow initialized; semantic reading not yet completed", "description": "Partial checkpoint, not a scientific finding", "resolution": "open"}],
        "change_records": [{"change_id": "chg-init", "action": "initialized", "target": "work/draft.json", "detail": "Registered actual input materials and original output contract"}],
    }
    write_json(work / "draft.json", draft)
    write_json(output / "assertions.jsonl", [])
    (output / "assertions.jsonl").write_text("", encoding="utf-8")
    write_json(output / "nanopublications.jsonld", [])
    write_json(output / "rdf-manifest.json", {"dataset": "nanopublications.jsonld", "uri_scope": "local-unpublished", "graphs": []})
    partial = {
        "case_id": case_id, "status": "partial", "task_response": draft["task_response"],
        "assertions": [], "sources": [public_source(s, set()) for s in sources],
        "uncertainty": draft["uncertainty"], "change_records": draft["change_records"],
        "run_context": context_public(context), "artifacts": ["assertions.jsonl", "nanopublications.jsonld", "rdf-manifest.json", "result.json"],
        "validation": {"skill_version": VERSION, "passed": False, "errors": 0, "warnings": 0, "findings": [], "publication_scope": "initialization checkpoint only"},
    }
    for field in contract:
        if field["name"] not in RESERVED:
            partial[field["name"]] = copy.deepcopy(field.get("default"))
    write_json(output / "result.json", partial)
    print(f"initialized partial checkpoint: {len(sources)} material(s), case_id={case_id!r}; edit work/draft.json then finalize")
    return 0


def ingest(args: argparse.Namespace) -> int:
    context = load_context(args.work)
    source = next((s for s in context["sources"] if s["source_id"] == args.source_id), None)
    if source is None:
        print("input error: unknown source_id", file=sys.stderr)
        return 2
    text = args.text.read_text(encoding="utf-8")
    source["anchors"] = anchors_for(args.source_id, text)
    source["text_sha256"] = digest_text(text)
    source["extraction_status"] = "agent_extracted_text"
    if args.metadata:
        source["metadata"] = normalize_metadata(read_json(args.metadata))
        source["metadata_basis"] = "transcribed by agent solely from supplied material; absent values not_reported"
    context["input_dir"] = str(context["input_dir"])
    write_json(args.work / "run_context.json", context)
    print(f"registered {len(source['anchors'])} exact anchors for {args.source_id}")
    return 0


def finalize(args: argparse.Namespace) -> int:
    context = load_context(args.work)
    draft = read_json(args.work / "draft.json")
    if not isinstance(draft, dict):
        raise ValueError("draft.json must contain a JSON object")
    args.output.mkdir(parents=True, exist_ok=True)
    result = evaluate(context, draft, args.schema, args.output, True)
    validation = result["validation"]
    print(f"finalize {'pass' if validation['passed'] else 'FAIL'}: {validation['errors']} errors, {validation['warnings']} warnings; RDF quads={validation['expected_quads']}")
    for item in validation["findings"]:
        print(f"{item['severity'].upper()} {item['code']} {item['path']}: {item['message']}")
    return 0 if validation["passed"] else 1


def guard(args: argparse.Namespace) -> int:
    context = load_context(args.work)
    draft = read_json(args.work / "draft.json")
    if not isinstance(draft, dict):
        raise ValueError("draft.json must contain a JSON object")
    result = evaluate(context, draft, args.schema, args.output, False)
    issues = result["validation"]["findings"]
    result_path = args.output / "result.json"
    try:
        actual = read_json(result_path)
    except Exception as exc:
        print(f"ERROR INVALID_RESULT_JSON: {exc}")
        return 1
    if actual != result:
        finding(issues, "RESULT_MISMATCH", "result.json", "result differs from deterministic regeneration (contract fields, status, sources or validation may be altered)")
    for name in ("assertions.jsonl", "nanopublications.jsonld", "rdf-manifest.json"):
        if not (args.output / name).is_file():
            finding(issues, "MISSING_ARTIFACT", name, "required editable machine artifact absent")
    issues = issue_sort(issues)
    errors = [i for i in issues if i["severity"] == "error"]
    print(f"check-result {'pass' if not errors else 'FAIL'}: {len(errors)} errors, {sum(i['severity']=='warning' for i in issues)} warnings")
    for item in issues:
        print(f"{item['severity'].upper()} {item['code']} {item['path']}: {item['message']}")
    return 0 if not errors else 1


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description=__doc__)
    root.set_defaults(schema=Path(__file__).resolve().parents[1] / "schemas" / "draft.schema.json")
    root.add_argument("--schema", type=Path, help=argparse.SUPPRESS)
    commands = root.add_subparsers(dest="command", required=True)
    for name, function in (("init", initialize), ("ingest", ingest), ("finalize", finalize), ("check-result", guard)):
        sub = commands.add_parser(name)
        sub.set_defaults(function=function)
        if name != "ingest":
            sub.add_argument("--input", type=Path, required=name == "init", default=Path("/input"))
            sub.add_argument("--work", type=Path, required=True)
            sub.add_argument("--output", type=Path, required=True)
        else:
            sub.add_argument("--work", type=Path, required=True)
            sub.add_argument("--source-id", required=True)
            sub.add_argument("--text", type=Path, required=True)
            sub.add_argument("--metadata", type=Path)
    return root


def main() -> int:
    args = parser().parse_args()
    try:
        return args.function(args)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, KeyError, TypeError) as exc:
        print(f"input error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

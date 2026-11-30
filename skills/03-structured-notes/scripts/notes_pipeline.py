#!/usr/bin/env python3
"""Deterministic scaffolding, evidence QA and packaging for structured reading notes.

The agent creates evidence.json and notes.json. This program never decides whether a
claim is true, complete, equivalent, or scientifically contradictory.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any, Iterable

CARD_FIELDS = (
    "problem", "data", "methods_conditions", "results", "conclusions", "limitations"
)
NOTE_TYPES = {"source_fact", "author_interpretation", "reader_inference", "not_reported"}
STRENGTHS = {"asserted", "hedged", "speculative", "not_applicable"}
STATUSES = {"success", "partial", "failed", "not_determinable", "refused"}
CONFLICT_STATUSES = {"unresolved", "scope_resolved", "source_disagreement"}
MAX_QUOTE_CHARS = 500
SCHEMA_VERSION = "structured-reading-notes-v1"
RESERVED_RESULT_FIELDS = {
    "case_id", "status", "sources", "uncertainty", "change_records",
    "main_output", "structured_output",
}


class InputError(Exception):
    pass


def read_json(path: Path) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise InputError(f"missing JSON file: {path}") from exc
    except (OSError, UnicodeError) as exc:
        raise InputError(f"cannot read UTF-8 JSON file {path}: {exc}") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"invalid JSON in {path}: line {exc.lineno}, column {exc.colno}") from exc


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def relative(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def nonempty(value: Any) -> bool:
    return value is not None and value != "" and value != [] and value != {}


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def normalize(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    return re.sub(r"\s+", " ", text).strip()


def identity_key(value: Any) -> str:
    return re.sub(r"[^\w]+", "", normalize(value), flags=re.UNICODE)


class Findings:
    def __init__(self) -> None:
        self.items: list[dict[str, str]] = []

    def add(self, severity: str, code: str, path: str, message: str) -> None:
        self.items.append({"severity": severity, "code": code, "path": path, "message": message})

    def error(self, code: str, path: str, message: str) -> None:
        self.add("error", code, path, message)

    def warning(self, code: str, path: str, message: str) -> None:
        self.add("warning", code, path, message)

    @property
    def error_count(self) -> int:
        return sum(item["severity"] == "error" for item in self.items)

    @property
    def warning_count(self) -> int:
        return sum(item["severity"] == "warning" for item in self.items)

    def report(self, status: str) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "scope": "deterministic structure and provenance checks only; not semantic or scientific validation",
            "status": status,
            "error_count": self.error_count,
            "warning_count": self.warning_count,
            "findings": self.items,
        }


def discover_task(input_dir: Path) -> tuple[Path | None, list[str]]:
    direct = input_dir / "task.md"
    if direct.is_file():
        return direct, []
    candidates = sorted(p for p in input_dir.rglob("task.md") if p.is_file())
    if len(candidates) == 1:
        return candidates[0], []
    if not candidates:
        return None, ["task.md was not found under the input directory"]
    return None, [f"multiple task.md files found: {[relative(p, input_dir) for p in candidates]}"]


def discover_contract(input_dir: Path, case: dict[str, Any], explicit: str | None) -> tuple[Any, str]:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
        if not candidates[0].is_absolute():
            candidates[0] = input_dir / candidates[0]
    else:
        declared = case.get("output_contract_file")
        if isinstance(declared, str) and declared:
            candidates.append(input_dir / declared)
        candidates.append(input_dir / "output_contract.json")
    for path in candidates:
        if path.is_file():
            return read_json(path), relative(path, input_dir)
    if explicit or isinstance(case.get("output_contract_file"), str):
        raise InputError(f"declared output contract not found; checked: {[str(p) for p in candidates]}")
    for key in ("output_contract", "outputContract"):
        if key in case:
            return copy.deepcopy(case[key]), f"case.json:{key}"
    return None, "not_found"


def load_input(input_dir: Path, explicit_contract: str | None = None) -> dict[str, Any]:
    case = read_json(input_dir / "case.json")
    if not isinstance(case, dict):
        raise InputError("case.json must contain a JSON object")
    task_path, task_issues = discover_task(input_dir)
    task_text = None
    task_sha = None
    if task_path:
        try:
            task_text = task_path.read_text(encoding="utf-8")
            task_sha = hashlib.sha256(task_text.encode("utf-8")).hexdigest()
        except (OSError, UnicodeError) as exc:
            task_issues.append(f"task.md is not readable UTF-8 text: {exc}")
    contract, contract_origin = discover_contract(input_dir, case, explicit_contract)
    contract_path: Path | None = None
    if contract_origin and not contract_origin.startswith("case.json:") and contract_origin != "not_found":
        contract_path = input_dir / contract_origin
    excluded = {input_dir / "case.json"}
    if task_path:
        excluded.add(task_path)
    if contract_path:
        excluded.add(contract_path)
    materials = []
    for path in sorted(p for p in input_dir.rglob("*") if p.is_file()):
        if path in excluded:
            continue
        materials.append({
            "path": relative(path, input_dir),
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        })
    return {
        "case": case,
        "case_id": case.get("case_id", case.get("id")),
        "task_path": relative(task_path, input_dir) if task_path else None,
        "task_sha256": task_sha,
        "task_text": task_text,
        "task_issues": task_issues,
        "contract": contract,
        "contract_origin": contract_origin,
        "materials": materials,
    }


def blank_notes(case_id: Any) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "status": "partial",
        "paper": {"title": "", "citation": ""},
        "paper_card": {field: [] for field in CARD_FIELDS},
        "sections": [],
        "task_results": [],
        "knowledge_points": [],
        "conflicts": [],
        "uncertainty": [],
        "change_records": [],
        "contract_values": {},
    }


def contract_descriptors(contract: Any) -> dict[str, Any]:
    """Extract requested result fields without confusing contract metadata with output."""
    if not isinstance(contract, dict):
        return {}
    if isinstance(contract.get("required_fields"), list):
        fields = contract["required_fields"]
        descriptors = contract.get("properties", {})
        return {name: descriptors.get(name, {}) if isinstance(descriptors, dict) else {}
                for name in fields if isinstance(name, str) and name}
    if isinstance(contract.get("properties"), dict):
        return dict(contract["properties"])
    if isinstance(contract.get("fields"), list):
        answer = {}
        for item in contract["fields"]:
            if isinstance(item, str) and item:
                answer[item] = {}
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                answer[item["name"]] = item
        return answer
    metadata = {"$schema", "title", "description", "type", "required", "additionalProperties"}
    return {key: value for key, value in contract.items() if key not in metadata}


def descriptor_default(descriptor: Any) -> Any:
    if not isinstance(descriptor, dict):
        return None
    if "const" in descriptor:
        return copy.deepcopy(descriptor["const"])
    if "default" in descriptor:
        return copy.deepcopy(descriptor["default"])
    kind = descriptor.get("type")
    if isinstance(kind, list):
        kind = next((item for item in kind if item != "null"), None)
    return {"array": [], "object": {}, "string": ""}.get(kind)


def main_content(notes: dict[str, Any]) -> dict[str, Any]:
    return {key: copy.deepcopy(notes.get(key)) for key in (
        "paper", "paper_card", "sections", "task_results", "knowledge_points", "conflicts"
    )}


def known_result_value(field: str, notes: dict[str, Any], sources: list[Any]) -> tuple[bool, Any]:
    content = main_content(notes)
    values = {
        "case_id": notes.get("case_id"),
        "status": notes.get("status"),
        "main_output": "notes.md",
        "structured_output": "notes.json",
        "sources": copy.deepcopy(sources),
        "uncertainty": copy.deepcopy(notes.get("uncertainty", [])),
        "change_records": copy.deepcopy(notes.get("change_records", [])),
        "notes": content,
        "paper_card": content["paper_card"],
        "section_notes": content["sections"],
        "sections": content["sections"],
        "task_results": content["task_results"],
        "knowledge_points": content["knowledge_points"],
        "conflicts": content["conflicts"],
        "validation": "validation.json",
        "artifacts": {"main_output": "notes.md", "structured_output": "notes.json", "validation": "validation.json"},
    }
    return (field in values, values.get(field))


def build_result(notes: dict[str, Any], contract: Any, sources: list[Any], findings: Findings | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {}
    descriptors = contract_descriptors(contract)
    overrides = notes.get("contract_values", {})
    if not isinstance(overrides, dict):
        overrides = {}
    for field, descriptor in descriptors.items():
        known, value = known_result_value(field, notes, sources)
        result[field] = value if known else descriptor_default(descriptor)
        if field in overrides and field not in RESERVED_RESULT_FIELDS:
            result[field] = copy.deepcopy(overrides[field])
        elif field in overrides and findings and overrides[field] != result[field]:
            findings.error("RESERVED_CONTRACT_OVERRIDE", f"notes.contract_values.{field}",
                           "reserved fields are generated from validated run state and cannot be overwritten")
    for field in ("case_id", "status", "main_output", "structured_output", "sources", "uncertainty", "change_records"):
        if field not in result:
            _, result[field] = known_result_value(field, notes, sources)
    return result


def validate_descriptor(field: str, value: Any, descriptor: Any, findings: Findings, path_prefix: str = "result") -> None:
    if value is None or value == "":
        findings.error("EMPTY_CONTRACT_FIELD", f"{path_prefix}.{field}",
                       "required contract field is empty; supply an honest task-specific value or mark the run partial")
    if not isinstance(descriptor, dict):
        return
    expected = descriptor.get("type")
    if isinstance(expected, list):
        expected = next((item for item in expected if item != "null"), None)
    checks = {
        "object": lambda x: isinstance(x, dict),
        "array": lambda x: isinstance(x, list),
        "string": lambda x: isinstance(x, str),
        "boolean": lambda x: isinstance(x, bool),
        "integer": lambda x: isinstance(x, int) and not isinstance(x, bool),
        "number": lambda x: isinstance(x, (int, float)) and not isinstance(x, bool),
    }
    if expected in checks and not checks[expected](value):
        findings.error("CONTRACT_FIELD_TYPE", f"{path_prefix}.{field}",
                       f"expected JSON type {expected}, observed {type(value).__name__}")


def validate_result_shape(result: Any, case_id: Any, contract: Any, output_dir: Path, findings: Findings) -> None:
    if not isinstance(result, dict):
        findings.error("RESULT_NOT_OBJECT", "result", "result.json must contain an object")
        return
    for field in contract_descriptors(contract):
        if field not in result:
            findings.error("MISSING_CONTRACT_FIELD", f"result.{field}", "field required by actual output_contract is missing")
    for field in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if field not in result:
            findings.error("MISSING_UNIVERSAL_FIELD", f"result.{field}", "required run field is missing")
    if result.get("case_id") != case_id:
        findings.error("CASE_ID_MISMATCH", "result.case_id", "result case_id differs from case.json")
    if result.get("status") not in STATUSES:
        findings.error("INVALID_RESULT_STATUS", "result.status", f"status must be one of {sorted(STATUSES)}")
    for field in ("sources", "uncertainty", "change_records"):
        if field in result and not isinstance(result[field], list):
            findings.error("RESULT_FIELD_NOT_ARRAY", f"result.{field}", f"{field} must be an array")
    for field, descriptor in contract_descriptors(contract).items():
        if field in result:
            validate_descriptor(field, result[field], descriptor, findings)
    for field in ("main_output", "structured_output"):
        value = result.get(field)
        if isinstance(value, str) and value:
            candidate = output_dir / value
            try:
                candidate.resolve().relative_to(output_dir.resolve())
            except ValueError:
                findings.error("ARTIFACT_OUTSIDE_OUTPUT", f"result.{field}", "artifact must stay inside output directory")
                continue
            if not candidate.is_file():
                findings.error("MISSING_ARTIFACT", f"result.{field}", f"declared editable artifact does not exist: {value}")


def validate_evidence(evidence: Any, materials: list[dict[str, Any]], findings: Findings) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    if not isinstance(evidence, dict):
        findings.error("EVIDENCE_NOT_OBJECT", "evidence", "evidence.json must contain an object")
        return {}, {}, [], []
    material_by_path = {item["path"]: item for item in materials}
    sources: dict[str, dict[str, Any]] = {}
    for index, source in enumerate(as_list(evidence.get("sources"))):
        path = f"evidence.sources[{index}]"
        if not isinstance(source, dict):
            findings.error("INVALID_SOURCE", path, "source must be an object")
            continue
        source_id = source.get("source_id")
        if not isinstance(source_id, str) or not source_id:
            findings.error("MISSING_SOURCE_ID", path, "non-empty source_id is required")
            continue
        if source_id in sources:
            findings.error("DUPLICATE_SOURCE_ID", path, f"duplicate source_id {source_id}")
            continue
        material = material_by_path.get(source.get("path"))
        if material is None:
            findings.error("UNKNOWN_SOURCE_PATH", path, "source path must identify an actual file inventoried from the input")
        elif source.get("sha256") not in (None, material["sha256"]):
            findings.error("SOURCE_HASH_MISMATCH", path, "source hash differs from the actual input material")
        sources[source_id] = source
    if not sources:
        findings.error("NO_SOURCES", "evidence.sources", "at least one actual input source is required")
    anchors: dict[str, dict[str, Any]] = {}
    for index, anchor in enumerate(as_list(evidence.get("anchors"))):
        path = f"evidence.anchors[{index}]"
        if not isinstance(anchor, dict):
            findings.error("INVALID_ANCHOR", path, "anchor must be an object")
            continue
        anchor_id = anchor.get("anchor_id")
        if not isinstance(anchor_id, str) or not anchor_id:
            findings.error("MISSING_ANCHOR_ID", path, "non-empty anchor_id is required")
            continue
        if anchor_id in anchors:
            findings.error("DUPLICATE_ANCHOR_ID", path, f"duplicate anchor_id {anchor_id}")
            continue
        for field in ("source_id", "section", "text"):
            if not nonempty(anchor.get(field)):
                findings.error("MISSING_ANCHOR_FIELD", f"{path}.{field}", f"{field} is required")
        if anchor.get("source_id") not in sources:
            findings.error("UNKNOWN_ANCHOR_SOURCE", path, "anchor source_id is not registered")
        if not any(nonempty(anchor.get(field)) for field in ("paragraph", "page", "figure_table")):
            findings.error("MISSING_FINE_LOCATOR", path, "provide paragraph, page, or figure_table in addition to section")
        anchors[anchor_id] = anchor
    outline = as_list(evidence.get("outline"))
    seen_sections = set()
    seen_orders = set()
    for index, entry in enumerate(outline):
        path = f"evidence.outline[{index}]"
        if not isinstance(entry, dict):
            findings.error("INVALID_OUTLINE_ENTRY", path, "outline entry must be an object")
            continue
        key = (entry.get("source_id"), entry.get("section"))
        if not all(isinstance(value, str) and value for value in key):
            findings.error("INVALID_OUTLINE_SECTION", path, "source_id and section are required")
        elif key in seen_sections:
            findings.error("DUPLICATE_OUTLINE_SECTION", path, f"duplicate outline section {key}")
        seen_sections.add(key)
        order_key = (entry.get("source_id"), entry.get("order"))
        if not isinstance(entry.get("order"), int) or isinstance(entry.get("order"), bool):
            findings.error("INVALID_OUTLINE_ORDER", f"{path}.order", "order must be an integer")
        elif order_key in seen_orders:
            findings.error("DUPLICATE_OUTLINE_ORDER", path, "section order must be unique within a source")
        seen_orders.add(order_key)
        for anchor_id in as_list(entry.get("anchor_ids")):
            anchor = anchors.get(anchor_id)
            if anchor is None:
                findings.error("UNKNOWN_OUTLINE_ANCHOR", path, f"unknown anchor_id {anchor_id}")
            elif (anchor.get("source_id"), anchor.get("section")) != key:
                findings.error("OUTLINE_ANCHOR_MISMATCH", path,
                               f"anchor {anchor_id} belongs to a different source section")
    if not outline:
        findings.error("MISSING_OUTLINE", "evidence.outline", "the actual paper outline is required for section coverage checks")
    return sources, anchors, outline, as_list(evidence.get("sources"))


def iter_notes(notes: Any) -> Iterable[tuple[dict[str, Any], str, tuple[Any, Any] | None, str]]:
    if not isinstance(notes, dict):
        return
    card = notes.get("paper_card")
    if isinstance(card, dict):
        for field in CARD_FIELDS:
            for index, note in enumerate(as_list(card.get(field))):
                if isinstance(note, dict):
                    yield note, f"notes.paper_card.{field}[{index}]", None, "card"
    for index, section in enumerate(as_list(notes.get("sections"))):
        if not isinstance(section, dict):
            continue
        context = (section.get("source_id"), section.get("section"))
        base = f"notes.sections[{index}]"
        if isinstance(section.get("purpose"), dict):
            yield section["purpose"], base + ".purpose", context, "section"
        for note_index, note in enumerate(as_list(section.get("notes"))):
            if isinstance(note, dict):
                yield note, f"{base}.notes[{note_index}]", context, "section"
        if isinstance(section.get("transition_to_next"), dict):
            yield section["transition_to_next"], base + ".transition_to_next", context, "section"
    for index, task in enumerate(as_list(notes.get("task_results"))):
        if isinstance(task, dict):
            for note_index, note in enumerate(as_list(task.get("notes"))):
                if isinstance(note, dict):
                    yield note, f"notes.task_results[{index}].notes[{note_index}]", None, "task"
    for index, point in enumerate(as_list(notes.get("knowledge_points"))):
        if isinstance(point, dict):
            yield point, f"notes.knowledge_points[{index}]", None, "knowledge_point"


def expanded_reference(reference: dict[str, Any], anchor: dict[str, Any]) -> dict[str, Any]:
    result = {"anchor_id": anchor.get("anchor_id"), "quote": reference.get("quote")}
    for field in ("source_id", "section", "paragraph", "page", "figure_table", "text"):
        if field in anchor and field != "text":
            result[field] = copy.deepcopy(anchor[field])
    return result


def validate_notes(notes: Any, case_id: Any, anchors: dict[str, dict[str, Any]], outline: list[dict[str, Any]], findings: Findings) -> None:
    if not isinstance(notes, dict):
        findings.error("NOTES_NOT_OBJECT", "notes", "notes.json must contain an object")
        return
    if notes.get("case_id") != case_id:
        findings.error("CASE_ID_MISMATCH", "notes.case_id", "notes case_id differs from case.json")
    if notes.get("status") not in STATUSES:
        findings.error("INVALID_STATUS", "notes.status", f"status must be one of {sorted(STATUSES)}")
    if not nonempty(case_id):
        findings.error("MISSING_CASE_ID", "case.json", "case_id (or id) must be a non-empty value")
    card = notes.get("paper_card")
    if not isinstance(card, dict):
        findings.error("MISSING_PAPER_CARD", "notes.paper_card", "paper_card object is required")
    else:
        for field in CARD_FIELDS:
            if field not in card:
                findings.error("MISSING_CARD_FIELD", f"notes.paper_card.{field}", f"paper card field {field} is missing")
            elif not isinstance(card[field], list) or not card[field]:
                findings.error("EMPTY_CARD_FIELD", f"notes.paper_card.{field}",
                               "use one or more notes; an explicit not_reported note is valid after a documented search")
    expected_outline = [(entry.get("source_id"), entry.get("section"), entry.get("order"))
                        for entry in outline if isinstance(entry, dict)]
    expected_outline.sort(key=lambda item: (str(item[0]), item[2] if isinstance(item[2], int) else 0))
    actual_outline = []
    for index, section in enumerate(as_list(notes.get("sections"))):
        path = f"notes.sections[{index}]"
        if not isinstance(section, dict):
            findings.error("INVALID_SECTION", path, "section note must be an object")
            continue
        actual_outline.append((section.get("source_id"), section.get("section"), section.get("order")))
        coverage = section.get("coverage_status", "covered")
        if coverage not in {"covered", "partial", "out_of_scope", "unreadable"}:
            findings.error("INVALID_COVERAGE_STATUS", path + ".coverage_status", "unknown coverage status")
        if coverage == "covered" and not isinstance(section.get("purpose"), dict):
            findings.error("MISSING_SECTION_PURPOSE", path + ".purpose", "covered sections require an evidence-linked purpose note")
        if coverage == "covered" and not as_list(section.get("notes")):
            findings.error("EMPTY_SECTION", path + ".notes", "covered sections require at least one key note")
        if coverage != "covered" and not nonempty(section.get("coverage_reason")):
            findings.error("MISSING_COVERAGE_REASON", path + ".coverage_reason", "non-covered sections require an actionable reason")
    if actual_outline != expected_outline:
        findings.error("SECTION_COVERAGE_MISMATCH", "notes.sections",
                       "section source/headings/order must exactly match evidence.outline; do not substitute a generic outline")
    note_ids: dict[str, str] = {}
    uncertainty_items = as_list(notes.get("uncertainty"))
    unreported_uncertainties = set()
    conflict_uncertainties = set()
    uncertainty_ids = set()
    for index, item in enumerate(uncertainty_items):
        path = f"notes.uncertainty[{index}]"
        if not isinstance(item, dict):
            findings.error("INVALID_UNCERTAINTY", path, "uncertainty must be an object")
            continue
        for field in ("id", "kind", "description"):
            if not nonempty(item.get(field)):
                findings.error("MISSING_UNCERTAINTY_FIELD", f"{path}.{field}", f"{field} is required")
        if item.get("id") in uncertainty_ids:
            findings.error("DUPLICATE_UNCERTAINTY_ID", path, f"duplicate uncertainty ID {item.get('id')}")
        uncertainty_ids.add(item.get("id"))
        related = as_list(item.get("related_ids"))
        if item.get("kind") == "not_reported":
            unreported_uncertainties.update(str(value) for value in related)
        if item.get("kind") == "conflict":
            conflict_uncertainties.update(str(value) for value in related)
    for note, path, section_context, note_role in iter_notes(notes):
        note_id = note.get("id")
        if not nonempty(note_id):
            findings.error("MISSING_NOTE_ID", path + ".id", "stable note ID is required")
        elif str(note_id) in note_ids:
            findings.error("DUPLICATE_NOTE_ID", path + ".id", f"ID already used at {note_ids[str(note_id)]}")
        else:
            note_ids[str(note_id)] = path + ".id"
        for field in ("text", "type", "strength"):
            if not nonempty(note.get(field)):
                findings.error("MISSING_NOTE_FIELD", f"{path}.{field}", f"{field} is required")
        note_type = note.get("type")
        if note_type not in NOTE_TYPES:
            findings.error("INVALID_NOTE_TYPE", path + ".type", f"type must be one of {sorted(NOTE_TYPES)}")
        if note.get("strength") not in STRENGTHS:
            findings.error("INVALID_CLAIM_STRENGTH", path + ".strength", f"strength must be one of {sorted(STRENGTHS)}")
        if not isinstance(note.get("key"), bool):
            findings.error("MISSING_NOTE_KEY", path + ".key", "key must be explicit true or false")
        references = note.get("evidence")
        if not isinstance(references, list):
            findings.error("INVALID_EVIDENCE_LIST", path + ".evidence", "evidence must be an array")
            references = []
        if note_type == "not_reported":
            if references:
                findings.error("UNREPORTED_WITH_EVIDENCE", path + ".evidence",
                               "not_reported is a search outcome, not a sourced factual assertion; use search_scope instead")
            if note.get("strength") != "not_applicable":
                findings.error("UNREPORTED_STRENGTH", path + ".strength", "not_reported requires strength=not_applicable")
            if not nonempty(note.get("search_scope")):
                findings.error("MISSING_SEARCH_SCOPE", path + ".search_scope", "document sections/materials searched before saying not reported")
            if str(note_id) not in unreported_uncertainties:
                findings.error("MISSING_NOT_REPORTED_UNCERTAINTY", "notes.uncertainty",
                               f"not_reported note {note_id} needs a related not_reported uncertainty")
        else:
            if note.get("key") is True and not references:
                findings.error("MISSING_EVIDENCE", path + ".evidence", "every key substantive note needs at least one anchor")
            if note.get("strength") == "not_applicable":
                findings.error("SUBSTANTIVE_NOT_APPLICABLE", path + ".strength", "substantive notes must preserve an actual claim strength")
        has_local_anchor = False
        for ref_index, reference in enumerate(references):
            ref_path = f"{path}.evidence[{ref_index}]"
            if not isinstance(reference, dict):
                findings.error("INVALID_EVIDENCE_REFERENCE", ref_path, "evidence reference must be an object")
                continue
            anchor = anchors.get(reference.get("anchor_id"))
            if anchor is None:
                findings.error("UNKNOWN_ANCHOR", ref_path + ".anchor_id", f"unknown anchor {reference.get('anchor_id')}")
                continue
            quote = reference.get("quote")
            if not isinstance(quote, str) or not quote:
                findings.error("MISSING_QUOTE", ref_path + ".quote", "a short verbatim quote is required")
            elif len(quote) > MAX_QUOTE_CHARS:
                findings.error("QUOTE_TOO_LONG", ref_path + ".quote", f"quote exceeds {MAX_QUOTE_CHARS} characters")
            elif quote not in str(anchor.get("text", "")):
                findings.error("INVALID_QUOTE", ref_path + ".quote", "quote is not an exact substring of the registered anchor text")
            if section_context and (anchor.get("source_id"), anchor.get("section")) == section_context:
                has_local_anchor = True
        if note_role == "section" and note_type != "not_reported" and note.get("key") is True and references and not has_local_anchor:
            findings.error("SECTION_ANCHOR_MISMATCH", path, "a section note needs at least one anchor in its own section; extra cross-section premises are allowed")
        if note_role == "knowledge_point":
            if not nonempty(note.get("canonical_name")):
                findings.error("MISSING_CANONICAL_NAME", path + ".canonical_name", "searchable canonical_name is required")
            for field in ("aliases", "tags"):
                if not isinstance(note.get(field), list):
                    findings.error("INVALID_KNOWLEDGE_LIST", f"{path}.{field}", f"{field} must be an array (possibly empty)")
    points = [point for point in as_list(notes.get("knowledge_points")) if isinstance(point, dict)]
    names: dict[str, list[dict[str, Any]]] = {}
    statements: dict[str, list[dict[str, Any]]] = {}
    for point in points:
        names.setdefault(identity_key(point.get("canonical_name", "")), []).append(point)
        statements.setdefault(normalize(point.get("text", "")), []).append(point)
    for variants in names.values():
        if len(variants) > 1:
            groups = {point.get("conflict_group") for point in variants}
            if len(groups) != 1 or None in groups:
                findings.error("DUPLICATE_KNOWLEDGE_POINT", "notes.knowledge_points",
                               f"canonical names collide: {[point.get('id') for point in variants]}; merge semantically or declare a real conflict")
    for key, variants in statements.items():
        if key and len(variants) > 1:
            findings.error("DUPLICATE_STATEMENT", "notes.knowledge_points",
                           f"duplicate normalized statements: {[point.get('id') for point in variants]}")
    alias_owners: dict[str, str] = {}
    for point in points:
        point_id = str(point.get("id"))
        for alias in [point.get("canonical_name", "")] + as_list(point.get("aliases")):
            key = identity_key(alias)
            if not key:
                continue
            owner = alias_owners.get(key)
            if owner and owner != point_id:
                owner_point = next((item for item in points if str(item.get("id")) == owner), {})
                if not point.get("conflict_group") or point.get("conflict_group") != owner_point.get("conflict_group"):
                    findings.error("DUPLICATE_ALIAS", "notes.knowledge_points",
                                   f"alias {alias!r} is shared by {owner} and {point_id}; deduplicate or disambiguate")
            else:
                alias_owners[key] = point_id
    conflict_records = {}
    for index, conflict in enumerate(as_list(notes.get("conflicts"))):
        path = f"notes.conflicts[{index}]"
        if not isinstance(conflict, dict):
            findings.error("INVALID_CONFLICT", path, "conflict must be an object")
            continue
        conflict_id = conflict.get("conflict_id")
        if not nonempty(conflict_id):
            findings.error("MISSING_CONFLICT_ID", path, "conflict_id is required")
            continue
        if conflict_id in conflict_records:
            findings.error("DUPLICATE_CONFLICT_ID", path, f"duplicate conflict_id {conflict_id}")
        conflict_records[conflict_id] = conflict
        members = as_list(conflict.get("knowledge_point_ids"))
        if len(members) < 2 or len(set(members)) != len(members):
            findings.error("INVALID_CONFLICT_MEMBERS", path + ".knowledge_point_ids", "retain at least two distinct knowledge point IDs")
        for member in members:
            point = next((item for item in points if item.get("id") == member), None)
            if point is None:
                findings.error("CONFLICT_MEMBER_MISSING", path, f"knowledge point {member} does not exist")
            elif point.get("conflict_group") != conflict_id:
                findings.error("CONFLICT_BACKLINK_MISSING", path, f"knowledge point {member} does not backlink {conflict_id}")
        if conflict.get("status") not in CONFLICT_STATUSES:
            findings.error("INVALID_CONFLICT_STATUS", path + ".status", f"status must be one of {sorted(CONFLICT_STATUSES)}")
        if not nonempty(conflict.get("description")):
            findings.error("MISSING_CONFLICT_DESCRIPTION", path + ".description", "explain the conflict or differing scopes without erasing either statement")
        if conflict.get("status") == "unresolved" and str(conflict_id) not in conflict_uncertainties:
            findings.error("MISSING_CONFLICT_UNCERTAINTY", "notes.uncertainty", f"unresolved conflict {conflict_id} requires a related uncertainty")
    declared_groups = {point.get("conflict_group") for point in points if point.get("conflict_group")}
    for group in declared_groups:
        if group not in conflict_records:
            findings.error("UNDECLARED_CONFLICT", "notes.conflicts", f"conflict_group {group} has no conflicts record")
        else:
            expected = set(as_list(conflict_records[group].get("knowledge_point_ids")))
            actual = {point.get("id") for point in points if point.get("conflict_group") == group}
            if expected != actual:
                findings.error("CONFLICT_SET_MISMATCH", "notes.conflicts", f"members for {group} must exactly match knowledge point backlinks")
    for index, record in enumerate(as_list(notes.get("change_records"))):
        if not isinstance(record, dict):
            findings.error("INVALID_CHANGE_RECORD", f"notes.change_records[{index}]", "change record must be an object")
            continue
        for field in ("id", "target", "before", "after", "reason"):
            if field not in record:
                findings.error("MISSING_CHANGE_FIELD", f"notes.change_records[{index}].{field}", f"{field} is required (before/after may be null)")


def expand_notes(notes: dict[str, Any], anchors: dict[str, dict[str, Any]]) -> dict[str, Any]:
    expanded = copy.deepcopy(notes)
    for note, _, _, _ in iter_notes(expanded):
        references = note.get("evidence")
        if not isinstance(references, list):
            continue
        expanded_refs = []
        for reference in references:
            if isinstance(reference, dict) and reference.get("anchor_id") in anchors:
                expanded_refs.append(expanded_reference(reference, anchors[reference["anchor_id"]]))
            else:
                expanded_refs.append(copy.deepcopy(reference))
        note["evidence"] = expanded_refs
    expanded.pop("contract_values", None)
    return expanded


def locator_text(reference: dict[str, Any]) -> str:
    fields = []
    for field, label in (("source_id", "source"), ("section", "section"), ("paragraph", "paragraph"),
                         ("page", "page"), ("figure_table", "figure/table"), ("anchor_id", "anchor")):
        if nonempty(reference.get(field)):
            value = reference[field]
            if isinstance(value, (list, dict)):
                value = json.dumps(value, ensure_ascii=False, sort_keys=True)
            fields.append(f"{label}={value}")
    return "; ".join(fields) if fields else "unresolved anchor"


def render_note(note: dict[str, Any]) -> list[str]:
    text = str(note.get("text", "[missing note text]")).replace("\n", " ")
    lines = [f"- **{note.get('id', '[missing ID]')}** — {text}",
             f"  - type=`{note.get('type')}`; strength=`{note.get('strength')}`; key=`{note.get('key')}`"]
    if note.get("type") == "not_reported":
        lines.append(f"  - search_scope: {note.get('search_scope', '[missing]')}")
    if "canonical_name" in note:
        lines.append(f"  - canonical_name: {note.get('canonical_name')}; aliases: {note.get('aliases', [])}; tags: {note.get('tags', [])}")
        if note.get("conflict_group"):
            lines.append(f"  - conflict_group: `{note['conflict_group']}`")
    references = note.get("evidence") if isinstance(note.get("evidence"), list) else []
    for reference in references:
        if not isinstance(reference, dict):
            lines.append(f"  - invalid evidence reference: {reference}")
            continue
        lines.append(f"  - evidence: {locator_text(reference)}")
        lines.append(f"    > {str(reference.get('quote', '[missing quote]')).replace(chr(10), ' ')}")
    return lines


def render_markdown(notes: dict[str, Any], sources: list[dict[str, Any]], validation: dict[str, Any]) -> str:
    lines = ["# Structured reading notes", "", f"- case_id: `{notes.get('case_id')}`",
             f"- status: `{notes.get('status')}`", f"- deterministic QA: `{validation['status']}` "
             f"({validation['error_count']} errors, {validation['warning_count']} warnings)",
             "- Semantic accuracy still requires reading the cited source; deterministic QA is not scientific endorsement.", ""]
    paper = notes.get("paper") if isinstance(notes.get("paper"), dict) else {}
    lines += ["## Paper", "", f"- title: {paper.get('title') or '[not supplied]'}",
              f"- citation: {paper.get('citation') or '[not supplied]'}", "", "## Paper card", ""]
    for field in CARD_FIELDS:
        lines += [f"### {field}", ""]
        for note in as_list((notes.get("paper_card") or {}).get(field)):
            if isinstance(note, dict):
                lines += render_note(note)
        lines.append("")
    lines += ["## Section-aligned argument flow", ""]
    for index, section in enumerate(as_list(notes.get("sections"))):
        if not isinstance(section, dict):
            continue
        lines += [f"### {section.get('order', index + 1)}. {section.get('section', '[missing section]')}", "",
                  f"source_id=`{section.get('source_id')}`; coverage=`{section.get('coverage_status', 'covered')}`", ""]
        if section.get("coverage_reason"):
            lines += [f"coverage_reason: {section['coverage_reason']}", ""]
        if isinstance(section.get("purpose"), dict):
            lines += ["#### Purpose", ""] + render_note(section["purpose"]) + [""]
        lines += ["#### Key notes", ""]
        for note in as_list(section.get("notes")):
            if isinstance(note, dict):
                lines += render_note(note)
        if isinstance(section.get("transition_to_next"), dict):
            lines += ["", "#### Transition / reader synthesis", ""] + render_note(section["transition_to_next"])
        lines.append("")
    lines += ["## Task-specific results", ""]
    if not as_list(notes.get("task_results")):
        lines += ["No separate task-specific answers beyond the paper card and section notes.", ""]
    for task in as_list(notes.get("task_results")):
        if not isinstance(task, dict):
            continue
        lines += [f"### {task.get('id', '[task]')} — {task.get('question', '')}", "",
                  f"status=`{task.get('status', notes.get('status'))}`", ""]
        for note in as_list(task.get("notes")):
            if isinstance(note, dict):
                lines += render_note(note)
        lines.append("")
    lines += ["## Searchable knowledge points", ""]
    for point in as_list(notes.get("knowledge_points")):
        if isinstance(point, dict):
            lines += render_note(point) + [""]
    lines += ["## Preserved conflicts", ""]
    if not as_list(notes.get("conflicts")):
        lines += ["No declared conflict. This absence is not a deterministic proof that none exists.", ""]
    for conflict in as_list(notes.get("conflicts")):
        if isinstance(conflict, dict):
            lines += [f"- **{conflict.get('conflict_id')}** (`{conflict.get('status')}`): {conflict.get('description')}",
                      f"  - members: {conflict.get('knowledge_point_ids')}"]
    lines += ["", "## Uncertainty / not reported", ""]
    for item in as_list(notes.get("uncertainty")):
        if isinstance(item, dict):
            lines.append(f"- **{item.get('id')}** ({item.get('kind')}): {item.get('description')} Related: {item.get('related_ids', [])}. Action: {item.get('action', '[not supplied]')}")
    lines += ["", "## Change records", ""]
    if not as_list(notes.get("change_records")):
        lines.append("No changes recorded.")
    for record in as_list(notes.get("change_records")):
        if isinstance(record, dict):
            lines.append(f"- **{record.get('id')}** target={record.get('target')}; before={record.get('before')!r}; after={record.get('after')!r}; reason={record.get('reason')}")
    lines += ["", "## Sources", ""]
    for source in sources:
        if isinstance(source, dict):
            lines.append(f"- `{source.get('source_id')}`: {source.get('path')}; sha256=`{source.get('sha256', 'not supplied')}`")
    lines += ["", "## Deterministic findings", ""]
    if not validation["findings"]:
        lines.append("No deterministic findings.")
    for item in validation["findings"]:
        lines.append(f"- `{item['severity']}` `{item['code']}` at `{item['path']}`: {item['message']}")
    return "\n".join(lines) + "\n"


def render_validation_markdown(report: dict[str, Any]) -> str:
    lines = ["# Deterministic validation", "", f"status: **{report['status']}**", "",
             f"errors: {report['error_count']}; warnings: {report['warning_count']}", "",
             "This report checks only encoded structure and provenance. It does not judge semantic correctness, completeness, deduplication quality, or scientific validity.", ""]
    if not report["findings"]:
        lines.append("No findings.")
    for item in report["findings"]:
        lines.append(f"- **{item['severity']} / {item['code']}** — `{item['path']}`: {item['message']}")
    return "\n".join(lines) + "\n"


def context_issues(loaded: dict[str, Any], context: Any, findings: Findings) -> None:
    if not isinstance(context, dict):
        findings.error("INVALID_RUN_CONTEXT", "work/run_context.json", "run init first and preserve its context")
        return
    if context.get("case_id") != loaded["case_id"]:
        findings.error("CONTEXT_CASE_MISMATCH", "work/run_context.json.case_id", "input case differs from initialized case")
    if context.get("task_sha256") != loaded["task_sha256"]:
        findings.error("TASK_CHANGED", "input/task.md", "task differs from the initialized task hash")
    if context.get("contract") != loaded["contract"]:
        findings.error("CONTRACT_CHANGED", "work/run_context.json.contract", "output_contract differs from initialized contract")
    if context.get("materials") != loaded["materials"]:
        findings.error("MATERIALS_CHANGED", "work/run_context.json.materials", "input material inventory/hash differs from initialization")
    for issue in context.get("issues", []):
        if isinstance(issue, dict):
            findings.add(issue.get("severity", "error"), issue.get("code", "INITIALIZATION_ISSUE"),
                         issue.get("path", "input"), issue.get("message", "initialization issue"))
    for message in loaded["task_issues"]:
        findings.error("TASK_UNREADABLE", "input/task.md", message)
    if loaded["contract"] is None:
        findings.error("CONTRACT_MISSING", "input/output_contract.json", "no actual output_contract found; result remains partial")
    elif not contract_descriptors(loaded["contract"]):
        findings.error("CONTRACT_FIELDS_MISSING", "input/output_contract.json", "could not identify any requested output fields")


def command_init(args: argparse.Namespace) -> int:
    input_dir, work_dir, output_dir = Path(args.input), Path(args.work), Path(args.output)
    loaded = load_input(input_dir, args.contract)
    work_dir.mkdir(parents=True, exist_ok=True)
    existing = [path for path in (work_dir / "run_context.json", work_dir / "evidence.json", work_dir / "notes.json") if path.exists()]
    if existing:
        raise InputError(f"init refuses to overwrite existing work files: {[str(path) for path in existing]}")
    issues = [{"severity": "error", "code": "TASK_UNREADABLE", "path": "input/task.md", "message": message}
              for message in loaded["task_issues"]]
    if loaded["contract"] is None:
        issues.append({"severity": "error", "code": "CONTRACT_MISSING", "path": "input/output_contract.json",
                       "message": "no actual output_contract found"})
    context = {
        "schema_version": SCHEMA_VERSION,
        "case_id": loaded["case_id"],
        "task": {"path": loaded["task_path"], "sha256": loaded["task_sha256"]},
        "task_sha256": loaded["task_sha256"],
        "contract_origin": loaded["contract_origin"],
        "contract": loaded["contract"],
        "materials": loaded["materials"],
        "issues": issues,
        "task_read_by_initializer": loaded["task_text"] is not None,
    }
    evidence = {
        "schema_version": SCHEMA_VERSION,
        "sources": [{"source_id": f"src-{index:03d}", **copy.deepcopy(material)}
                    for index, material in enumerate(loaded["materials"], 1)],
        "anchors": [],
        "outline": [],
    }
    notes = blank_notes(loaded["case_id"])
    write_json(work_dir / "run_context.json", context)
    write_json(work_dir / "evidence.json", evidence)
    write_json(work_dir / "notes.json", notes)
    early_findings = Findings()
    early_findings.warning("AWAITING_SEMANTIC_NOTES", "work/notes.json",
                           "initializer created an honest partial scaffold; agent must read materials and replace empty placeholders")
    for issue in issues:
        early_findings.add(issue["severity"], issue["code"], issue["path"], issue["message"])
    result = build_result(notes, loaded["contract"], evidence["sources"], early_findings)
    write_json(output_dir / "result.json", result)
    write_text(output_dir / "notes.md", "# Structured reading notes\n\nstatus: `partial`\n\nSemantic reading has not completed. Edit `work/evidence.json` and `work/notes.json`, then run `finalize`; do not treat this scaffold as a scientific answer.\n")
    write_json(output_dir / "notes.json", expand_notes(notes, {}))
    report = early_findings.report("partial")
    write_json(output_dir / "validation.json", report)
    write_text(output_dir / "validation.md", render_validation_markdown(report))
    print(f"initialized partial scaffold: {len(loaded['materials'])} material(s), case_id={loaded['case_id']!r}")
    return 0


def command_finalize(args: argparse.Namespace) -> int:
    input_dir, work_dir, output_dir = Path(args.input), Path(args.work), Path(args.output)
    loaded = load_input(input_dir, args.contract)
    context = read_json(work_dir / "run_context.json")
    evidence = read_json(work_dir / "evidence.json")
    notes = read_json(work_dir / "notes.json")
    findings = Findings()
    context_issues(loaded, context, findings)
    sources_by_id, anchors, outline, sources = validate_evidence(evidence, loaded["materials"], findings)
    validate_notes(notes, loaded["case_id"], anchors, outline, findings)
    if not isinstance(notes, dict):
        notes = blank_notes(loaded["case_id"])
    expanded = expand_notes(notes, anchors)
    if findings.error_count and expanded.get("status") == "success":
        expanded["status"] = "partial"
        findings.warning("STATUS_DOWNGRADED", "notes.status", "validation errors prevent success; output status changed to partial")
    result_input = copy.deepcopy(expanded)
    result_input["contract_values"] = copy.deepcopy(notes.get("contract_values", {}))
    result = build_result(result_input, loaded["contract"], sources, findings)
    for field, descriptor in contract_descriptors(loaded["contract"]).items():
        if field in result:
            validate_descriptor(field, result[field], descriptor, findings)
    if findings.error_count and result.get("status") == "success":
        result["status"] = "partial"
        expanded["status"] = "partial"
    report_status = "fail" if findings.error_count else "pass"
    report = findings.report(report_status)
    write_json(output_dir / "notes.json", expanded)
    write_text(output_dir / "notes.md", render_markdown(expanded, sources, report))
    write_json(output_dir / "validation.json", report)
    write_text(output_dir / "validation.md", render_validation_markdown(report))
    # Guard after editable artifacts exist; include its findings before the final result write.
    guard = Findings()
    validate_result_shape(result, loaded["case_id"], loaded["contract"], output_dir, guard)
    for item in guard.items:
        findings.add(item["severity"], item["code"], item["path"], item["message"])
    if findings.error_count and result.get("status") == "success":
        result["status"] = "partial"
        expanded["status"] = "partial"
        write_json(output_dir / "notes.json", expanded)
        write_text(output_dir / "notes.md", render_markdown(expanded, sources, findings.report("fail")))
    report = findings.report("fail" if findings.error_count else "pass")
    write_json(output_dir / "validation.json", report)
    write_text(output_dir / "validation.md", render_validation_markdown(report))
    write_json(output_dir / "result.json", result)
    print(f"finalize {report['status']}: {findings.error_count} errors, {findings.warning_count} warnings; output={output_dir}")
    return 1 if findings.error_count else 0


def command_check_result(args: argparse.Namespace) -> int:
    input_dir, output_dir = Path(args.input), Path(args.output)
    loaded = load_input(input_dir, args.contract)
    result = read_json(output_dir / "result.json")
    findings = Findings()
    if loaded["contract"] is None:
        findings.error("CONTRACT_MISSING", "input/output_contract.json", "cannot check result without actual output_contract")
    validate_result_shape(result, loaded["case_id"], loaded["contract"], output_dir, findings)
    if isinstance(result, dict) and isinstance(result.get("main_output"), str):
        notes_path = output_dir / result["main_output"]
        if notes_path.is_file() and isinstance(result.get("status"), str):
            text = notes_path.read_text(encoding="utf-8")
            if f"status: `{result['status']}`" not in text:
                findings.error("STATUS_ARTIFACT_MISMATCH", "result.status", "editable notes do not display the result status")
    report = findings.report("fail" if findings.error_count else "pass")
    destination = Path(args.report) if args.report else output_dir / "result-guard.json"
    write_json(destination, report)
    print(f"check-result {report['status']}: {findings.error_count} errors, {findings.warning_count} warnings; report={destination}")
    return 1 if findings.error_count else 0


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description=__doc__)
    sub = root.add_subparsers(dest="command", required=True)
    for name, help_text in (("init", "inventory actual input and write an honest partial scaffold"),
                            ("finalize", "validate evidence/notes and package editable outputs"),
                            ("check-result", "independently check an existing result against the actual contract")):
        command = sub.add_parser(name, help=help_text)
        command.add_argument("--input", required=True, help="official: /input")
        command.add_argument("--output", required=True, help="official: /app/output")
        command.add_argument("--contract", help="optional contract path, relative to input if not absolute")
        if name in {"init", "finalize"}:
            command.add_argument("--work", required=True, help="official: /app/work")
        if name == "check-result":
            command.add_argument("--report", help="guard JSON path; defaults to OUTPUT/result-guard.json")
    return root


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "init":
            return command_init(args)
        if args.command == "finalize":
            return command_finalize(args)
        return command_check_result(args)
    except InputError as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"filesystem error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Dependency-free input, source, contract and verification helpers."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

VERSION = "1.0.0"
TOOL_URI = "urn:local:tool:nanopub-atomic-evidence:1.0.0"
RESERVED = {"case_id", "status", "assertions", "sources", "uncertainty", "change_records", "artifacts", "validation"}
TEXT_SUFFIXES = {".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".html", ".htm", ".tex"}
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
PREDICATES = {
    "increases", "decreases", "improves", "reduces", "causes", "prevents",
    "associated_with", "correlated_with", "no_association_with", "not_different_from",
    "greater_than", "less_than", "equal_to", "located_in", "part_of", "has_property",
    "measured_value", "outperforms", "similar_to", "inhibits", "activates", "binds_to",
    "expressed_in", "other",
}
SUPPORT = {"direct", "indirect_inference", "unsupported"}
STATUSES = {"success", "partial", "unable_to_determine", "refused"}
UNCERTAINTY_TYPES = {"unsupported", "not_reported", "material_conflict", "extraction_loss", "low_confidence", "other"}


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps(value), encoding="utf-8", newline="\n")


def digest_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def digest_text(text: str) -> str:
    return digest_bytes(text.encode("utf-8"))


def safe_id(value: Any, fallback: str = "case") -> str:
    text = re.sub(r"[^A-Za-z0-9._-]+", "-", str(value or fallback)).strip("-.")
    return (text or fallback)[:120]


def local_uri(*parts: Any) -> str:
    return "urn:local:nanopub:" + ":".join(safe_id(part) for part in parts)


def finding(errors: list[dict], code: str, path: str, message: str, severity: str = "error") -> None:
    errors.append({"severity": severity, "code": code, "path": path, "message": message})


def anchors_for(source_id: str, text: str) -> list[dict]:
    """Create exact paragraph anchors; form-feed is an explicit page boundary."""
    anchors: list[dict] = []
    page_offset = 0
    for page_index, page_text in enumerate(text.split("\f"), 1):
        paragraph = 0
        for match in re.finditer(r"\S[\s\S]*?(?=\n[ \t]*\n|$)", page_text):
            raw = match.group(0).rstrip()
            if not raw:
                continue
            paragraph += 1
            start = match.start()
            end = start + len(raw)
            excerpt = page_text[start:end]
            anchors.append({
                "anchor_id": f"{source_id}-p{page_index:03d}-para{paragraph:03d}",
                "source_id": source_id,
                "page": page_index,
                "paragraph": paragraph,
                "char_start": page_offset + start,
                "char_end": page_offset + end,
                "text": excerpt,
                "text_sha256": digest_text(excerpt),
            })
        page_offset += len(page_text) + 1
    return anchors


def empty_metadata() -> dict:
    return {"title": "not_reported", "authors": "not_reported", "year": "not_reported", "version": "not_reported", "identifiers": []}


def normalize_metadata(value: Any) -> dict:
    result = empty_metadata()
    if not isinstance(value, dict):
        return result
    for key in ("title", "year", "version"):
        item = value.get(key, "not_reported")
        result[key] = item if isinstance(item, (str, int)) and str(item).strip() else "not_reported"
        if key != "title":
            result[key] = str(result[key])
    authors = value.get("authors", "not_reported")
    if isinstance(authors, list) and authors and all(isinstance(x, str) and x.strip() for x in authors):
        result["authors"] = authors
    elif isinstance(authors, str) and authors.strip():
        result["authors"] = authors
    identifiers = value.get("identifiers", [])
    if isinstance(identifiers, list):
        clean = []
        for item in identifiers:
            if isinstance(item, dict) and isinstance(item.get("type"), str) and isinstance(item.get("value"), str):
                if item["type"].strip() and item["value"].strip():
                    clean.append({"type": item["type"].strip(), "value": item["value"].strip(), "basis": item.get("basis", "material")})
        result["identifiers"] = clean
    return result


def material_files(input_dir: Path) -> list[Path]:
    excluded = {"case.json", "task.md", "output_contract.json"}
    files = []
    for path in input_dir.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"symlink input is not supported: {path}")
        if path.is_file() and path.name not in excluded and not any(part.startswith(".") for part in path.relative_to(input_dir).parts):
            files.append(path)
    return sorted(files, key=lambda p: p.relative_to(input_dir).as_posix())


def build_source(input_dir: Path, path: Path, index: int) -> dict:
    relative = path.relative_to(input_dir).as_posix()
    raw = path.read_bytes()
    source = {
        "source_id": f"src-{index:03d}", "material_path": relative, "sha256": digest_bytes(raw),
        "bytes": len(raw), "metadata": empty_metadata(), "anchors": [], "extraction_status": "needs_agent_extraction",
    }
    if path.suffix.lower() in TEXT_SUFFIXES:
        try:
            text = raw.decode("utf-8")
            source["anchors"] = anchors_for(source["source_id"], text)
            source["text_sha256"] = digest_text(text)
            source["extraction_status"] = "text" if source["anchors"] else "empty"
        except UnicodeDecodeError:
            source["extraction_status"] = "invalid_utf8_needs_agent_extraction"
    return source


def parse_contract(case: dict, input_dir: Path) -> list[dict]:
    value: Any = case.get("output_contract", case.get("outputContract"))
    contract_path = input_dir / "output_contract.json"
    if contract_path.is_file():
        value = read_json(contract_path)
    descriptors: list[dict] = []
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str):
                descriptors.append({"name": item, "required": True, "default": None})
            elif isinstance(item, dict) and isinstance(item.get("name", item.get("key")), str):
                descriptors.append({"name": item.get("name", item.get("key")), "required": bool(item.get("required", True)), "default": item.get("default")})
    elif isinstance(value, dict):
        raw_fields = value.get("fields")
        if isinstance(raw_fields, list):
            return parse_contract({"output_contract": raw_fields}, Path("/nonexistent"))
        if isinstance(value.get("properties"), dict):
            required = set(value.get("required", []))
            for name, spec in value["properties"].items():
                descriptors.append({"name": name, "required": name in required, "default": spec.get("default") if isinstance(spec, dict) else None})
        elif raw_fields is None:
            for name, spec in value.items():
                if name in {"title", "description", "$schema", "type"}:
                    continue
                if isinstance(spec, dict):
                    descriptors.append({"name": name, "required": bool(spec.get("required", True)), "default": spec.get("default")})
                else:
                    descriptors.append({"name": name, "required": True, "default": spec})
    seen = set()
    output = []
    for descriptor in descriptors:
        name = descriptor["name"]
        if not name or name in seen or not isinstance(name, str):
            continue
        seen.add(name)
        output.append(descriptor)
    return output


def public_source(source: dict, used_anchors: set[str] | None = None) -> dict:
    result = {k: v for k, v in source.items() if k != "anchors"}
    selected = source.get("anchors", [])
    if used_anchors is not None:
        selected = [a for a in selected if a["anchor_id"] in used_anchors]
    result["anchors"] = selected
    return result


def context_public(context: dict) -> dict:
    """Do not overwrite the source registry; this just records immutable input hashes."""
    return {"case_id": context["case_id"], "task_sha256": context["task_sha256"], "case_sha256": context["case_sha256"], "output_contract_fields": context["output_contract_fields"]}

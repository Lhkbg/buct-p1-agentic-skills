#!/usr/bin/env python3
"""Deterministic QA for academic polishing; it never judges language quality.

Only Python's standard library is used. Exit codes: 0 pass, 1 QA failure,
2 unreadable or malformed input. All generated artifacts go to --output-dir.
"""
from __future__ import annotations

import argparse
import collections
import difflib
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

ALLOWED_TYPES = {
    "grammar", "syntax", "spelling", "punctuation", "word_choice",
    "collocation", "concision", "clarity", "academic_tone", "audience_fit",
    "terminology", "abbreviation", "translation", "structure", "formatting",
    "protected_token_restoration", "none",
}
REQUIRED_RECORD_FIELDS = {
    "id", "section", "sentence_id", "kind", "original", "revised",
    "types", "reason", "sources", "semantic_review",
}
REQUIRED_RESULT_FIELDS = {
    "case_id", "output_contract", "status", "primary_output", "sources",
    "uncertainty", "material_gaps", "human_review", "change_records", "qa",
}

PROTECTED_PATTERNS = {
    "code": [
        re.compile(r"```.*?```|~~~.*?~~~", re.S),
        re.compile(r"(?<!`)`[^`\n]+`(?!`)"),
    ],
    "formula": [
        re.compile(r"\\begin\{(?:equation|align|gather|multline|eqnarray)\*?\}.*?\\end\{(?:equation|align|gather|multline|eqnarray)\*?\}", re.S),
        re.compile(r"(?<!\\)\$\$.*?(?<!\\)\$\$", re.S),
        re.compile(r"\\\[.*?\\\]|\\\(.*?\\\)", re.S),
        re.compile(r"(?<!\$)\$(?!\$).*?(?<!\\)\$(?!\$)", re.S),
    ],
    "citation": [
        re.compile(r"\\(?:cite\w*|ref|eqref|autoref|cref|Cref)(?:\s*\[[^\]\n]*\])?\s*\{[^{}\n]+\}"),
        re.compile(r"\[\s*\d+(?:\s*(?:,|;|–|—|-)\s*\d+)*\s*\]"),
        re.compile(r"\b(?:doi:\s*10\.\d{4,9}/[^\s<>]+|https?://[^\s<>]+)", re.I),
    ],
    "figure_table": [
        re.compile(r"\b(?:(?:Supplementary|Extended\s+Data)\s+(?:Figure|Table)|Figure|Fig\.?|Table)\s+[A-Z]?\d+(?:[.\-–][A-Za-z0-9]+)*[a-z]?", re.I),
        re.compile(r"(?:附图|附表|图|表)\s*[A-Z]?\d+(?:[.\-–][A-Za-z0-9]+)*[a-z]?", re.I),
    ],
    "number_unit": [
        re.compile(
            r"(?<![A-Za-z0-9_])[-+−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
            r"(?:[eE][-+]?\d+)?(?:\s*(?:%|％|‰|ppm|ppb|ppt|mol(?:/L)?|mM|μM|µM|uM|nM|"
            r"mg|kg|g|ng|μg|µg|ug|mL|µL|μL|uL|L|nm|μm|µm|um|mm|cm|km|m|"
            r"ms|ns|min|h|Hz|kHz|MHz|GHz|Pa|kPa|MPa|GPa|K|°C|℃|"
            r"小时|分钟|秒|天|日|月|年|倍|个|种|次))?",
            re.I
        ),
        re.compile(r"(?<![A-Za-z0-9_])[零〇一二两三四五六七八九十百千万亿]+(?:点[零〇一二两三四五六七八九]+)?(?=%|％|‰|倍|个|种|次|小时|分钟|秒|天|日|月|年)"),
    ],
}

SEMANTIC_PATTERNS = {
    "qualifier": [
        r"\bmay\b", r"\bmight\b", r"\bcould\b", r"\bcan\b", r"\blikely\b",
        r"\bunlikely\b", r"\bpossibly\b", r"\bapproximately\b", r"\broughly\b",
        r"\bsuggest(?:s|ed)?\b", r"\bindicat(?:e|es|ed)\b", r"\bappear(?:s|ed)?\s+to\b",
        r"\bup\s+to\b", r"\bat\s+least\b", r"\bat\s+most\b", r"\bno\s+more\s+than\b",
        r"\bdemonstrat(?:e|es|ed)\b", r"\bprov(?:e|es|ed)\b", r"\bconclusive(?:ly)?\b",
        r"可能", r"也许", r"大致", r"约(?:为|等于|有)?", r"近似", r"提示", r"表明",
        r"证明", r"证实", r"至少", r"至多", r"不超过", r"最多", r"必然",
    ],
    "causal_correlation": [
        r"\bassociat(?:e|es|ed)\s+with\b", r"\bcorrelat(?:e|es|ed)\s+with\b",
        r"\bpredict(?:s|ed)?\b", r"\bcaus(?:e|es|ed|al)\b", r"\blead(?:s|led)?\s+to\b",
        r"\bdrive(?:s|n)?\b", r"\bresult(?:s|ed)?\s+in\b", r"\bcontribut(?:e|es|ed)\s+to\b",
        r"相关", r"关联", r"预测", r"导致", r"引起", r"促成", r"驱动", r"因果",
    ],
    "negation": [
        r"\bnot\b", r"\bno\b", r"\bnone\b", r"\bneither\b", r"\bnor\b",
        r"\bnever\b", r"\bwithout\b", r"\bexcept\b", r"\brather\s+than\b",
        r"\bfail(?:s|ed)?\s+to\b", r"不(?:是|同|能|会|再|仅|只)?", r"没有", r"无(?:关|效|需)?",
        r"未(?:见|能|曾|发现)?", r"并非", r"而非", r"除非", r"除外",
    ],
    "condition": [
        r"\bif\b", r"\bunless\b", r"\bprovided\s+that\b", r"\bproviding\s+that\b",
        r"\bunder\b", r"\bwhen\b", r"\bonce\b", r"\bin\s+the\s+presence\s+of\b",
        r"\bsubject\s+to\b", r"如果", r"若", r"仅当", r"只要", r"只有", r"除非",
        r"在.{0,24}(?:条件|情况|存在)(?:下|中|时)", r"当",
    ],
    "quantifier": [
        r"\ball\b", r"\bany\b", r"\bsome\b", r"\bseveral\b", r"\bfew\b",
        r"\bmany\b", r"\bmost\b", r"\beach\b", r"\bevery\b", r"\bboth\b",
        r"\bnone\b", r"\bmajority\b", r"\bminority\b", r"\balways\b",
        r"\bnever\b", r"\boften\b", r"\brarely\b", r"\bonly\b",
        r"所有", r"全部", r"部分", r"一些", r"若干", r"少数", r"多数", r"大多",
        r"每个", r"各个", r"任何", r"仅", r"只", r"总是", r"从不", r"偶尔", r"经常",
    ],
}
SEMANTIC_RES = {
    category: [re.compile(pattern, re.I) for pattern in patterns]
    for category, patterns in SEMANTIC_PATTERNS.items()
}


class InputProblem(Exception):
    pass


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise InputProblem(f"Cannot read UTF-8 text {path}: {exc}") from exc


def read_json(path: Path) -> Any:
    try:
        return json.loads(read_text(path))
    except json.JSONDecodeError as exc:
        raise InputProblem(f"Invalid JSON {path}: line {exc.lineno}, column {exc.colno}: {exc.msg}") from exc


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def tokens(text: str, patterns: list[re.Pattern[str]]) -> list[str]:
    found: list[str] = []
    for pattern in patterns:
        found.extend(match.group(0) for match in pattern.finditer(text))
    return found


def token_delta(before: list[str], after: list[str]) -> dict[str, list[str]]:
    left = collections.Counter(before) - collections.Counter(after)
    right = collections.Counter(after) - collections.Counter(before)
    missing = sorted(item for item, count in left.items() for _ in range(count))
    added = sorted(item for item, count in right.items() for _ in range(count))
    return {"missing": missing, "added": added}


def semantic_inventory(text: str, category: str) -> list[str]:
    found: list[str] = []
    for pattern in SEMANTIC_RES[category]:
        found.extend(match.group(0).lower() for match in pattern.finditer(text))
    return found


def term_pattern(term: str, case_sensitive: bool) -> re.Pattern[str]:
    # ASCII word edges reduce subword matches; CJK terms intentionally use substring matching.
    escaped = re.escape(term)
    if term and term[0].isascii() and (term[0].isalnum() or term[0] == "_"):
        escaped = r"(?<![A-Za-z0-9_])" + escaped
    if term and term[-1].isascii() and (term[-1].isalnum() or term[-1] == "_"):
        escaped += r"(?![A-Za-z0-9_])"
    return re.compile(escaped, 0 if case_sensitive else re.I)


def term_count(text: str, term: str, case_sensitive: bool) -> int:
    if not term:
        return 0
    return len(term_pattern(term, case_sensitive).findall(text))


def init_ledger(source: str) -> list[dict[str, Any]]:
    """Create an exact-coverage draft ledger; Agent must make all edit decisions."""
    records: list[dict[str, Any]] = []
    section = ""
    fence: str | None = None
    block: list[str] = []

    def add(text: str, kind: str = "sentence") -> None:
        nonlocal records
        if not text or not text.strip():
            return
        number = len(records) + 1
        records.append({
            "id": f"C{number:04d}", "section": section,
            "sentence_id": f"S{number:04d}", "kind": kind,
            "original": text, "revised": text, "types": ["none"],
            "reason": "DRAFT: Agent must review and retain or minimally edit this segment.",
            "sources": [{"source_id": "src1", "locator": f"segment {number}"}],
            "semantic_review": {"readback": "Not yet reviewed.", "back_translation": None,
                                "status": "review_required"},
        })

    lines = source.splitlines(keepends=True)
    for line in lines:
        stripped = line.strip()
        if fence is not None:
            block.append(line)
            if stripped.startswith(fence):
                add("".join(block).rstrip("\r\n"), "display_block")
                block, fence = [], None
            continue
        if stripped.startswith(("```", "~~~")):
            fence, block = stripped[:3], [line]
            continue
        if not stripped:
            continue
        if stripped.startswith("#"):
            section = stripped.lstrip("#").strip()
            add(line.rstrip("\r\n"), "heading")
            continue
        # Preserve every non-whitespace character; split only at unambiguous terminal punctuation.
        start = 0
        for match in re.finditer(r"[.!?。！？]+[\"'”’)\]]*(?=\s|$)", line):
            end = match.end()
            segment = line[start:end].strip()
            add(segment)
            start = end
        tail = line[start:].strip()
        add(tail, "block" if not re.search(r"[.!?。！？]$", tail) else "sentence")
    if block:
        add("".join(block).rstrip("\r\n"), "display_block")
    return records


def check_records(source: str, polished: str, records: Any, errors: list[dict[str, Any]]) -> dict[str, int]:
    if not isinstance(records, list):
        errors.append({"code": "CHANGES_NOT_ARRAY", "detail": "changes.json must contain an array."})
        return {"records": 0, "changed": 0, "unchanged": 0}
    if not records and source.strip():
        errors.append({"code": "CHANGES_EMPTY", "detail": "A non-empty source needs a complete sentence/block ledger, including no-op rows."})
    ids: set[str] = set()
    source_cursor = polished_cursor = 0
    changed = unchanged = 0
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            errors.append({"code": "RECORD_NOT_OBJECT", "index": index})
            continue
        rid = str(record.get("id", f"index {index}"))
        missing = sorted(REQUIRED_RECORD_FIELDS - set(record))
        if missing:
            errors.append({"code": "RECORD_FIELDS_MISSING", "id": rid, "fields": missing})
            continue
        if rid in ids:
            errors.append({"code": "RECORD_ID_DUPLICATE", "id": rid})
        ids.add(rid)
        original, revised = record["original"], record["revised"]
        if not isinstance(original, str) or not original.strip() or not isinstance(revised, str) or not revised.strip():
            errors.append({"code": "RECORD_TEXT_EMPTY", "id": rid})
            continue
        pos = source.find(original, source_cursor)
        if pos < 0:
            errors.append({"code": "RECORD_ORIGINAL_NOT_FOUND_OR_OUT_OF_ORDER", "id": rid})
        else:
            gap = source[source_cursor:pos]
            if gap.strip():
                errors.append({"code": "SOURCE_LEDGER_GAP", "id": rid, "gap_excerpt": gap.strip()[:160]})
            source_cursor = pos + len(original)
        pos = polished.find(revised, polished_cursor)
        if pos < 0:
            errors.append({"code": "RECORD_REVISED_NOT_FOUND_OR_OUT_OF_ORDER", "id": rid})
        else:
            gap = polished[polished_cursor:pos]
            if gap.strip():
                errors.append({"code": "POLISHED_LEDGER_GAP", "id": rid, "gap_excerpt": gap.strip()[:160]})
            polished_cursor = pos + len(revised)
        types = record["types"]
        if not isinstance(types, list) or not types or any(t not in ALLOWED_TYPES for t in types):
            errors.append({"code": "RECORD_TYPES_INVALID", "id": rid, "value": types})
        elif original == revised:
            unchanged += 1
            if types != ["none"]:
                errors.append({"code": "UNCHANGED_TYPES_NOT_NONE", "id": rid})
        else:
            changed += 1
            if "none" in types:
                errors.append({"code": "CHANGED_TYPES_CONTAIN_NONE", "id": rid})
        if not isinstance(record["reason"], str) or len(record["reason"].strip()) < 4 or record["reason"].startswith("DRAFT:"):
            errors.append({"code": "RECORD_REASON_INADEQUATE", "id": rid})
        if not isinstance(record["sources"], list) or not record["sources"]:
            errors.append({"code": "RECORD_SOURCES_MISSING", "id": rid})
        review = record["semantic_review"]
        if not isinstance(review, dict) or review.get("status") not in {"pass", "review_required"}:
            errors.append({"code": "SEMANTIC_REVIEW_INVALID", "id": rid})
        elif original != revised and not str(review.get("readback", "")).strip():
            errors.append({"code": "READBACK_MISSING", "id": rid})
    if source[source_cursor:].strip():
        errors.append({"code": "SOURCE_LEDGER_INCOMPLETE", "excerpt": source[source_cursor:].strip()[:160]})
    if polished[polished_cursor:].strip():
        errors.append({"code": "POLISHED_LEDGER_INCOMPLETE", "excerpt": polished[polished_cursor:].strip()[:160]})
    return {"records": len(records), "changed": changed, "unchanged": unchanged}


def check_terminology(source: str, polished: str, data: Any, errors: list[dict[str, Any]]) -> dict[str, Any]:
    if isinstance(data, list):
        entries = data
        abbreviations: list[Any] = []
    elif isinstance(data, dict):
        entries = data.get("entries")
        abbreviations = data.get("abbreviations", [])
    else:
        entries = None
        abbreviations = []
    if not isinstance(entries, list):
        errors.append({"code": "TERMINOLOGY_ENTRIES_INVALID", "detail": "terminology.json requires an entries array."})
        return {"entries": 0, "abbreviations": 0}
    concepts: dict[tuple[str, bool], str] = {}
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict) or not str(entry.get("source", "")).strip() or not str(entry.get("approved", "")).strip():
            errors.append({"code": "TERM_ENTRY_INVALID", "index": index})
            continue
        src = str(entry["source"])
        approved = str(entry["approved"])
        variants = entry.get("variants", [])
        sensitive = bool(entry.get("case_sensitive", False))
        if not isinstance(variants, list) or not all(isinstance(v, str) for v in variants):
            errors.append({"code": "TERM_VARIANTS_INVALID", "source": src})
            continue
        key = (src if sensitive else src.casefold(), sensitive)
        if key in concepts and concepts[key] != approved:
            errors.append({"code": "GLOSSARY_CONFLICT", "source": src, "approved_values": [concepts[key], approved]})
        concepts[key] = approved
        src_count = term_count(source, src, sensitive)
        original_approved_count = term_count(source, approved, sensitive)
        revised_approved_count = term_count(polished, approved, sensitive)
        concept_in_source = src_count > 0 or original_approved_count > 0 or any(term_count(source, v, sensitive) for v in variants)
        if concept_in_source and revised_approved_count == 0:
            errors.append({"code": "TERM_APPROVED_MISSING", "source": src, "approved": approved})
        # Same-language polishing must not reduce existing canonical-term occurrences.
        if src.casefold() == approved.casefold() and revised_approved_count < original_approved_count:
            errors.append({"code": "TERM_COUNT_REDUCED", "term": approved, "before": original_approved_count, "after": revised_approved_count})
        for variant in variants:
            if variant == approved:
                continue
            count = term_count(polished, variant, sensitive)
            if count:
                errors.append({"code": "TERM_VARIANT_PRESENT", "source": src, "approved": approved, "variant": variant, "count": count})
    if not isinstance(abbreviations, list):
        errors.append({"code": "ABBREVIATIONS_INVALID"})
        abbreviations = []
    full_forms: dict[str, Any] = {}
    for item in abbreviations:
        if not isinstance(item, dict) or not item.get("abbr"):
            errors.append({"code": "ABBREVIATION_ENTRY_INVALID"})
            continue
        abbr, full = str(item["abbr"]), item.get("full_form")
        if abbr in full_forms and full != full_forms[abbr]:
            errors.append({"code": "ABBREVIATION_CONFLICT", "abbr": abbr, "full_forms": [full_forms[abbr], full]})
        full_forms[abbr] = full
    return {"entries": len(entries), "abbreviations": len(abbreviations)}


def locate_contract(case: Any) -> Any:
    if isinstance(case, dict) and "output_contract" in case:
        return case["output_contract"]
    if isinstance(case, dict) and isinstance(case.get("task"), dict) and "output_contract" in case["task"]:
        return case["task"]["output_contract"]
    return None


def check_contract(case: Any, result: Any, changes_path: Path, changes_md: Path,
                   output_dir: Path, record_count: int, errors: list[dict[str, Any]]) -> None:
    if not isinstance(case, dict):
        errors.append({"code": "CASE_NOT_OBJECT"})
        return
    if not isinstance(result, dict):
        errors.append({"code": "RESULT_NOT_OBJECT"})
        return
    missing = sorted(REQUIRED_RESULT_FIELDS - set(result))
    if missing:
        errors.append({"code": "RESULT_FIELDS_MISSING", "fields": missing})
    input_id = case.get("case_id", case.get("id"))
    if input_id is None:
        errors.append({"code": "CASE_ID_MISSING"})
    if "case_id" in result and result["case_id"] != input_id:
        errors.append({"code": "CASE_ID_MISMATCH", "expected": input_id, "actual": result["case_id"]})
    contract = locate_contract(case)
    if contract is None:
        errors.append({"code": "OUTPUT_CONTRACT_MISSING"})
    elif result.get("output_contract") != contract:
        errors.append({"code": "OUTPUT_CONTRACT_NOT_PRESERVED"})
    if isinstance(contract, dict):
        for key in contract:
            if key not in result:
                errors.append({"code": "CONTRACT_TOP_LEVEL_FIELD_MISSING", "field": key})
        required = contract.get("required_fields", [])
        if isinstance(required, list):
            for key in required:
                if isinstance(key, str) and key not in result:
                    errors.append({"code": "CONTRACT_REQUIRED_FIELD_MISSING", "field": key})
        required_outputs = contract.get("required_files", contract.get("required_outputs", []))
        if isinstance(required_outputs, list):
            for item in required_outputs:
                rel = item.get("path") if isinstance(item, dict) else item
                if isinstance(rel, str) and not (output_dir / rel).is_file():
                    errors.append({"code": "CONTRACT_OUTPUT_MISSING", "path": rel})
    if result.get("status") not in {"complete", "partial", "failed"}:
        errors.append({"code": "RESULT_STATUS_INVALID", "value": result.get("status")})
    for key in ("uncertainty", "material_gaps", "human_review"):
        if key in result and not isinstance(result[key], list):
            errors.append({"code": "RESULT_FIELD_NOT_ARRAY", "field": key})
    sources = result.get("sources")
    if not isinstance(sources, list) or (not sources and result.get("status") != "failed"):
        errors.append({"code": "RESULT_SOURCES_INVALID"})
    change_records = result.get("change_records")
    if isinstance(change_records, dict):
        if change_records.get("count") != record_count:
            errors.append({"code": "CHANGE_COUNT_MISMATCH", "expected": record_count, "actual": change_records.get("count")})
        if change_records.get("path") != changes_path.name:
            errors.append({"code": "CHANGE_PATH_MISMATCH", "expected": changes_path.name})
        if change_records.get("readable_path") != changes_md.name:
            errors.append({"code": "CHANGE_MD_PATH_MISMATCH", "expected": changes_md.name})
    else:
        errors.append({"code": "CHANGE_RECORDS_METADATA_INVALID"})
    qa = result.get("qa")
    if not isinstance(qa, dict) or not isinstance(qa.get("manual"), dict):
        errors.append({"code": "RESULT_QA_INVALID"})
    primary = result.get("primary_output")
    primary_path = primary.get("path") if isinstance(primary, dict) else primary
    if not isinstance(primary_path, str) or not primary_path:
        errors.append({"code": "PRIMARY_OUTPUT_PATH_INVALID"})
    elif not (output_dir / primary_path).is_file():
        errors.append({"code": "PRIMARY_OUTPUT_MISSING", "path": primary_path})


def check_source_links(records: Any, result: Any, errors: list[dict[str, Any]]) -> None:
    if not isinstance(result, dict) or not isinstance(result.get("sources"), list):
        return
    known: set[str] = set()
    for index, source in enumerate(result["sources"]):
        if not isinstance(source, dict) or any(not str(source.get(k, "")).strip() for k in ("source_id", "path", "locator", "role")):
            errors.append({"code": "SOURCE_ENTRY_INVALID", "index": index})
            continue
        sid = str(source["source_id"])
        if sid in known:
            errors.append({"code": "SOURCE_ID_DUPLICATE", "source_id": sid})
        known.add(sid)
    for index, record in enumerate(records if isinstance(records, list) else []):
        if not isinstance(record, dict) or not isinstance(record.get("sources"), list):
            continue
        rid = str(record.get("id", f"index {index}"))
        for link in record["sources"]:
            if not isinstance(link, dict) or not str(link.get("source_id", "")).strip() or not str(link.get("locator", "")).strip():
                errors.append({"code": "RECORD_SOURCE_LINK_INVALID", "id": rid})
            elif str(link["source_id"]) not in known:
                errors.append({"code": "RECORD_SOURCE_UNKNOWN", "id": rid, "source_id": link["source_id"]})


def run(args: argparse.Namespace) -> tuple[dict[str, Any], str]:
    source = read_text(args.source)
    polished = read_text(args.polished)
    records = read_json(args.changes)
    terminology = read_json(args.terminology)
    case = read_json(args.case)
    result = read_json(args.result)
    changes_md = read_text(args.changes_md)
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    counts = check_records(source, polished, records, errors)
    for record in records if isinstance(records, list) else []:
        if isinstance(record, dict) and str(record.get("id", "")) not in changes_md:
            errors.append({"code": "CHANGES_MD_ID_MISSING", "id": record.get("id")})

    protected: dict[str, Any] = {}
    for category, patterns in PROTECTED_PATTERNS.items():
        before, after = tokens(source, patterns), tokens(polished, patterns)
        delta = token_delta(before, after)
        protected[category] = {"source_count": len(before), "polished_count": len(after), **delta}
        if delta["missing"] or delta["added"]:
            errors.append({"code": "PROTECTED_TOKEN_CHANGED", "category": category, **delta})

    semantic: dict[str, Any] = {}
    for category in SEMANTIC_PATTERNS:
        before, after = semantic_inventory(source, category), semantic_inventory(polished, category)
        delta = token_delta(before, after)
        semantic[category] = {"source": before, "polished": after, **delta}
        if delta["missing"] or delta["added"]:
            finding = {"code": "SEMANTIC_MARKER_CHANGED", "category": category, **delta,
                       "action": "Read both sentences; restore the marker unless an authorized, evidence-based semantic correction is documented."}
            (errors if args.semantic_mode == "strict" else warnings).append(finding)
    terminology_summary = check_terminology(source, polished, terminology, errors)
    check_contract(case, result, args.changes, args.changes_md, args.output_dir, counts["records"], errors)
    check_source_links(records, result, errors)
    if errors and isinstance(result, dict) and result.get("status") == "complete":
        errors.append({"code": "COMPLETE_STATUS_WITH_QA_ERRORS"})
    if not errors and result.get("qa", {}).get("automated", {}).get("status") != "pass":
        errors.append({"code": "QA_STATUS_NOT_RECORDED_AS_PASS"})

    diff = "".join(difflib.unified_diff(
        source.splitlines(keepends=True), polished.splitlines(keepends=True),
        fromfile="source", tofile="polished", n=3,
    ))
    report = {
        "status": "fail" if errors else "pass",
        "source_sha256": sha256(source), "polished_sha256": sha256(polished),
        "source_characters": len(source), "polished_characters": len(polished),
        **counts,
        "protected_tokens": protected,
        "semantic_markers": semantic,
        "terminology": terminology_summary,
        "errors": errors, "warnings": warnings,
        "limitations": [
            "Literal token equality is intentionally conservative and does not prove semantic equivalence.",
            "Semantic checks are lexical alarms; negation scope, conditions, causality and back-translation require human/Agent reading.",
            "Glossary matching has no domain-specific lemmatization and may report inflection or context false positives.",
            "A pass is not a scientific-validity, grammar-quality, journal-compliance or official-benchmark claim.",
        ],
    }
    return report, diff


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--polished", type=Path)
    p.add_argument("--changes", type=Path)
    p.add_argument("--changes-md", type=Path)
    p.add_argument("--terminology", type=Path)
    p.add_argument("--case", type=Path)
    p.add_argument("--result", type=Path)
    p.add_argument("--output-dir", type=Path)
    p.add_argument("--semantic-mode", choices=["strict", "warn"], default="strict")
    p.add_argument("--init-ledger", type=Path, help="Write an exact-coverage no-op draft ledger, then exit.")
    return p


def main() -> int:
    args = parser().parse_args()
    try:
        if args.init_ledger:
            records = init_ledger(read_text(args.source))
            args.init_ledger.parent.mkdir(parents=True, exist_ok=True)
            args.init_ledger.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"Wrote {len(records)} draft records to {args.init_ledger}; Agent language review is still required.")
            return 0
        needed = ["polished", "changes", "changes_md", "terminology", "case", "result", "output_dir"]
        absent = [name for name in needed if getattr(args, name) is None]
        if absent:
            print("Missing arguments: " + ", ".join("--" + x.replace("_", "-") for x in absent), file=sys.stderr)
            return 2
        report, diff = run(args)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        (args.output_dir / "polishing.diff").write_text(diff, encoding="utf-8")
        (args.output_dir / "qa-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": report["status"], "records": report["records"],
                          "changed": report["changed"], "errors": len(report["errors"]),
                          "warnings": len(report["warnings"])}, ensure_ascii=False))
        if report["errors"]:
            for item in report["errors"]:
                print(f"ERROR {item['code']}: " + json.dumps(item, ensure_ascii=False), file=sys.stderr)
        return 1 if report["errors"] else 0
    except InputProblem as exc:
        print(f"INPUT ERROR: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"OUTPUT ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

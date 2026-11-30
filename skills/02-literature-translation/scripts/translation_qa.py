#!/usr/bin/env python3
"""Deterministic, dependency-free QA for aligned scientific translations.

Checks structure/coverage and literal preservation. Lexical relation checks are
conservative heuristics, not a proof of semantic equivalence.
Exit codes: 0 = no errors (warnings allowed), 1 = QA errors, 2 = bad input.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any, Iterable

VERSION = "1.0.0"
PROTECTED_RE = re.compile(r"\[\[(?:FORMULA|CITATION|NUMBER|UNIT|KEEP):[A-Za-z0-9_.:-]+\]\]")
FORMULA_PATTERNS = [
    re.compile(r"\\begin\{(?:equation|align|gather|multline|eqnarray)\*?\}.*?\\end\{(?:equation|align|gather|multline|eqnarray)\*?\}", re.S),
    re.compile(r"\$\$.+?\$\$", re.S),
    re.compile(r"(?<!\$)\$[^$\n]+\$(?!\$)"),
    re.compile(r"\\\[.*?\\\]", re.S),
    re.compile(r"\\\(.*?\\\)"),
    re.compile(r"\[\[FORMULA:[A-Za-z0-9_.:-]+\]\]"),
]
CITATION_PATTERNS = [
    re.compile(r"\\(?:cite|citep|citet|citealp|citeauthor|citeyear)\w*\{[^{}]+\}"),
    re.compile(r"\\(?:eqref|ref|autoref|cref|Cref)\{[^{}]+\}"),
    re.compile(r"\[(?:\d+(?:\s*[-–—,;]\s*\d+)*)\]"),
    re.compile(r"\[@[^\]\n]+\]"),
    re.compile(r"\([A-Z][A-Za-z'’\-]+(?:\s+(?:et\s+al\.|and|&|[A-Z][A-Za-z'’\-]+))*,?\s+(?:19|20)\d{2}[a-z]?\)"),
]
NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_])[-+−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?"
)
UNIT_VALUES = [
    "°C", "°F", "kg", "mg", "µg", "μg", "nm", "µm", "μm", "mm", "cm", "km",
    "mol", "mmol", "µmol", "μmol", "mM", "µM", "μM", "kHz", "MHz", "GHz",
    "kPa", "MPa", "GPa", "keV", "MeV", "GeV", "kJ", "mJ", "kW", "mW",
    "rpm", "bar", "atm", "min", "ms", "mL", "µL", "μL", "mV", "mA",
    "Hz", "Pa", "eV", "wt%", "vol%", "%", "m", "g", "s", "h", "K", "M",
    "V", "A", "J", "W", "L",
]
UNIT_RE = re.compile(
    r"(?<![A-Za-z0-9_])[-+−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
    r"(?:[eE][-+]?\d+)?\s*(?P<unit>" + "|".join(re.escape(x) for x in UNIT_VALUES) + r")(?![A-Za-z])"
)


class InputError(Exception):
    pass


def read_json(path: str) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise InputError(f"Cannot read JSON {path!r}: {exc}") from exc


def write_text(path: str, text: str) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def finding(code: str, severity: str, segment_id: str | None, message: str, **details: Any) -> dict[str, Any]:
    row: dict[str, Any] = {"code": code, "severity": severity, "segment_id": segment_id, "message": message}
    if details:
        row["details"] = details
    return row


def normalize_space(value: str) -> str:
    return " ".join(value.split())


def normalized_literal(value: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value))


def normalize_number(value: str) -> str:
    return value.replace("−", "-").replace(",", "")


def counter(values: Iterable[str]) -> dict[str, int]:
    return dict(sorted(collections.Counter(values).items()))


def extract_pattern(text: str, patterns: list[re.Pattern[str]], normalize=None) -> list[str]:
    spans: list[tuple[int, int, str]] = []
    for pattern in patterns:
        for match in pattern.finditer(text):
            if any(not (match.end() <= start or match.start() >= end) for start, end, _ in spans):
                continue
            value = match.group(0)
            spans.append((match.start(), match.end(), normalize(value) if normalize else value))
    return [value for _, _, value in sorted(spans)]


def mask_literals(text: str) -> str:
    chars = list(text)
    patterns = FORMULA_PATTERNS + CITATION_PATTERNS + [PROTECTED_RE]
    for pattern in patterns:
        for match in pattern.finditer(text):
            for index in range(match.start(), match.end()):
                chars[index] = " "
    return "".join(chars)


def numbers(text: str) -> list[str]:
    masked = mask_literals(text)
    return sorted(normalize_number(match.group(0)) for match in NUMBER_RE.finditer(masked))


def units(text: str) -> list[str]:
    masked = mask_literals(text)
    return sorted(match.group("unit").replace("µ", "μ") for match in UNIT_RE.finditer(masked))


def latin_term_pattern(term: str) -> re.Pattern[str]:
    flexible = re.escape(term.strip()).replace(r"\ ", r"\s+")
    if re.search(r"[A-Za-z]", term):
        return re.compile(r"(?<![A-Za-z0-9_])" + flexible + r"(?![A-Za-z0-9_])", re.I)
    return re.compile(flexible)


def occurs(text: str, marker: str) -> bool:
    if not marker:
        return False
    if re.search(r"[A-Za-z]", marker):
        return bool(latin_term_pattern(marker).search(text))
    return marker in text


def load_segments(data: Any, kind: str, findings: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    if not isinstance(data, dict) or not isinstance(data.get("segments"), list):
        raise InputError(f"{kind} JSON must be an object with a 'segments' array")
    rows: list[dict[str, Any]] = []
    mapping: dict[str, dict[str, Any]] = {}
    seen: dict[str, int] = collections.Counter()
    text_key = "source" if kind == "source" else "translation"
    for index, row in enumerate(data["segments"]):
        if not isinstance(row, dict):
            findings.append(finding("STRUCTURE_ERROR", "error", None, f"{kind} row {index} is not an object", row=index))
            continue
        segment_id = row.get("id")
        if not isinstance(segment_id, str) or not segment_id.strip():
            findings.append(finding("STRUCTURE_ERROR", "error", None, f"{kind} row {index} lacks a non-empty string id", row=index))
            continue
        if not isinstance(row.get(text_key), str):
            findings.append(finding("STRUCTURE_ERROR", "error", segment_id, f"{kind} row lacks string {text_key}", row=index))
            continue
        seen[segment_id] += 1
        rows.append(row)
        mapping.setdefault(segment_id, row)
        if kind == "source" and not row[text_key].strip():
            findings.append(finding("EMPTY_SOURCE", "error", segment_id, "Source text is empty"))
    for segment_id, count_seen in sorted(seen.items()):
        if count_seen > 1:
            code = "DUPLICATE_SOURCE_ID" if kind == "source" else "DUPLICATE_TRANSLATION_ID"
            findings.append(finding(code, "error", segment_id, f"{kind} id occurs {count_seen} times", occurrences=count_seen))
    return rows, mapping


def glossary_terms(data: Any, findings: list[dict[str, Any]]) -> tuple[str | None, list[dict[str, Any]]]:
    if data is None:
        return None, []
    if not isinstance(data, dict) or not isinstance(data.get("terms"), list):
        raise InputError("Glossary must be an object with a 'terms' array")
    language_pair = data.get("language_pair")
    if language_pair is not None and not isinstance(language_pair, str):
        raise InputError("glossary.language_pair must be a string when present")
    locked_targets: dict[str, str] = {}
    valid: list[dict[str, Any]] = []
    for index, term in enumerate(data["terms"]):
        if not isinstance(term, dict) or not isinstance(term.get("source"), str) or not isinstance(term.get("target"), str):
            findings.append(finding("GLOSSARY_STRUCTURE_ERROR", "error", None, f"Invalid glossary row {index}", row=index))
            continue
        if not term["source"].strip() or not term["target"].strip():
            findings.append(finding("GLOSSARY_STRUCTURE_ERROR", "error", None, f"Empty glossary source/target at row {index}", row=index))
            continue
        status = term.get("status", "locked")
        if status not in {"locked", "candidate", "rejected"}:
            findings.append(finding("GLOSSARY_STRUCTURE_ERROR", "error", None, f"Unknown glossary status at row {index}", status=status))
            continue
        term = dict(term)
        term["status"] = status
        valid.append(term)
        if status == "locked":
            key = term["source"].casefold()
            previous = locked_targets.get(key)
            if previous is not None and previous != term["target"]:
                findings.append(finding("GLOSSARY_CONFLICT", "error", None, "One source term has conflicting locked targets", source=term["source"], targets=sorted({previous, term["target"]})))
            locked_targets[key] = term["target"]
    return language_pair, valid


def compare_counter(code: str, label: str, segment_id: str, source: list[str], target: list[str], findings: list[dict[str, Any]]) -> None:
    left, right = collections.Counter(source), collections.Counter(target)
    if left == right:
        return
    missing = list((left - right).elements())
    extra = list((right - left).elements())
    findings.append(finding(code, "error", segment_id, f"{label} multiset differs", missing=sorted(missing), extra=sorted(extra), source_count=sum(left.values()), translation_count=sum(right.values())))


def semantic_checks(segment_id: str, source: str, target: str, rules: dict[str, Any], findings: list[dict[str, Any]]) -> None:
    groups = [("negation", "NEGATION_MISSING", "error")]
    groups.append(("negation_extra", "NEGATION_EXTRA", "warning"))
    negation = rules.get("negation", {})
    if any(occurs(source, marker) for marker in negation.get("source", [])):
        if not any(occurs(target, marker) for marker in negation.get("target", [])):
            found = [m for m in negation.get("source", []) if occurs(source, m)]
            findings.append(finding("NEGATION_MISSING", "error", segment_id, "Source negation has no configured target-side negation marker", source_markers=found))
    elif any(occurs(target, marker) for marker in negation.get("target", [])):
        found = [m for m in negation.get("target", []) if occurs(target, m)]
        findings.append(finding("NEGATION_EXTRA", "warning", segment_id, "Target-side negation has no configured source-side negation marker; verify polarity", target_markers=found))
    for rule in rules.get("relations", []):
        name = rule.get("name", "unnamed")
        kind = rule.get("kind", "qualifier")
        code = "RELATION_MISSING" if kind == "relation" else "QUALIFIER_MISSING"
        source_found = [m for m in rule.get("source", []) if occurs(source, m)]
        if source_found and not any(occurs(target, marker) for marker in rule.get("target", [])):
            findings.append(finding(code, "error", segment_id, f"Source {kind} {name!r} has no configured target-side marker", source_markers=source_found, accepted_target_markers=rule.get("target", [])))


def run_qa(source_data: Any, translation_data: Any, glossary_data: Any, rules: dict[str, Any] | None, rules_pair: str | None) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    source_rows, source_map = load_segments(source_data, "source", findings)
    translation_rows, translation_map = load_segments(translation_data, "translation", findings)
    glossary_pair, terms = glossary_terms(glossary_data, findings)

    for segment_id in sorted(source_map.keys() - translation_map.keys()):
        findings.append(finding("MISSING_SEGMENT", "error", segment_id, "Source segment has no translation row"))
    for segment_id in sorted(translation_map.keys() - source_map.keys()):
        findings.append(finding("EXTRA_SEGMENT", "error", segment_id, "Translation row has no source segment"))

    for segment_id, source_row in source_map.items():
        translation_row = translation_map.get(segment_id)
        if translation_row is None:
            continue
        source = source_row["source"]
        target = translation_row["translation"]
        if not target.strip():
            findings.append(finding("EMPTY_TRANSLATION", "error", segment_id, "Translation is empty"))
            continue
        if "source" in translation_row and translation_row["source"] != source:
            findings.append(finding("SOURCE_MISMATCH", "error", segment_id, "Optional copied source differs from source_map; segment may be misaligned"))
        compare_counter("PROTECTED_TOKEN_MISMATCH", "Protected token", segment_id, extract_pattern(source, [PROTECTED_RE]), extract_pattern(target, [PROTECTED_RE]), findings)
        compare_counter("FORMULA_MISMATCH", "Formula", segment_id, extract_pattern(source, FORMULA_PATTERNS, normalized_literal), extract_pattern(target, FORMULA_PATTERNS, normalized_literal), findings)
        compare_counter("CITATION_MISMATCH", "Citation/cross-reference", segment_id, extract_pattern(source, CITATION_PATTERNS, normalized_literal), extract_pattern(target, CITATION_PATTERNS, normalized_literal), findings)
        compare_counter("NUMBER_MISMATCH", "Number", segment_id, numbers(source), numbers(target), findings)
        compare_counter("UNIT_MISMATCH", "Numeric unit", segment_id, units(source), units(target), findings)

        page_start, page_end = source_row.get("page_start"), source_row.get("page_end")
        if isinstance(page_start, int) and isinstance(page_end, int) and page_end > page_start:
            blocks = source_row.get("source_block_ids")
            fragments = source_row.get("raw_fragments")
            if not isinstance(blocks, list) or len(blocks) < 2:
                findings.append(finding("CROSS_PAGE_PROVENANCE_MISSING", "warning", segment_id, "Cross-page segment needs at least two source_block_ids"))
            if not isinstance(fragments, list) or len(fragments) < 2:
                findings.append(finding("CROSS_PAGE_FRAGMENTS_MISSING", "warning", segment_id, "Cross-page segment needs raw_fragments for page-level verification"))
        continuation = source_row.get("continues_from")
        if continuation is not None and continuation not in source_map:
            findings.append(finding("CONTINUATION_TARGET_MISSING", "error", segment_id, "continues_from does not identify a source segment", continues_from=continuation))

        for term in terms:
            if term["status"] == "rejected":
                continue
            scope = term.get("segment_ids")
            if isinstance(scope, list) and segment_id not in scope:
                continue
            aliases = [term["source"]] + [x for x in term.get("aliases", []) if isinstance(x, str)]
            if not any(occurs(source, alias) for alias in aliases):
                continue
            if term["status"] == "candidate":
                findings.append(finding("UNLOCKED_TERM_PRESENT", "info", segment_id, "Candidate term is present but not locked", source=term["source"], candidate_target=term["target"]))
                continue
            if not occurs(target, term["target"]):
                findings.append(finding("TERMINOLOGY_MISSING", "error", segment_id, "Locked terminology is absent or drifted", source=term["source"], expected_target=term["target"]))
            for forbidden in term.get("forbidden", []):
                if isinstance(forbidden, str) and forbidden and occurs(target, forbidden):
                    findings.append(finding("TERMINOLOGY_FORBIDDEN", "error", segment_id, "Forbidden terminology variant occurs", source=term["source"], forbidden_target=forbidden, expected_target=term["target"]))
        if rules is not None:
            semantic_checks(segment_id, source, target, rules, findings)

    normalized_targets: dict[str, list[str]] = collections.defaultdict(list)
    for row in translation_rows:
        segment_id = row.get("id")
        target = row.get("translation", "")
        if not isinstance(segment_id, str) or not isinstance(target, str):
            continue
        normalized = normalize_space(unicodedata.normalize("NFKC", target)).casefold()
        if len(normalized) >= 40:
            normalized_targets[normalized].append(segment_id)
    for normalized, segment_ids in sorted(normalized_targets.items()):
        distinct_ids = sorted(set(segment_ids))
        if len(distinct_ids) < 2:
            continue
        distinct_sources = {normalize_space(source_map[x]["source"]) for x in distinct_ids if x in source_map}
        if len(distinct_sources) > 1:
            findings.append(finding("DUPLICATE_TRANSLATION", "error", ",".join(distinct_ids), "Same non-trivial translation is aligned to distinct source segments", segment_ids=distinct_ids))

    severity_order = {"error": 0, "warning": 1, "info": 2}
    findings.sort(key=lambda x: (severity_order.get(x["severity"], 9), x.get("segment_id") or "", x["code"], x["message"]))
    counts = collections.Counter(row["severity"] for row in findings)
    status = "fail" if counts["error"] else ("warning" if counts["warning"] else "pass")
    return {
        "qa_version": VERSION,
        "status": status,
        "ok": status != "fail",
        "language_pair": glossary_pair or rules_pair,
        "semantic_rules_applied": rules is not None,
        "metrics": {
            "source_segments": len(source_rows),
            "translation_segments": len(translation_rows),
            "aligned_unique_segments": len(source_map.keys() & translation_map.keys()),
            "locked_terms": sum(term["status"] == "locked" for term in terms),
            "candidate_terms": sum(term["status"] == "candidate" for term in terms),
        },
        "error_count": counts["error"],
        "warning_count": counts["warning"],
        "info_count": counts["info"],
        "findings": findings,
        "limitations": [
            "Literal and lexical checks do not prove translation adequacy, reference resolution, or OCR correctness.",
            "Numbers inside recognized formulas/citations are checked by their dedicated literal checks, not double-counted as prose numbers.",
            "Only configured terminology and language-pair markers are checked; candidates and unknown relations remain review items.",
        ],
    }


def markdown_report(qa: dict[str, Any]) -> str:
    lines = [
        "# Deterministic translation QA", "",
        f"- QA version: `{qa['qa_version']}`",
        f"- Status: **{qa['status']}**",
        f"- Errors: **{qa['error_count']}**; warnings: **{qa['warning_count']}**; info: **{qa['info_count']}**",
        f"- Semantic rules applied: **{str(qa['semantic_rules_applied']).lower()}**", "",
        "This report is a set of deterministic checks, not an official benchmark result or a proof of semantic correctness.", "",
        "## Findings", "",
    ]
    if not qa["findings"]:
        lines.append("No findings from the configured checks.")
    else:
        lines.extend(["| Severity | Code | Segment | Message | Details |", "|---|---|---|---|---|"])
        for item in qa["findings"]:
            details = json.dumps(item.get("details", {}), ensure_ascii=False, sort_keys=True).replace("|", "\\|")
            message = item["message"].replace("|", "\\|")
            lines.append(f"| {item['severity']} | `{item['code']}` | `{item.get('segment_id') or ''}` | {message} | `{details}` |")
    lines.extend(["", "## Scope and limitations", ""])
    lines.extend(f"- {item}" for item in qa["limitations"])
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="Source map JSON")
    parser.add_argument("--translation", required=True, help="Aligned translation JSON")
    parser.add_argument("--glossary", help="Glossary JSON")
    default_rules = Path(__file__).resolve().parent.parent / "references" / "en_zh_markers.json"
    parser.add_argument("--rules", default=str(default_rules), help="Language-pair marker rules JSON")
    parser.add_argument("--no-semantic-rules", action="store_true", help="Disable negation/qualifier/relation lexical checks")
    parser.add_argument("--output", required=True, help="Machine-readable QA JSON")
    parser.add_argument("--report", help="Optional Markdown QA report")
    parser.add_argument("--strict", action="store_true", help="Return 1 for warnings as well as errors")
    args = parser.parse_args(argv)
    try:
        source_data = read_json(args.source)
        translation_data = read_json(args.translation)
        glossary_data = read_json(args.glossary) if args.glossary else None
        pair = glossary_data.get("language_pair") if isinstance(glossary_data, dict) else None
        rules = None
        rules_pair = None
        if not args.no_semantic_rules:
            candidate_rules = read_json(args.rules)
            if not isinstance(candidate_rules, dict):
                raise InputError("Rules JSON must be an object")
            rules_pair = candidate_rules.get("language_pair")
            if pair and rules_pair and pair != rules_pair:
                pass  # Other language pairs require explicit compatible rules; do not pretend coverage.
            else:
                rules = candidate_rules
        qa = run_qa(source_data, translation_data, glossary_data, rules, rules_pair)
        if not args.no_semantic_rules and rules is None:
            qa["findings"].insert(0, finding("SEMANTIC_RULES_NOT_RUN", "info", None, "No compatible lexical rules; manual negation/qualifier/relation review is required", glossary_pair=pair, rules_pair=rules_pair))
            qa["info_count"] += 1
        write_text(args.output, json.dumps(qa, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
        if args.report:
            write_text(args.report, markdown_report(qa))
        print(f"QA {qa['status']}: {qa['error_count']} errors, {qa['warning_count']} warnings, {qa['info_count']} info")
        if qa["error_count"] or (args.strict and qa["warning_count"]):
            return 1
        return 0
    except InputError as exc:
        qa = {
            "qa_version": VERSION, "status": "input_error", "ok": False,
            "language_pair": None, "semantic_rules_applied": False,
            "metrics": {}, "error_count": 1, "warning_count": 0, "info_count": 0,
            "findings": [finding("INPUT_ERROR", "error", None, str(exc))],
            "limitations": ["QA did not run; repair the identified input rather than inferring missing content."],
        }
        try:
            write_text(args.output, json.dumps(qa, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
            if args.report:
                write_text(args.report, markdown_report(qa))
        except OSError as output_exc:
            print(f"QA input error: {exc}; additionally cannot write report: {output_exc}", file=sys.stderr)
            return 2
        print(f"QA input error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

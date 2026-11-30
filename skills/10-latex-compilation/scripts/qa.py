#!/usr/bin/env python3
"""Deterministic source, reference, bibliography, layout and contract QA."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import json
from pathlib import Path
import re
from typing import Any

from common import InputError, contained_path, read_source, write_json
from discover import strip_comments

INPUT_COMMAND = re.compile(r"\\(?:input|include|subfile)\s*\{([^}]+)\}")
REF_COMMAND = re.compile(r"\\(?:ref|eqref|pageref|autoref|cref|Cref)\s*\{([^}]+)\}")
LABEL_COMMAND = re.compile(r"\\label\s*\{([^}]+)\}")
CITE_COMMAND = re.compile(r"\\cite[a-zA-Z*]*\s*(?:\[[^]]*\]\s*){0,2}\{([^}]+)\}")
BIB_COMMAND = re.compile(r"\\(?:bibliography|addbibresource)\s*(?:\[[^]]*\])?\s*\{([^}]+)\}")
BIB_ENTRY = re.compile(r"@[A-Za-z]+\s*\{\s*([^,\s]+)\s*,")
NUMBER = re.compile(r"(?<![A-Za-z])[-+]?(?:\d+\.\d+|\d+)(?:[eE][-+]?\d+)?")
PLACEHOLDER = re.compile(r"\b(?:TODO|TBD|XXX|PLACEHOLDER)\b|待填写|待补充", re.IGNORECASE)


def _resolve_input(current: Path, source: Path, value: str) -> Path | None:
    raw = value.strip()
    candidates = [raw] if Path(raw).suffix else [raw + ".tex", raw]
    for candidate in candidates:
        for parent in (current.parent, source):
            try:
                path = contained_path(parent, candidate)
            except InputError:
                continue
            if path.is_file():
                return path
    return None


def reachable_sources(source: Path, root_relative: str) -> tuple[list[Path], list[dict[str, Any]]]:
    root = contained_path(source, root_relative)
    seen: set[Path] = set()
    missing: list[dict[str, Any]] = []
    stack = [root]
    while stack:
        path = stack.pop()
        path = path.resolve()
        if path in seen:
            continue
        seen.add(path)
        text = strip_comments(read_source(path))
        for match in INPUT_COMMAND.finditer(text):
            target = _resolve_input(path, source, match.group(1))
            if target is None:
                line = text[:match.start()].count("\n") + 1
                missing.append({"category": "missing_input", "severity": "error", "file": path.relative_to(source).as_posix(), "line": line, "message": f"Included source not found: {match.group(1)}"})
            else:
                stack.append(target)
    return sorted(seen), missing


def _bib_paths(source: Path, root: Path, text: str) -> tuple[list[Path], list[str]]:
    paths, missing = [], []
    for match in BIB_COMMAND.finditer(text):
        for item in match.group(1).split(","):
            value = item.strip()
            options = [value] if Path(value).suffix else [value + ".bib"]
            found = None
            for option in options:
                for parent in (root.parent, source):
                    candidate = parent / option
                    if candidate.is_file():
                        found = candidate.resolve()
                        break
                if found:
                    break
            if found:
                paths.append(found)
            else:
                missing.append(value)
    return paths, missing


def _required_fields(case: dict[str, Any]) -> list[str]:
    value = case.get("template_required_fields", case.get("required_template_fields", []))
    contract = case.get("output_contract", {})
    if not value and isinstance(contract, dict):
        value = contract.get("template_required_fields", contract.get("required_template_fields", []))
    if isinstance(value, str):
        return [value]
    return [str(x) for x in value] if isinstance(value, list) else []


def _numeric_changes(original: Path, source: Path) -> list[dict[str, Any]]:
    if not original.is_dir():
        return []
    changes = []
    for path in sorted(source.rglob("*.tex")):
        relative = path.relative_to(source)
        before_path = original / relative
        if not before_path.is_file():
            continue
        before = NUMBER.findall(strip_comments(read_source(before_path)))
        after = NUMBER.findall(strip_comments(read_source(path)))
        if before != after:
            changes.append({"path": relative.as_posix(), "before_tokens": before, "after_tokens": after, "requires_source_backed_change_note": True})
    return changes


def validate_sources(source: Path, root_relative: str, case: dict[str, Any], build: dict[str, Any], original: Path | None = None) -> dict[str, Any]:
    files, missing_inputs = reachable_sources(source, root_relative)
    root = contained_path(source, root_relative)
    combined = "\n".join(strip_comments(read_source(path)) for path in files)
    errors: list[dict[str, Any]] = list(missing_inputs)
    warnings: list[dict[str, Any]] = []

    labels: dict[str, list[str]] = {}
    for path in files:
        text = strip_comments(read_source(path))
        for match in LABEL_COMMAND.finditer(text):
            labels.setdefault(match.group(1), []).append(path.relative_to(source).as_posix())
    for label, locations in sorted(labels.items()):
        if len(locations) > 1:
            errors.append({"category": "duplicate_label", "label": label, "files": locations, "message": f"Label '{label}' is defined more than once"})
    references = {key.strip() for match in REF_COMMAND.finditer(combined) for key in match.group(1).split(",") if key.strip()}
    for key in sorted(references - set(labels)):
        errors.append({"category": "undefined_reference_static", "label": key, "message": f"No reachable \\label defines '{key}'"})

    citations = {key.strip() for match in CITE_COMMAND.finditer(combined) for key in match.group(1).split(",") if key.strip()}
    bib_paths, missing_bib_files = _bib_paths(source, root, combined)
    for name in missing_bib_files:
        errors.append({"category": "missing_bib_file", "message": f"Bibliography resource not found: {name}"})
    bib_keys = set(re.findall(r"\\bibitem\s*(?:\[[^]]*\])?\s*\{([^}]+)\}", combined))
    for path in sorted(set(bib_paths)):
        bib_keys.update(BIB_ENTRY.findall(read_source(path)))
    for key in sorted(citations - bib_keys):
        errors.append({"category": "undefined_citation_static", "citation": key, "message": f"No provided .bib entry defines '{key}'"})

    required_results = []
    for field in _required_fields(case):
        match = re.search(r"\\" + re.escape(field) + r"\s*\{([^}]*)\}", combined, re.DOTALL)
        empty = match is None or not match.group(1).strip() or bool(PLACEHOLDER.search(match.group(1)))
        required_results.append({"field": field, "present_and_nonempty": not empty})
        if empty:
            errors.append({"category": "template_required_field", "field": field, "message": f"Required template field \\{field}{{...}} is absent, empty or a placeholder"})

    for path in files:
        text = strip_comments(read_source(path))
        if re.search(r"\\(?:resizebox|scalebox)\s*(?:\[[^]]*\])?\s*\{[^}]*\}\s*\{\s*\\begin\{(?:tabular|longtable)", text, re.DOTALL):
            warnings.append({"category": "scaled_table", "file": path.relative_to(source).as_posix(), "message": "A table is globally scaled; inspect legibility and prefer content-aware column widths."})

    existing = {(d.get("category"), d.get("message"), d.get("file"), d.get("line")) for d in errors}
    for diagnostic in build.get("diagnostics", []):
        category = diagnostic.get("category")
        if category not in {"undefined_reference", "undefined_citation", "overfull_box", "missing_font", "missing_glyph"}:
            continue
        if category in {"undefined_reference", "undefined_citation"} and not diagnostic.get("message", "").startswith("Undefined "):
            continue
        item = {"category": "log_" + str(category), "message": diagnostic.get("message"), "file": diagnostic.get("file"), "line": diagnostic.get("line"), "evidence": diagnostic.get("evidence")}
        key = (diagnostic.get("category"), diagnostic.get("message"), diagnostic.get("file"), diagnostic.get("line"))
        if key not in existing:
            if category in {"missing_glyph"}:
                warnings.append(item)
            else:
                errors.append(item)
            existing.add(key)
    for diagnostic in build.get("diagnostics", []):
        if diagnostic.get("category") == "underfull_box":
            warnings.append({"category": "underfull_box", "message": diagnostic.get("message"), "file": diagnostic.get("file"), "line": diagnostic.get("line")})

    numeric_changes = _numeric_changes(original, source) if original else []
    if numeric_changes:
        warnings.append({"category": "numeric_tokens_changed", "changes": numeric_changes, "message": "Numeric tokens differ from the snapshot; every scientific value change requires a source-backed note."})
    equations = len(re.findall(r"\\begin\{(?:equation\*?|align\*?|gather\*?|multline\*?)\}", combined))
    tables = len(re.findall(r"\\begin\{(?:tabular|longtable|tabularx)\}", combined))
    checks = {
        "reachable_tex_files": [path.relative_to(source).as_posix() for path in files],
        "bibliography_files": [path.relative_to(source).as_posix() for path in sorted(set(bib_paths))],
        "labels": len(labels), "references": len(references), "citations": len(citations), "bib_entries": len(bib_keys),
        "equation_environments": equations, "table_environments": tables,
        "template_required_fields": required_results,
        "numeric_changes": numeric_changes,
        "semantic_limits": "Symbol meaning, equation numbering intent, numerical correctness and visual column quality require comparison with the supplied material; static checks cannot prove them.",
    }
    return {"errors": errors, "warnings": warnings, "checks": checks, "official_test": False, "error_count": len(errors), "warning_count": len(warnings)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--root", required=True)
    parser.add_argument("--input", type=Path, default=Path("/input"))
    parser.add_argument("--build-report", type=Path, required=True)
    parser.add_argument("--original", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    from common import load_case
    try:
        case, _ = load_case(args.input)
        build = json.loads(args.build_report.read_text(encoding="utf-8"))
        report = validate_sources(args.source.resolve(), args.root, case, build, args.original)
    except (InputError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 2
    write_json(args.output, report)
    print(json.dumps({"errors": report["error_count"], "warnings": report["warning_count"]}, ensure_ascii=False))
    return 0 if not report["errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

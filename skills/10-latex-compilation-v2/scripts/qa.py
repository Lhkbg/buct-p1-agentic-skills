#!/usr/bin/env python3
"""Deterministic source, reference, bibliography, graphics and contract QA."""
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
CITE_COMMAND = re.compile(r"\\(?:cite[a-zA-Z*]*|autocite\*?|parencite\*?|textcite\*?|nocite\*?)\s*(?:\[[^]]*\]\s*){0,2}\{([^}]+)\}")
BIB_COMMAND = re.compile(r"\\(?:bibliography|addbibresource)\s*(?:\[[^]]*\])?\s*\{([^}]+)\}")
BIB_ENTRY = re.compile(r"@[A-Za-z]+\s*[\{\(]\s*([^,\s]+)\s*,")
NUMBER = re.compile(r"(?<![A-Za-z])[-+]?(?:\d+\.\d+|\d+)(?:[eE][-+]?\d+)?")
PLACEHOLDER = re.compile(r"\b(?:TODO|TBD|XXX|PLACEHOLDER)\b|待填写|待补充", re.IGNORECASE)
GRAPHICS_COMMAND = re.compile(r"\\includegraphics\s*(\[[^]]*\])?\s*\{([^}]*)\}")
GRAPHICSPATH = re.compile(r"\\graphicspath\s*\{((?:[^{}]*\{[^{}]*\})+[^{}]*)\}", re.DOTALL)
GRAPHICS_EXTENSIONS = (".pdf", ".png", ".jpg", ".jpeg", ".eps", ".mps")


def _resolve_input(current: Path, source: Path, value: str, engine_cwd: Path | None = None) -> Path | None:
    """Resolve exactly from the engine cwd, not from an unrelated source root."""
    del current  # TeX \input paths are cwd-relative; current is retained for API clarity.
    raw = value.strip()
    candidates = [raw] if Path(raw).suffix else [raw + ".tex", raw]
    cwd = engine_cwd if engine_cwd is not None else source
    for candidate in candidates:
        try:
            path = contained_path(cwd, candidate)
            path.relative_to(source.resolve())
        except (InputError, ValueError, OSError):
            continue
        if path.is_file():
            return path
    return None


def reachable_sources(source: Path, root_relative: str) -> tuple[list[Path], list[dict[str, Any]]]:
    root = contained_path(source, root_relative)
    engine_cwd = root.parent
    seen: set[Path] = set()
    missing: list[dict[str, Any]] = []
    stack = [root]
    while stack:
        path = stack.pop().resolve()
        if path in seen:
            continue
        seen.add(path)
        text = strip_comments(read_source(path))
        for match in INPUT_COMMAND.finditer(text):
            target = _resolve_input(path, source, match.group(1), engine_cwd)
            if target is None:
                line = text[:match.start()].count("\n") + 1
                missing.append({"category": "missing_input", "severity": "error", "file": path.relative_to(source).as_posix(), "line": line, "message": f"Included source not found from engine cwd {engine_cwd.relative_to(source).as_posix() if engine_cwd != source else '.'}: {match.group(1)}"})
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
                # build.py supplies these same roots through BIBINPUTS.
                for parent in (root.parent, source):
                    try:
                        candidate = contained_path(parent, option)
                        candidate.relative_to(source.resolve())
                    except (InputError, ValueError, OSError):
                        continue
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
    for path in sorted(p for p in source.rglob("*") if p.is_file() and p.suffix.lower() == ".tex"):
        relative = path.relative_to(source)
        before_path = original / relative
        if not before_path.is_file():
            continue
        before = NUMBER.findall(strip_comments(read_source(before_path)))
        after = NUMBER.findall(strip_comments(read_source(path)))
        if before != after:
            changes.append({"path": relative.as_posix(), "before_tokens": before, "after_tokens": after, "requires_source_backed_change_note": True})
    return changes


def _graphics_qa(files: list[Path], source: Path, root: Path, combined: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    records: list[dict[str, Any]] = []
    search_directories = [""]
    for match in GRAPHICSPATH.finditer(combined):
        search_directories.extend(item.strip() for item in re.findall(r"\{([^{}]*)\}", match.group(1)))
    search_directories = list(dict.fromkeys(search_directories))
    placeholder_mode = bool(re.search(r"\\documentclass\s*\[[^]]*\b(?:draft|demo)\b[^]]*\]", combined) or re.search(r"\\usepackage\s*\[[^]]*\b(?:draft|demo)\b[^]]*\]\s*\{graphicx\}", combined))
    for path in files:
        text = strip_comments(read_source(path))
        for match in GRAPHICS_COMMAND.finditer(text):
            resource = match.group(2).strip()
            line = text[:match.start()].count("\n") + 1
            relative_file = path.relative_to(source).as_posix()
            local_placeholder = placeholder_mode or bool(match.group(1) and re.search(r"\b(?:draft|demo)\b", match.group(1)))
            record: dict[str, Any] = {"file": relative_file, "line": line, "resource": resource, "resolved": None, "placeholder_mode": local_placeholder}
            if local_placeholder:
                warnings.append({"category": "graphics_placeholder_mode", "file": relative_file, "line": line, "resource": resource, "message": "graphicx draft/demo mode may print a placeholder; this is not evidence that the graphics asset exists or was rendered."})
            if not resource or "\\" in resource:
                warnings.append({"category": "graphics_dynamic_unverified", "file": relative_file, "line": line, "resource": resource, "message": "Non-literal graphics path cannot be resolved by static QA; inspect the built asset manually."})
                records.append(record)
                continue
            names = [resource] if Path(resource).suffix else [resource + extension for extension in GRAPHICS_EXTENSIONS]
            searched: list[str] = []
            found = None
            for directory in search_directories:
                for name in names:
                    candidate = (Path(directory) / name).as_posix()
                    searched.append(candidate)
                    try:
                        resolved = contained_path(root.parent, candidate)
                        resolved.relative_to(source.resolve())
                    except (InputError, ValueError, OSError):
                        continue
                    if resolved.is_file():
                        found = resolved
                        break
                if found:
                    break
            record["searched"] = searched
            if found:
                record["resolved"] = found.relative_to(source.resolve()).as_posix()
            else:
                errors.append({"category": "missing_graphics", "severity": "error", "file": relative_file, "line": line, "resource": resource, "searched": searched, "message": f"Literal graphics resource not found: {resource}. Draft/demo placeholders do not satisfy asset QA."})
            records.append(record)
    return errors, warnings, records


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

    citations = {key.strip() for match in CITE_COMMAND.finditer(combined) for key in match.group(1).split(",") if key.strip() and key.strip() != "*"}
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
        matches = list(re.finditer(r"\\" + re.escape(field) + r"\s*\{([^}]*)\}", combined, re.DOTALL))
        values = [match.group(1) for match in matches]
        effective = values[-1] if values else None
        empty = effective is None or not effective.strip() or bool(PLACEHOLDER.search(effective))
        meaningful = [value.strip() for value in values if value.strip() and not PLACEHOLDER.search(value)]
        conflict = len(set(meaningful)) > 1
        required_results.append({"field": field, "present_and_nonempty": not empty, "effective_definition": len(values) if values else None, "definitions": values, "conflict": conflict})
        if empty:
            errors.append({"category": "template_required_field", "field": field, "message": f"Effective (last) required template field \\{field}{{...}} is absent, empty or a placeholder"})
        if conflict:
            errors.append({"category": "template_field_conflict", "field": field, "values": meaningful, "message": f"Required template field \\{field} has conflicting non-placeholder definitions; the last is effective and human confirmation is required."})
        elif len(set(values)) > 1 and effective is not None:
            warnings.append({"category": "template_field_overridden", "field": field, "message": f"Earlier \\{field} definitions differ; QA used the effective last definition."})

    graphics_errors, graphics_warnings, graphics_records = _graphics_qa(files, source, root, combined)
    errors.extend(graphics_errors)
    warnings.extend(graphics_warnings)

    for path in files:
        text = strip_comments(read_source(path))
        if re.search(r"\\(?:resizebox|scalebox)\s*(?:\[[^]]*\])?\s*\{[^}]*\}\s*\{\s*\\begin\{(?:tabular|longtable)", text, re.DOTALL):
            warnings.append({"category": "scaled_table", "file": path.relative_to(source).as_posix(), "message": "A table is globally scaled; inspect legibility and prefer content-aware column widths."})

    existing = {(d.get("category"), d.get("message"), d.get("file"), d.get("line")) for d in errors}
    for diagnostic in build.get("diagnostics", []):
        category = diagnostic.get("category")
        if category not in {"undefined_reference", "undefined_citation", "duplicate_label", "overfull_box", "missing_font", "missing_glyph"}:
            continue
        if category in {"undefined_reference", "undefined_citation"} and not diagnostic.get("message", "").startswith("Undefined "):
            continue
        item = {"category": "log_" + str(category), "message": diagnostic.get("message"), "file": diagnostic.get("file"), "line": diagnostic.get("line"), "evidence": diagnostic.get("evidence")}
        key = (diagnostic.get("category"), diagnostic.get("message"), diagnostic.get("file"), diagnostic.get("line"))
        if key not in existing:
            if category == "missing_glyph":
                warnings.append(item)
            else:
                errors.append(item)
            existing.add(key)
    for diagnostic in build.get("diagnostics", []):
        if diagnostic.get("category") == "underfull_box":
            warnings.append({"category": "underfull_box", "message": diagnostic.get("message"), "file": diagnostic.get("file"), "line": diagnostic.get("line")})
    for diagnostic in build.get("bibliography_diagnostics", []):
        item = {"category": str(diagnostic.get("category", "bibliography_warning")), "message": diagnostic.get("message"), "tool": diagnostic.get("tool"), "evidence": diagnostic.get("evidence")}
        if diagnostic.get("severity") == "error":
            errors.append(item)
        else:
            warnings.append(item)

    numeric_changes = _numeric_changes(original, source) if original else []
    if numeric_changes:
        warnings.append({"category": "numeric_tokens_changed", "changes": numeric_changes, "message": "Numeric tokens differ from the snapshot; every scientific value change requires a source-backed note."})
    equations = len(re.findall(r"\\begin\{(?:equation\*?|align\*?|gather\*?|multline\*?)\}", combined))
    tables = len(re.findall(r"\\begin\{(?:tabular|longtable|tabularx)\}", combined))
    checks = {
        "reachable_tex_files": [path.relative_to(source).as_posix() for path in files],
        "engine_cwd": root.parent.relative_to(source).as_posix() if root.parent != source else ".",
        "bibliography_files": [path.relative_to(source).as_posix() for path in sorted(set(bib_paths))],
        "labels": len(labels), "references": len(references), "citations": len(citations), "bib_entries": len(bib_keys),
        "equation_environments": equations, "table_environments": tables,
        "template_required_fields": required_results,
        "graphics_resources": graphics_records,
        "numeric_changes": numeric_changes,
        "semantic_limits": "Symbol meaning, equation numbering intent, numerical correctness and visual column quality require comparison with the supplied material; static checks cannot prove them. Dynamic graphics and placeholders require visual inspection.",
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

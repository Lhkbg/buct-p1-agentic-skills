#!/usr/bin/env python3
"""Parse TeX logs into localized diagnostics and mark likely cascades."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import json
from pathlib import Path
import re
from typing import Any

from common import read_source, write_json

FILE_LINE = re.compile(r"^(?P<file>(?:\.{0,2}/)?[^:\n]+?\.(?:tex|ltx|sty|cls|dtx|ins|bib)):(?P<line>\d+):\s*(?P<message>.*)$", re.IGNORECASE)
ERROR = re.compile(r"^!\s*(.*)$")
ERROR_LINE = re.compile(r"^l\.(\d+)(?:\s|$)(.*)$")
INPUT_LINE = re.compile(r"on(?: input)? line (\d+)")
UNDEFINED = re.compile(r"LaTeX Warning: (Reference|Citation) [`‘'\"]([^`’'\"]+)[`’'\"].*?undefined on input line (\d+)", re.IGNORECASE)
OVERFULL = re.compile(r"^(Overfull|Underfull) \\([hv])box \(([^)]*)\).*?(?:lines? (\d+)(?:--(\d+))?|while \\output is active)")
FILE_TOKEN = re.compile(r"^[./\w +:=@-]+\.(?:tex|ltx|sty|cls|clo|dtx|ins|bib|bst|bbx|cbx|def|cfg)(?=[)\s]|$)", re.IGNORECASE)
PACKAGE_FILE = re.compile(r"File [`']([^'']+\.(?:sty|cls|clo|def|cfg))[''] not found", re.IGNORECASE)
ANY_MISSING_FILE = re.compile(r"File [`']([^'']+)[''] not found", re.IGNORECASE)


def _category(message: str) -> tuple[str, str]:
    lower = message.lower()
    if PACKAGE_FILE.search(message):
        suffix = PACKAGE_FILE.search(message).group(1).rsplit(".", 1)[-1].lower()
        return ("missing_class" if suffix in {"cls", "clo"} else "missing_package",
                "Install the template-required class/package or restore the supplied file; do not remove used commands.")
    if ANY_MISSING_FILE.search(message) or "i can't find file" in lower or "cannot open" in lower:
        return "missing_file", "Restore the exact referenced path or correct only the path after inspecting the project graph."
    if "undefined control sequence" in lower:
        return "undefined_control_sequence", "Inspect the first shown command; check its defining package and spelling, not downstream errors."
    if "citation" in lower and ("undefined" in lower or "didn't find" in lower):
        return "undefined_citation", "Check the .bib key and BibTeX/Biber pass; never invent a bibliographic entry."
    if "reference" in lower and "undefined" in lower:
        return "undefined_reference", "Check the referenced label and rerun only after its definition is present."
    if "multiply defined" in lower or "multiply-defined" in lower:
        return "duplicate_label", "Rename only the colliding label and its references while preserving meaning."
    if any(x in lower for x in ("missing $", "missing }", "missing {", "extra }", "runaway argument", "file ended while scanning", "paragraph ended", "unbalanced", "missing \\begin")):
        return "syntax_error", "Inspect delimiters and environments at the earliest location; avoid editing later cascade sites."
    if "font" in lower and ("not found" in lower or "cannot" in lower or "missing" in lower):
        return "missing_font", "Install/identify the required font or use the template-approved fallback; record font changes."
    if "missing character" in lower:
        return "missing_glyph", "Check the active font and engine encoding before changing the character."
    if "overfull" in lower:
        return "overfull_box", "Inspect the table/equation/paragraph at the reported lines; change content-aware widths, not global scaling."
    if "underfull" in lower:
        return "underfull_box", "Review spacing only if visible output is affected."
    if "rerun" in lower or "rerunfilecheck" in lower:
        return "rerun_required", "Run another engine/BibTeX/Biber pass and compare auxiliary state."
    if "no pages of output" in lower or "fatal error" in lower or "emergency stop" in lower:
        return "fatal_error", "Treat as fatal and inspect the earliest preceding error."
    return "latex_error", "Inspect the earliest primary error and its source excerpt before editing."


def _direct_error(message: str) -> bool:
    lower = message.lower()
    return (
        "error" in lower or message.startswith("!") or
        _category(message)[0] in {"undefined_control_sequence", "missing_package", "missing_class", "missing_file", "syntax_error", "fatal_error"}
    )


def _relative_file(value: str | None, root: Path, source: Path) -> str | None:
    if not value:
        return root.as_posix()
    value = value.strip().strip('"')
    candidate = Path(value)
    # TeX runs with the root directory as cwd.  Only existing, contained files
    # are resolved; a suffix is not evidence that a candidate exists.
    choices = [source / root.parent / candidate, source / candidate]
    for choice in choices:
        try:
            resolved = choice.resolve()
            resolved.relative_to(source.resolve())
        except (ValueError, OSError):
            continue
        if resolved.is_file():
            return resolved.relative_to(source.resolve()).as_posix()
    return value


def _advance_stack(line: str, stack: list[str]) -> None:
    """Conservative file-stack tracking; explicit file:line always takes priority."""
    index = 0
    while index < len(line):
        char = line[index]
        if char == "(":
            match = FILE_TOKEN.match(line[index + 1:])
            if match:
                name = match.group(0)
                if len(stack) < 128:
                    stack.append(name)
                index += len(name) + 1
                continue
        elif char == ")" and len(stack) > 1:
            stack.pop()
        index += 1


def _refine_locations(diagnostics: list[dict[str, Any]], source: Path) -> None:
    """Use unique source references when TeX reports the next token or no line.

    These locations are explicitly marked as inference and retain engine_line.
    """
    for diagnostic in diagnostics:
        relative = diagnostic.get("file")
        if not relative:
            continue
        path = source / relative
        if not path.is_file() or path.suffix.lower() != ".tex":
            continue
        text = read_source(path)
        matches: list[re.Match[str]] = []
        if diagnostic["category"] in {"missing_package", "missing_class", "missing_file"}:
            found = PACKAGE_FILE.search(diagnostic["message"]) or ANY_MISSING_FILE.search(diagnostic["message"])
            if found:
                missing_name = found.group(1)
                name = re.escape(Path(missing_name).stem)
                if Path(missing_name).suffix.lower() in {".tex", ".ltx"}:
                    pattern = re.compile(r"\\(?:input|include|subfile)\s*\{[^{}]*\b" + name + r"(?:\.tex)?\s*\}")
                else:
                    pattern = re.compile(r"\\(?:usepackage|RequirePackage|documentclass)\s*(?:\[[^]]*\])?\s*\{[^{}]*\b" + name + r"\b")
                matches = list(pattern.finditer(text))
        elif diagnostic["category"] == "syntax_error":
            found = re.search(r"scanning use of\s*(\\[A-Za-z]+)", diagnostic["message"])
            if found:
                matches = list(re.finditer(re.escape(found.group(1)) + r"(?![A-Za-z])", text))
        if len(matches) == 1:
            diagnostic["engine_line"] = diagnostic.get("line")
            diagnostic["line"] = text[:matches[0].start()].count("\n") + 1
            diagnostic["line_confidence"] = "unique_source_reference_inferred"


def parse_log(log_path: Path, root: Path, source: Path) -> dict[str, Any]:
    text = read_source(log_path)
    lines = text.splitlines()
    stack = [root.as_posix()]
    diagnostics: list[dict[str, Any]] = []

    def add(category: str, severity: str, message: str, file: str | None, line: int | None, evidence: str) -> None:
        fix = _category(message)[1]
        diagnostics.append({
            "category": category, "severity": severity, "message": message.strip(),
            "file": _relative_file(file, root, source), "line": line,
            "evidence": evidence.strip()[:1200], "root_cause": False,
            "line_confidence": "engine_reported" if line is not None else "unavailable",
            "cascade_candidate": False, "do_not_auto_fix": severity == "error", "fix_hint": fix,
        })

    for index, raw in enumerate(lines):
        line = raw.rstrip("\r")
        current = stack[-1] if stack else root.as_posix()
        direct = FILE_LINE.match(line)
        error = ERROR.match(line)
        if direct and _direct_error(direct.group("message")):
            message = direct.group("message")
            add(_category(message)[0], "error", message, direct.group("file"), int(direct.group("line")), line)
        elif error:
            context = "\n".join(lines[index:index + 8])
            message = error.group(1)
            if not message and index + 1 < len(lines):
                message = lines[index + 1].strip()
            category = _category(context)[0]
            found_line = None
            for following in lines[index + 1:index + 10]:
                match = ERROR_LINE.match(following)
                if match:
                    found_line = int(match.group(1))
                    context += "\n" + following
                    break
            add(category, "error", message, current, found_line, context)
        else:
            match = UNDEFINED.search(line)
            if match:
                kind = "undefined_reference" if match.group(1).lower() == "reference" else "undefined_citation"
                add(kind, "error", f"Undefined {match.group(1).lower()} '{match.group(2)}'", current, int(match.group(3)), line)
            else:
                box = OVERFULL.search(line)
                if box:
                    category = "overfull_box" if box.group(1) == "Overfull" else "underfull_box"
                    line_number = int(box.group(4)) if box.group(4) else None
                    severity = "error" if category == "overfull_box" else "warning"
                    add(category, severity, box.group(0), current, line_number, line)
                elif "Warning:" in line:
                    if "There were undefined references" in line:
                        _advance_stack(line, stack)
                        continue
                    category = _category(line)[0]
                    if category == "latex_error":
                        category = "latex_warning"
                    input_line = INPUT_LINE.search(line)
                    add(category, "warning", line.strip(), current, int(input_line.group(1)) if input_line else None, line)
                elif "Missing character:" in line:
                    add("missing_glyph", "warning", line.strip(), current, None, line)
                elif "Rerun to get" in line or "Rerun LaTeX" in line:
                    add("rerun_required", "info", line.strip(), current, None, line)
        _advance_stack(line, stack)

    _refine_locations(diagnostics, source)
    primary = [d for d in diagnostics if d["severity"] == "error" and d["category"] not in {"undefined_reference", "undefined_citation", "overfull_box"}]
    if primary:
        primary[0]["root_cause"] = True
        for later in primary[1:]:
            later["cascade_candidate"] = True
    counts: dict[str, int] = {}
    for diagnostic in diagnostics:
        counts[diagnostic["category"]] = counts.get(diagnostic["category"], 0) + 1
    return {
        "log": log_path.name, "diagnostics": diagnostics, "counts": counts,
        "root_causes": [d for d in diagnostics if d["root_cause"]],
        "unresolved_references": [d for d in diagnostics if d["category"] == "undefined_reference"],
        "unresolved_citations": [d for d in diagnostics if d["category"] == "undefined_citation"],
        "overfull_boxes": [d for d in diagnostics if d["category"] == "overfull_box"],
        "parser_limits": "TeX file stacks and line continuations are heuristic; direct file:line records have highest confidence. Only the first fatal is marked primary.",
    }


def parse_bibliography_log(text: str, tool: str) -> list[dict[str, Any]]:
    """Surface BibTeX/Biber warnings and errors instead of hiding them in .blg."""
    diagnostics: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        is_warning = line.startswith("Warning--") or re.search(r"\bWARN\b", line) is not None
        is_error = line.startswith("ERROR") or line.startswith("I couldn't") or line.startswith("I found no")
        if not is_warning and not is_error:
            continue
        lower = line.lower()
        if "citation" in lower and any(word in lower for word in ("undefined", "not found", "didn't find")):
            category, severity = "undefined_citation", "error"
        elif is_error:
            category, severity = "bibliography_error", "error"
        else:
            category, severity = "bibliography_warning", "warning"
        key = (category, line)
        if key in seen:
            continue
        seen.add(key)
        diagnostics.append({
            "category": category, "severity": severity, "message": line,
            "file": None, "line": None, "evidence": line[:1200], "tool": tool,
            "root_cause": False, "cascade_candidate": False,
        })
    return diagnostics


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True, help="Project-relative root .tex path")
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = parse_log(args.log, args.root, args.source)
    write_json(args.output, report)
    print(json.dumps({"counts": report["counts"], "root_causes": report["root_causes"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Discover a TeX root, template and engine without guessing past ambiguity."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import json
from pathlib import Path
import re
from typing import Any

from common import InputError, contained_path, nested_value, read_source, write_json

ROOT_KEYS = ("main_tex", "root_tex", "tex_root", "entrypoint", "main")
ENGINE_KEYS = ("engine", "tex_engine", "program")
MAGIC_ROOT = re.compile(r"^\s*%\s*!\s*T[Ee]X\s+root\s*=\s*(.+?)\s*$", re.MULTILINE)
MAGIC_PROGRAM = re.compile(r"^\s*%\s*!\s*T[Ee]X\s+(?:program|TS-program)\s*=\s*(\w+)", re.MULTILINE | re.IGNORECASE)
DOCUMENTCLASS = re.compile(r"\\documentclass\s*(?:\[[^]]*\])?\s*\{([^}]+)\}")
TASK_TEX = re.compile(r"(?<![\w./-])([\w./-]+\.tex)(?![\w.-])", re.IGNORECASE)
SUPPORTED_ENGINES = {"pdflatex", "xelatex", "lualatex"}


def _tex_files(source: Path) -> list[Path]:
    return sorted(p for p in source.rglob("*") if p.is_file() and not p.is_symlink() and p.suffix.lower() == ".tex")


def strip_comments(text: str) -> str:
    lines = []
    for line in text.splitlines():
        match = re.search(r"(?<!\\)%", line)
        lines.append(line[:match.start()] if match else line)
    return "\n".join(lines)


def _existing_relative(base: Path, value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    path = contained_path(base, value.strip())
    if not path.is_file():
        raise InputError(f"Specified TeX root does not exist: {value}")
    if path.suffix.lower() != ".tex":
        raise InputError(f"Specified root is not a .tex file: {value}")
    return path.relative_to(base.resolve()).as_posix()


def discover_root(source: Path, case: dict[str, Any], task: str, override: str | None = None) -> tuple[str, dict[str, Any]]:
    explicit = override if override is not None else nested_value(case, ROOT_KEYS)
    if explicit is not None:
        root = _existing_relative(source, explicit)
        assert root is not None
        return root, {"method": "explicit_case_or_cli", "root": root, "ambiguous": False}

    tex_files = _tex_files(source)
    if not tex_files:
        raise InputError("No .tex files found in the provided materials")

    magic: list[str] = []
    for path in tex_files:
        match = MAGIC_ROOT.search(read_source(path))
        if match:
            target = (path.parent / match.group(1).strip()).resolve()
            try:
                relative = target.relative_to(source.resolve()).as_posix()
            except ValueError as exc:
                raise InputError(f"Magic root escapes project in {path}") from exc
            if target.is_file():
                magic.append(relative)
    magic = sorted(set(magic))
    if len(magic) == 1:
        return magic[0], {"method": "magic_comment", "root": magic[0], "ambiguous": False}
    if len(magic) > 1:
        raise InputError(f"Conflicting magic TeX roots: {magic}")

    task_mentions = set(TASK_TEX.findall(task))
    scored = []
    for path in tex_files:
        relative = path.relative_to(source).as_posix()
        text = strip_comments(read_source(path))
        score = 0
        reasons = []
        if DOCUMENTCLASS.search(text):
            score += 20
            reasons.append("documentclass")
        if "\\begin{document}" in text:
            score += 10
            reasons.append("document_environment")
        if relative in task_mentions:
            score += 50
            reasons.append("task_mentions_existing_path")
        if path.name.lower() in {"main.tex", "paper.tex", "thesis.tex", "manuscript.tex"}:
            score += 2
            reasons.append("conventional_filename")
        if score >= 30:
            scored.append((score, relative, reasons))
    if not scored:
        raise InputError("No standalone TeX root found; specify main_tex in case.json or use --root")
    scored.sort(key=lambda item: (-item[0], item[1]))
    if len(scored) > 1 and scored[0][0] == scored[1][0]:
        raise InputError("Ambiguous TeX roots; specify one explicitly: " + ", ".join(x[1] for x in scored))
    selected = scored[0]
    return selected[1], {
        "method": "scored_structure", "root": selected[1], "score": selected[0],
        "reasons": selected[2], "candidates": [{"root": x[1], "score": x[0]} for x in scored],
        "ambiguous": False,
    }


def discover_engine(source: Path, root: str, case: dict[str, Any], override: str | None = None) -> tuple[str, str]:
    configured = override if override is not None else nested_value(case, ENGINE_KEYS)
    if configured:
        engine = str(configured).lower().strip()
        if engine == "latexmk":
            raise InputError("Specify the underlying engine (pdflatex, xelatex or lualatex), not latexmk")
        if engine not in SUPPORTED_ENGINES:
            raise InputError(f"Unsupported engine: {configured}")
        return engine, "explicit_case_or_cli"
    text = read_source(source / root)
    magic = MAGIC_PROGRAM.search(text)
    if magic:
        engine = magic.group(1).lower()
        if engine in SUPPORTED_ENGINES:
            return engine, "magic_comment"
    if re.search(r"\\usepackage\s*(?:\[[^]]*\])?\s*\{(?:ctex|xeCJK|fontspec)\}|\\documentclass[^\n]*\{ctex", text):
        return "xelatex", "cjk_or_fontspec_heuristic"
    return "pdflatex", "safe_default"


def discover(source: Path, case: dict[str, Any], task: str, root_override: str | None = None, engine_override: str | None = None) -> dict[str, Any]:
    root, root_info = discover_root(source, case, task, root_override)
    engine, engine_reason = discover_engine(source, root, case, engine_override)
    templates = sorted(p.relative_to(source).as_posix() for p in source.rglob("*") if p.is_file() and p.suffix in {".cls", ".sty", ".bst", ".bbx", ".cbx"})
    configured_template = nested_value(case, ("template_file", "template_name", "template"))
    if isinstance(configured_template, dict):
        configured_template = configured_template.get("file", configured_template.get("name"))
    return {
        "root": root, "root_detection": root_info, "engine": engine, "engine_reason": engine_reason,
        "template_declared": configured_template, "template_files": templates,
        "tex_files": sorted(p.relative_to(source).as_posix() for p in _tex_files(source)),
        "build_files": sorted(p.relative_to(source).as_posix() for p in source.rglob("*") if p.is_file() and p.name in {"Tectonic.toml", ".latexmkrc", "latexmkrc", "Makefile"}),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--input", type=Path, default=Path("/input"))
    parser.add_argument("--root")
    parser.add_argument("--engine")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    from common import load_case
    try:
        case, task = load_case(args.input)
        report = discover(args.source.resolve(), case, task, args.root, args.engine)
    except (InputError, OSError) as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 2
    if args.output:
        write_json(args.output, report)
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

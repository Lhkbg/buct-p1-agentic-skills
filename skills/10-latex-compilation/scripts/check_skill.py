#!/usr/bin/env python3
"""Validate Skill frontmatter, contracts, UTF-8 resources and bundle limits."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import ast
import json
from pathlib import Path
import re

MAX_FILES, MAX_FILE_BYTES, MAX_TOTAL_BYTES = 50, 500 * 1024, 2 * 1024 * 1024
REQUIRED = [
    "SKILL.md", "USAGE.md", "NOTICE.md", "GITHUB_URL.txt",
    "rules/checklist.md", "rules/error-taxonomy.md", "rules/runtime-contract.md",
    "scripts/common.py", "scripts/discover.py", "scripts/parse_log.py", "scripts/build.py",
    "scripts/qa.py", "scripts/render.py", "scripts/run_case.py", "scripts/test_synthetic.py", "scripts/check_skill.py",
    "examples/synthetic/input/case.json", "examples/synthetic/input/task.md",
    "examples/synthetic/input/project/main.tex", "examples/synthetic/input/project/sections/results.tex",
    "examples/synthetic/input/project/refs.bib", "examples/synthetic/input/broken/missing-package/main.tex",
    "examples/synthetic/input/broken/undefined-reference/main.tex", "examples/synthetic/input/broken/undefined-reference/refs.bib",
    "examples/synthetic/input/broken/syntax-error/main.tex", "examples/synthetic/output/result.json",
]
CACHE_NAMES = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".git"}
SECRET_NAMES = {".env", "id_rsa", "id_ed25519", "credentials", "credentials.json"}
SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx"}


def frontmatter_errors(text: str) -> list[str]:
    lines = text.splitlines()
    if not lines or lines[0] != "---":
        return ["SKILL.md must start with YAML frontmatter"]
    try:
        end = lines[1:].index("---") + 1
    except ValueError:
        return ["SKILL.md frontmatter has no closing delimiter"]
    values: dict[str, str] = {}
    errors = []
    for number, line in enumerate(lines[1:end], 2):
        match = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_-]*):\s*(.*)", line)
        if not match:
            errors.append(f"Invalid frontmatter line {number}")
            continue
        key, value = match.groups()
        if key in values:
            errors.append(f"Duplicate frontmatter key: {key}")
        values[key] = value.strip().strip("\"'")
    if set(values) != {"name", "description"}:
        errors.append("Frontmatter must contain exactly name and description")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", values.get("name", "")) or len(values.get("name", "")) > 64:
        errors.append("Invalid skill name")
    description = values.get("description", "")
    if len(description) < 40 or "适用于" not in description or "不适用于" not in description:
        errors.append("Description must contain triggers and adjacent non-triggers")
    return errors


def validate(root: Path) -> tuple[list[str], dict[str, int]]:
    errors = []
    if not root.is_dir():
        return [f"Not a directory: {root}"], {"files": 0, "bytes": 0}
    files = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if path.is_symlink():
            errors.append(f"Symlink forbidden: {relative}")
            continue
        if any(part in CACHE_NAMES for part in relative.parts):
            errors.append(f"Cache/VCS artifact forbidden: {relative}")
            continue
        if path.is_dir():
            continue
        if not path.is_file():
            errors.append(f"Non-regular file forbidden: {relative}")
            continue
        files.append(path)
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            errors.append(f"File over 500KB: {relative} ({size})")
        if path.name in SECRET_NAMES or path.suffix.lower() in SECRET_SUFFIXES:
            errors.append(f"Potential secret file: {relative}")
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            errors.append(f"Not readable UTF-8: {relative}: {exc}")
            continue
        if "\x00" in text:
            errors.append(f"NUL/binary content forbidden: {relative}")
        personal_prefixes = ("/" + "Users" + "/", "/" + "home" + "/", "/" + "bohr" + "-workspace" + "/", "/" + "run" + "/csi" + "/")
        if any(prefix in text for prefix in personal_prefixes):
            errors.append(f"Personal/workspace absolute path forbidden: {relative}")
        if re.search(r"\bAKIA[0-9A-Z]{16}\b|\bsk-[A-Za-z0-9_-]{20,}\b|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", text):
            errors.append(f"Potential embedded secret: {relative}")
        if path.suffix == ".py":
            try:
                ast.parse(text, filename=str(relative))
            except SyntaxError as exc:
                errors.append(f"Python syntax: {relative}:{exc.lineno}: {exc.msg}")
        if path.suffix == ".json":
            try:
                json.loads(text)
            except json.JSONDecodeError as exc:
                errors.append(f"JSON syntax: {relative}:{exc.lineno}: {exc.msg}")
    total = sum(path.stat().st_size for path in files)
    if len(files) > MAX_FILES:
        errors.append(f"Too many files: {len(files)}")
    if total > MAX_TOTAL_BYTES:
        errors.append(f"Bundle too large: {total}")
    for name in REQUIRED:
        if not (root / name).is_file():
            errors.append(f"Required file missing: {name}")
    skill = root / "SKILL.md"
    if skill.is_file():
        errors.extend(frontmatter_errors(skill.read_text(encoding="utf-8")))
    github = root / "GITHUB_URL.txt"
    if github.is_file():
        lines = github.read_text(encoding="utf-8").splitlines()
        first = lines[0].strip() if lines else ""
        if first != "PENDING_USER_PUBLIC_GITHUB_URL" and not re.match(r"^https://github\.com/[^/\s]+/[^/\s]+(?:[/?#].*)?$", first):
            errors.append("GITHUB_URL.txt first line must be PENDING_USER_PUBLIC_GITHUB_URL or a valid GitHub repository/work URL")
    case_path = root / "examples/synthetic/input/case.json"
    if case_path.is_file():
        case = json.loads(case_path.read_text(encoding="utf-8"))
        if case.get("synthetic") is not True or "synthetic" not in str(case.get("case_id", "")).lower():
            errors.append("Synthetic input must be explicitly labeled")
        if not isinstance(case.get("output_contract"), dict):
            errors.append("Synthetic output_contract must be an object")
    result_path = root / "examples/synthetic/output/result.json"
    if result_path.is_file():
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if result.get("synthetic") is not True or result.get("qa", {}).get("official_test") is not False:
            errors.append("Synthetic result must set synthetic=true and qa.official_test=false")
        if result.get("illustrative_only") is not True or result.get("status") != "illustrative_not_run":
            errors.append("Bundled example result must be labeled illustrative_not_run")
    return errors, {"files": len(files), "bytes": total}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args()
    errors, stats = validate(args.root.resolve())
    report = {"status": "fail" if errors else "pass", **stats, "limits": {"files": MAX_FILES, "file_bytes": MAX_FILE_BYTES, "total_bytes": MAX_TOTAL_BYTES}, "official_test": False}
    print(json.dumps(report, ensure_ascii=False))
    for error in errors:
        print(f"ERROR {error}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())

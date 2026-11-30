#!/usr/bin/env python3
"""Validate the portable Skill resource bundle without writing cache files."""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
REQUIRED = [
    "SKILL.md", "USAGE.md", "GITHUB_URL.txt", "scripts/qa.py",
    "rules/editing-protocol.md", "rules/style-guides.md", "rules/runtime-contract.md",
    "templates/result.template.json", "templates/changes.template.json",
    "templates/terminology.template.json", "examples/synthetic/input/case.json",
    "examples/synthetic/input/task.md", "examples/synthetic/input/materials/source.md",
    "examples/synthetic/output/result.json", "examples/synthetic/output/changes.json",
]
SECRET_NAMES = {".env", "id_rsa", "id_ed25519", "credentials", "credentials.json"}
SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx"}
CACHE_NAMES = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".git"}


def parse_frontmatter(text: str) -> tuple[dict[str, str], list[str]]:
    errors: list[str] = []
    lines = text.splitlines()
    if not lines or lines[0] != "---":
        return {}, ["SKILL.md must start with YAML frontmatter."]
    try:
        end = lines[1:].index("---") + 1
    except ValueError:
        return {}, ["SKILL.md frontmatter has no closing --- delimiter."]
    values: dict[str, str] = {}
    for number, line in enumerate(lines[1:end], 2):
        if not line.strip():
            continue
        match = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_-]*):\s*(.*)", line)
        if not match:
            errors.append(f"Unsupported or invalid frontmatter at line {number}.")
            continue
        key, value = match.groups()
        if key in values:
            errors.append(f"Duplicate frontmatter key: {key}.")
        values[key] = value.strip().strip("\"'")
    extra = set(values) - {"name", "description"}
    missing = {"name", "description"} - set(values)
    if extra:
        errors.append("Frontmatter allows only name/description; extra: " + ", ".join(sorted(extra)))
    if missing:
        errors.append("Frontmatter missing: " + ", ".join(sorted(missing)))
    name = values.get("name", "")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) or len(name) > 64:
        errors.append("Skill name must be lowercase hyphenated and at most 64 characters.")
    if len(values.get("description", "")) < 20:
        errors.append("Skill description is missing or too short to support triggering.")
    return values, errors


def validate(root: Path) -> tuple[list[str], dict[str, int]]:
    errors: list[str] = []
    if not root.is_dir():
        return [f"Not a directory: {root}"], {"files": 0, "bytes": 0}
    paths = sorted(root.rglob("*"))
    files: list[Path] = []
    for path in paths:
        rel = path.relative_to(root)
        if path.is_symlink():
            errors.append(f"Symlink forbidden: {rel}")
            continue
        if any(part in CACHE_NAMES for part in rel.parts):
            errors.append(f"VCS/cache artifact forbidden: {rel}")
            continue
        if path.is_dir():
            continue
        if not path.is_file():
            errors.append(f"Non-regular file forbidden: {rel}")
            continue
        files.append(path)
        if path.name in SECRET_NAMES or path.suffix.lower() in SECRET_SUFFIXES:
            errors.append(f"Potential secret file forbidden: {rel}")
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            errors.append(f"File exceeds 500KB: {rel} ({size} bytes)")
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeError, OSError) as exc:
            errors.append(f"Not readable UTF-8: {rel}: {exc}")
            continue
        if "\x00" in text:
            errors.append(f"NUL/binary content forbidden: {rel}")
        personal_prefixes = ("/" + "Users" + "/", "/" + "home" + "/", "/" + "bohr" + "-workspace" + "/")
        if any(prefix in text for prefix in personal_prefixes):
            errors.append(f"Personal/workspace absolute path forbidden: {rel}")
        if re.search(r"\bAKIA[0-9A-Z]{16}\b|\bsk-[A-Za-z0-9_-]{20,}\b|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", text):
            errors.append(f"Potential embedded secret forbidden: {rel}")
        if path.suffix == ".py":
            try:
                ast.parse(text, filename=str(rel))
            except SyntaxError as exc:
                errors.append(f"Python syntax error: {rel}:{exc.lineno}: {exc.msg}")
        if path.suffix == ".json":
            try:
                json.loads(text)
            except json.JSONDecodeError as exc:
                errors.append(f"JSON syntax error: {rel}:{exc.lineno}: {exc.msg}")
    total = sum(path.stat().st_size for path in files)
    if len(files) > MAX_FILES:
        errors.append(f"Too many files: {len(files)} > {MAX_FILES}")
    if total > MAX_TOTAL_BYTES:
        errors.append(f"Bundle too large: {total} > {MAX_TOTAL_BYTES} bytes")
    for item in REQUIRED:
        if not (root / item).is_file():
            errors.append(f"Required file missing: {item}")
    if (root / "SKILL.md").is_file():
        _, front_errors = parse_frontmatter((root / "SKILL.md").read_text(encoding="utf-8"))
        errors.extend(front_errors)
    github = root / "GITHUB_URL.txt"
    if github.is_file():
        lines = github.read_text(encoding="utf-8").splitlines()
        first = lines[0].strip() if lines else ""
        if first != "PENDING_USER_PUBLIC_GITHUB_URL" and not re.match(r"^https://github\.com/[^/\s]+/[^/\s]+(?:[/?#].*)?$", first):
            errors.append("GITHUB_URL.txt first line must be PENDING_USER_PUBLIC_GITHUB_URL or a valid GitHub repository/work URL.")
    example_case = root / "examples/synthetic/input/case.json"
    if example_case.is_file():
        try:
            case = json.loads(example_case.read_text(encoding="utf-8"))
            if "synthetic" not in str(case.get("case_id", "")).lower() or case.get("synthetic") is not True:
                errors.append("Synthetic example must have synthetic=true and a case_id containing 'synthetic'.")
        except json.JSONDecodeError:
            pass  # The general UTF-8/JSON check already reports it.
    return errors, {"files": len(files), "bytes": total}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args()
    errors, stats = validate(args.root.resolve())
    print(json.dumps({"status": "fail" if errors else "pass", **stats,
                      "limits": {"files": MAX_FILES, "total_bytes": MAX_TOTAL_BYTES,
                                 "file_bytes": MAX_FILE_BYTES}}, ensure_ascii=False))
    for error in errors:
        print("ERROR " + error, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())

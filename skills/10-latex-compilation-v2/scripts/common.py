#!/usr/bin/env python3
"""Shared, standard-library-only helpers for reproducible LaTeX case runs."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import difflib
import hashlib
import json
import os
from pathlib import Path
import shutil
from typing import Any


VERSION = "2.0.0"


class InputError(ValueError):
    """An input is missing, ambiguous, or outside the permitted tree."""


def read_bytes(path: Path) -> bytes:
    return path.read_bytes()


def read_source(path: Path) -> str:
    """Decode for analysis only; never silently rewrite the original encoding."""
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="utf-8", errors="replace")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def assert_no_symlink_path(path: Path) -> None:
    """Reject a symlink in an output path, including an existing final component."""
    for candidate in (path, *path.parents):
        if candidate.is_symlink():
            raise InputError(f"Symlink forbidden in output path: {candidate}")


def write_json(path: Path, value: Any) -> None:
    assert_no_symlink_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    assert_no_symlink_path(path)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def regular_file_within(base: Path, relative: str | Path) -> tuple[Path, bool]:
    """Return a lexical output path and whether it is an ordinary contained file."""
    candidate = Path(relative)
    if candidate.is_absolute() or ".." in candidate.parts or candidate == Path("."):
        return base / candidate, False
    lexical = base / candidate
    try:
        assert_no_symlink_path(lexical)
        lexical.resolve().relative_to(base.resolve())
    except (InputError, ValueError, OSError):
        return lexical, False
    return lexical, lexical.is_file() and not lexical.is_symlink()


def load_case(input_dir: Path) -> tuple[dict[str, Any], str]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    if not case_path.is_file() or not task_path.is_file():
        raise InputError("Both case.json and task.md must exist in the input directory")
    try:
        case = json.loads(case_path.read_text(encoding="utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise InputError(f"Invalid UTF-8 case.json: {exc}") from exc
    if not isinstance(case, dict):
        raise InputError("case.json must contain an object")
    case_id = case.get("case_id", case.get("id"))
    if not isinstance(case_id, str) or not case_id.strip():
        raise InputError("case.json requires a non-empty case_id (or id)")
    case["case_id"] = case_id
    contract = case.get("output_contract", {})
    if not isinstance(contract, (dict, list)):
        raise InputError("output_contract must be an object or an array")
    try:
        task = task_path.read_text(encoding="utf-8")
    except UnicodeError as exc:
        raise InputError(f"task.md must be UTF-8: {exc}") from exc
    return case, task


def contained_path(base: Path, relative: str | Path) -> Path:
    """Resolve a case-relative path without permitting absolute/path escape."""
    candidate = Path(relative)
    if candidate.is_absolute():
        raise InputError(f"Absolute input paths are not accepted: {candidate}")
    base_resolved = base.resolve()
    resolved = (base_resolved / candidate).resolve()
    if resolved != base_resolved and base_resolved not in resolved.parents:
        raise InputError(f"Path escapes the project: {relative}")
    return resolved


def assert_no_symlinks(root: Path) -> None:
    for path in root.rglob("*"):
        if path.is_symlink():
            raise InputError(f"Symlinked input is not copied: {path.relative_to(root)}")


def copy_tree(source: Path, destination: Path) -> None:
    if not source.is_dir():
        raise InputError(f"Source directory does not exist: {source}")
    assert_no_symlinks(source)
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, destination, dirs_exist_ok=True, symlinks=False)


def replace_owned_tree(source: Path, destination: Path, expected_parent: Path, expected_name: str) -> None:
    """Replace only the fixed runtime artifact directory owned by this runner."""
    resolved = destination.resolve()
    if resolved.parent != expected_parent.resolve() or resolved.name != expected_name:
        raise InputError(f"Refusing to replace unexpected path: {destination}")
    if destination.exists():
        if destination.is_symlink() or not destination.is_dir():
            raise InputError(f"Refusing to replace non-directory artifact: {destination}")
        shutil.rmtree(destination)
    copy_tree(source, destination)


def snapshot(root: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    if not root.is_dir():
        return records
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        if path.is_symlink():
            raise InputError(f"Symlink forbidden in snapshot: {path}")
        data = path.read_bytes()
        records.append({
            "path": path.relative_to(root).as_posix(),
            "bytes": len(data),
            "sha256": sha256_bytes(data),
            "utf8": _is_utf8(data),
        })
    return records


def _is_utf8(data: bytes) -> bool:
    try:
        data.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def change_records(original: Path, current: Path, diff_dir: Path) -> list[dict[str, Any]]:
    before = {item["path"]: item for item in snapshot(original)}
    after = {item["path"]: item for item in snapshot(current)}
    assert_no_symlink_path(diff_dir)
    diff_dir.mkdir(parents=True, exist_ok=True)
    assert_no_symlink_path(diff_dir)
    assert_no_symlinks(diff_dir)
    # Only this run's records may reference diff files; remove all owned stale diffs.
    for old_diff in diff_dir.glob("*.diff"):
        if old_diff.is_symlink():
            raise InputError(f"Symlink forbidden in changes: {old_diff}")
        if old_diff.is_file():
            old_diff.unlink()
    records: list[dict[str, Any]] = []
    for name in sorted(set(before) | set(after)):
        old, new = before.get(name), after.get(name)
        if old and new and old["sha256"] == new["sha256"]:
            continue
        status = "added" if old is None else "deleted" if new is None else "modified"
        record: dict[str, Any] = {
            "path": name,
            "status": status,
            "before_sha256": old["sha256"] if old else None,
            "after_sha256": new["sha256"] if new else None,
            "diff": None,
            "semantic_note_required": status != "deleted",
        }
        if status != "deleted" and (old is None or old["utf8"]) and new["utf8"]:
            old_lines = read_source(original / name).splitlines(keepends=True) if old else []
            new_lines = read_source(current / name).splitlines(keepends=True)
            diff = "".join(difflib.unified_diff(old_lines, new_lines, fromfile=f"original/{name}", tofile=f"current/{name}"))
            readable = name.replace("/", "__")
            safe_name = readable[:140] + "-" + sha256_bytes(name.encode("utf-8"))[:16] + ".diff"
            diff_path = diff_dir / safe_name
            assert_no_symlink_path(diff_path)
            diff_path.parent.mkdir(parents=True, exist_ok=True)
            diff_path.write_text(diff, encoding="utf-8")
            record["diff"] = f"changes/{safe_name}"
        records.append(record)
    return records


def nested_value(case: dict[str, Any], keys: tuple[str, ...]) -> Any:
    """Find explicit configuration at the top level or in common build sections."""
    for key in keys:
        if key in case and case[key] not in (None, ""):
            return case[key]
    for section in ("build", "latex", "source", "template"):
        values = case.get(section)
        if isinstance(values, dict):
            for key in keys:
                if key in values and values[key] not in (None, ""):
                    return values[key]
    return None


def command_display(argv: list[str], replacements: dict[str, str] | None = None) -> str:
    import shlex
    replacements = replacements or {}
    return " ".join(shlex.quote(replacements.get(arg, arg)) for arg in argv)


def input_sources(input_dir: Path) -> list[dict[str, Any]]:
    records = []
    for item in snapshot(input_dir):
        records.append({"path": item["path"], "sha256": item["sha256"], "bytes": item["bytes"], "kind": "provided_input"})
    return records


def load_change_notes(work: Path) -> list[dict[str, Any]]:
    path = work / "change-notes.json"
    if not path.is_file():
        return []
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise InputError(f"Invalid change-notes.json: {exc}") from exc
    if not isinstance(value, list):
        raise InputError("change-notes.json must be an array")
    required = {"path", "reason", "source"}
    for index, note in enumerate(value):
        if not isinstance(note, dict) or not required.issubset(note):
            raise InputError(f"change-notes.json item {index} requires path, reason and source")
        for key in sorted(required):
            if not isinstance(note[key], str) or not note[key].strip():
                raise InputError(f"change-notes.json item {index} has an empty or non-string {key}")
        note_path = Path(note["path"])
        if note_path.is_absolute() or ".." in note_path.parts or note_path == Path("."):
            raise InputError(f"change-notes.json item {index} has an unsafe path")
    return value

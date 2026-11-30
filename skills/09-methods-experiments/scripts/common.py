#!/usr/bin/env python3
"""Shared, standard-library I/O and exact source-location helpers."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

TEXT_SUFFIXES = {
    ".md", ".txt", ".tex", ".json", ".jsonl", ".csv", ".tsv", ".xml", ".html",
    ".py", ".r", ".jl", ".sh", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".log",
}
RUNTIME_FIELDS = {
    "case_id", "status", "artifacts", "sources", "uncertainty", "change_records",
    "qa", "counts", "output_contract", "synthetic",
}
PHASES = ("training", "validation", "testing")


class InputError(ValueError):
    """Input cannot be read without guessing or losing provenance."""


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise InputError(f"Cannot read UTF-8 text {path.name}: {exc}") from exc


def load_json(path: Path) -> Any:
    try:
        return json.loads(read_text(path))
    except json.JSONDecodeError as exc:
        raise InputError(f"Invalid JSON in {path.name}: line {exc.lineno}: {exc.msg}") from exc


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def norm(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value if value is not None else "")).strip()


def digest_bytes(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def text_digest(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_case(input_dir: Path) -> tuple[dict[str, Any], str]:
    case_path, task_path = input_dir / "case.json", input_dir / "task.md"
    if not case_path.is_file() or not task_path.is_file():
        raise InputError("Both case.json and task.md are required in the input directory")
    case = load_json(case_path)
    if not isinstance(case, dict) or not norm(case.get("case_id")):
        raise InputError("case.json must be an object with a non-empty case_id")
    if not isinstance(case.get("output_contract", {}), dict):
        raise InputError("output_contract must be an object")
    return case, read_text(task_path)


def resolve_relative(root: Path, relative: str) -> Path:
    path = Path(relative)
    if not relative or path.is_absolute() or ".." in path.parts:
        raise InputError(f"Source path must be relative and traversal-free: {relative!r}")
    return root / path


def explicit_paths(case: dict[str, Any]) -> list[str]:
    found: list[str] = []
    materials = case.get("materials", [])
    if isinstance(materials, str):
        found.append(materials)
    elif isinstance(materials, list):
        for item in materials:
            if isinstance(item, str):
                found.append(item)
            elif isinstance(item, dict) and isinstance(item.get("path"), str):
                found.append(item["path"])
    for key in ("code", "config", "logs", "data_description", "artifacts"):
        value = case.get(key)
        if isinstance(value, str):
            found.append(value)
        elif isinstance(value, list):
            found.extend(item for item in value if isinstance(item, str))
    return found


def discover_materials(case: dict[str, Any], input_dir: Path, work: Path) -> list[dict[str, Any]]:
    """Inventory actual files; optionally create page-preserving PDF text in work."""
    candidates: set[Path] = set()
    materials_root = input_dir / "materials"
    if materials_root.is_dir():
        candidates.update(path for path in materials_root.rglob("*") if path.is_file() and not path.is_symlink())
    for relative in explicit_paths(case):
        path = resolve_relative(input_dir, relative)
        if path.is_file() and not path.is_symlink():
            candidates.add(path)
    if not candidates:
        for path in input_dir.rglob("*"):
            if path.is_file() and not path.is_symlink() and path.name not in {"case.json", "task.md"}:
                candidates.add(path)
    records: list[dict[str, Any]] = []
    for path in sorted(candidates, key=lambda item: item.relative_to(input_dir).as_posix()):
        relative = path.relative_to(input_dir).as_posix()
        suffix = path.suffix.lower()
        if suffix not in TEXT_SUFFIXES | {".pdf"}:
            continue
        record: dict[str, Any] = {
            "source_path": relative, "bytes": path.stat().st_size,
            "sha256": digest_bytes(path), "media_type": "pdf" if suffix == ".pdf" else "text",
        }
        if suffix == ".pdf":
            extracted = work / "extracted" / (relative + ".txt")
            extracted.parent.mkdir(parents=True, exist_ok=True)
            error = "pdftotext unavailable; use the platform PDF tool to create the documented extracted text"
            executable = shutil.which("pdftotext")
            if executable:
                try:
                    process = subprocess.run(
                        [executable, "-layout", str(path), str(extracted)],
                        capture_output=True, text=True, timeout=60, check=False,
                    )
                    if process.returncode:
                        error = norm(process.stderr) or "pdftotext failed"
                except subprocess.TimeoutExpired:
                    error = "pdftotext timed out after 60 seconds"
            if extracted.is_file() and extracted.stat().st_size:
                try:
                    read_text(extracted)
                    record["text_path"] = extracted.relative_to(work).as_posix()
                    record["text_sha256"] = digest_bytes(extracted)
                except InputError as exc:
                    error = str(exc)
            if not record.get("text_path"):
                record["extraction_error"] = error
        else:
            read_text(path)
        records.append(record)
    return records


def read_source(record: dict[str, Any], input_dir: Path, work: Path) -> str:
    if record.get("text_path"):
        return read_text(resolve_relative(work, record["text_path"]))
    path = resolve_relative(input_dir, record["source_path"])
    if path.suffix.lower() == ".pdf":
        raise InputError(f"PDF has no extracted text: {record['source_path']}")
    return read_text(path)


def source_record(evidence: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any] | None:
    for record in records:
        if evidence.get("source_path") != record["source_path"]:
            continue
        if evidence.get("text_path") and evidence["text_path"] != record.get("text_path"):
            continue
        return record
    return None


def verify_excerpt(
    evidence: dict[str, Any], records: list[dict[str, Any]], input_dir: Path, work: Path,
) -> tuple[bool, str]:
    """Verify exact normalized excerpt plus a line range or PDF page locator."""
    record = source_record(evidence, records)
    if not record:
        return False, "source_path/text_path is not in the discovered material inventory"
    excerpt = norm(evidence.get("excerpt"))
    locator = norm(evidence.get("locator"))
    if not excerpt or not locator:
        return False, "evidence needs a non-empty excerpt and locator"
    try:
        text = read_source(record, input_dir, work)
    except InputError as exc:
        return False, str(exc)
    if excerpt not in norm(text):
        return False, "excerpt does not occur in the cited source"
    line_match = re.fullmatch(r"line=(\d+)(?:-(\d+))?", locator)
    if line_match:
        start = int(line_match.group(1))
        end = int(line_match.group(2) or start)
        lines = text.splitlines()
        if start < 1 or end < start or end > len(lines):
            return False, "line locator is outside the source"
        if excerpt not in norm("\n".join(lines[start - 1:end])):
            return False, "excerpt is not contained in the located line range"
        return True, "source_excerpt_and_line_matched"
    page_match = re.fullmatch(r"page=(\d+)", locator)
    if page_match and record["media_type"] == "pdf":
        page = int(page_match.group(1))
        pages = text.split("\f")
        if not 1 <= page <= len(pages) or excerpt not in norm(pages[page - 1]):
            return False, "excerpt is not on the located PDF page"
        return True, "source_excerpt_and_page_matched"
    return False, "locator must be line=N, line=N-M, or page=N for an extracted PDF"


def empty_plan() -> dict[str, Any]:
    return {
        "parameters": [], "steps": [], "settings": [], "datasets": [], "baselines": [],
        "evaluation": [], "reproducibility": {"commands": []}, "limitations": [], "gaps": [],
    }


def scaffold() -> str:
    return """# 方法与实验（材料不足，待补全）

## 方法步骤

[待作者确认] 尚未提供有来源的输入—操作—输出—判断步骤。

## 实验设置

### 训练设置

[待作者确认] 训练硬件、软件版本、种子与重复次数未由 Agent 填齐。

### 验证设置

[待作者确认] 验证条件未由 Agent 填齐。

### 测试设置

[待作者确认] 测试条件未由 Agent 填齐。

## 数据集与划分

[待作者确认] 数据集版本、规模、预处理和训练/验证/测试划分未由 Agent 填齐。

## 基线与评价

[待作者确认] 基线版本、同预算条件、指标和统计方式未由 Agent 填齐。

## 复现命令与限制

[待作者确认] 代码版本、环境、数据获取、命令和具体失效场景未由 Agent 填齐。
"""


def base_result(case: dict[str, Any]) -> dict[str, Any]:
    contract = case.get("output_contract", {})
    result = dict(contract)
    result.update({
        "case_id": case["case_id"], "status": "partial", "artifacts": {}, "sources": [],
        "uncertainty": [], "change_records": [], "qa": {}, "counts": {}, "output_contract": contract,
    })
    if "synthetic" in case:
        result["synthetic"] = case["synthetic"]
    return result


def failure_result(input_dir: Path, output: Path, exc: BaseException) -> None:
    case: dict[str, Any] = {}
    try:
        value = json.loads((input_dir / "case.json").read_text(encoding="utf-8"))
        if isinstance(value, dict):
            case = value
    except (OSError, UnicodeError, json.JSONDecodeError):
        pass
    if case and norm(case.get("case_id")) and isinstance(case.get("output_contract", {}), dict):
        result = base_result(case)
    else:
        result = {
            "case_id": case.get("case_id", "unknown"), "output_contract": case.get("output_contract", {}),
        }
    result.update({
        "status": "failed", "artifacts": {}, "sources": [],
        "uncertainty": [{"code": "input_or_runtime_error", "severity": "error",
                         "message": f"{type(exc).__name__}: {exc}"}],
        "change_records": [{"sequence": 1, "action": "failed", "detail": type(exc).__name__}],
        "qa": {"status": "not_run", "official_test": False},
    })
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "result.json", result)

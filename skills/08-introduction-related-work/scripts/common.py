#!/usr/bin/env python3
"""Shared I/O and source-location utilities; no scientific claims are generated here."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

TEXT_SUFFIXES = {".md", ".txt", ".tex", ".bib", ".ris", ".json", ".csv", ".tsv", ".html", ".xml"}
STANDARD_RESULT_FIELDS = {"case_id", "status", "artifacts", "sources", "uncertainty", "change_records", "qa", "counts", "output_contract", "synthetic"}


class InputError(ValueError):
    """An input cannot be read or interpreted without inventing content."""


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


def digest_bytes(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


def text_digest(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def norm(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def load_case(input_dir: Path) -> tuple[dict[str, Any], str]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    if not case_path.is_file():
        raise InputError("Missing /input/case.json")
    if not task_path.is_file():
        raise InputError("Missing /input/task.md")
    case = load_json(case_path)
    if not isinstance(case, dict) or not norm(case.get("case_id")):
        raise InputError("case.json must be an object with a non-empty case_id")
    contract = case.get("output_contract", {})
    if not isinstance(contract, dict):
        raise InputError("output_contract must be an object so every field can be preserved")
    return case, read_text(task_path)


def safe_name(value: str, fallback: str) -> str:
    value = Path(value).name
    if value in {"", ".", ".."} or "\x00" in value:
        return fallback
    return value


def resolve_relative(root: Path, relative: str) -> Path:
    if not relative or Path(relative).is_absolute() or ".." in Path(relative).parts:
        raise InputError(f"Source paths must be relative and remain in the input/work roots: {relative!r}")
    # The lexical checks above prevent traversal. Avoid resolve()-based containment:
    # mounted workspaces may expose different aliases for the same file.
    return root / relative


def _explicit_paths(case: dict[str, Any]) -> list[str]:
    found: list[str] = []
    for key in ("manuscript", "paper", "source_paper", "references", "library"):
        value = case.get(key)
        if isinstance(value, str):
            found.append(value)
    materials = case.get("materials", [])
    if isinstance(materials, str):
        found.append(materials)
    elif isinstance(materials, list):
        for item in materials:
            if isinstance(item, str):
                found.append(item)
            elif isinstance(item, dict) and isinstance(item.get("path"), str):
                found.append(item["path"])
    return found


def discover_materials(case: dict[str, Any], input_dir: Path, work: Path) -> list[dict[str, Any]]:
    """Read actual material files and optionally extract PDFs with pdftotext."""
    candidates: set[Path] = set()
    materials_root = input_dir / "materials"
    if materials_root.is_dir():
        candidates.update(p for p in materials_root.rglob("*") if p.is_file() and not p.is_symlink())
    for relative in _explicit_paths(case):
        path = resolve_relative(input_dir, relative)
        if path.is_file() and not path.is_symlink():
            candidates.add(path)
    if not candidates:
        for path in input_dir.rglob("*"):
            if not path.is_file() or path.is_symlink():
                continue
            rel = path.relative_to(input_dir)
            if rel.parts and rel.parts[0] == "materials":
                continue
            if path.name in {"case.json", "task.md", "writing_plan.json", "manuscript.md"}:
                continue
            if path.suffix.lower() in TEXT_SUFFIXES | {".pdf"}:
                candidates.add(path)
    records: list[dict[str, Any]] = []
    for path in sorted(candidates, key=lambda p: p.relative_to(input_dir).as_posix()):
        rel = path.relative_to(input_dir).as_posix()
        suffix = path.suffix.lower()
        if suffix not in TEXT_SUFFIXES | {".pdf"}:
            continue
        record: dict[str, Any] = {
            "source_path": rel,
            "bytes": path.stat().st_size,
            "sha256": digest_bytes(path),
            "media_type": "pdf" if suffix == ".pdf" else "text",
        }
        if suffix == ".pdf":
            extracted = work / "extracted" / (rel + ".txt")
            extracted.parent.mkdir(parents=True, exist_ok=True)
            executable = shutil.which("pdftotext")
            error = "pdftotext is unavailable; use the platform PDF tool and create the documented extracted text"
            if executable:
                try:
                    proc = subprocess.run(
                        [executable, "-layout", str(path), str(extracted)],
                        capture_output=True, text=True, timeout=60, check=False,
                    )
                    if proc.returncode != 0:
                        error = norm(proc.stderr) or "pdftotext failed"
                except subprocess.TimeoutExpired:
                    error = "pdftotext timed out after 60 seconds"
            # A platform PDF tool may have created this file between inspect and apply.
            # Reuse only non-empty UTF-8 text; never treat a failed/empty extraction as evidence.
            if extracted.is_file() and extracted.stat().st_size > 0:
                try:
                    read_text(extracted)
                    record["text_path"] = extracted.relative_to(work).as_posix()
                    record["text_sha256"] = digest_bytes(extracted)
                except InputError as exc:
                    error = str(exc)
            if not record.get("text_path"):
                record["extraction_error"] = error
        else:
            # Decode now so broken evidence files cannot silently become empty sources.
            read_text(path)
        records.append(record)
    return records


def source_path_for(record: dict[str, Any]) -> str:
    return record.get("text_path") or record["source_path"]


def read_source(record: dict[str, Any], input_dir: Path, work: Path) -> str:
    if record.get("text_path"):
        return read_text(resolve_relative(work, record["text_path"]))
    path = resolve_relative(input_dir, record["source_path"])
    if path.suffix.lower() == ".pdf":
        raise InputError(f"PDF has no extracted text_path: {record['source_path']}")
    return read_text(path)


def slugify_heading(title: str) -> str:
    title = re.sub(r"[#*`~\[\](){}<>]", "", title).strip().lower()
    title = re.sub(r"[\s]+", "-", title)
    title = re.sub(r"[^\w\-一-鿿]", "", title)
    return title.strip("-")


def classify_anchor(fragment: str, context: str = "") -> str:
    value = (fragment + " " + context).lower()
    if re.search(r"(^|\W)(fig(?:ure)?[.\-_ ]|图\s*\d)|fig-", value):
        return "figure"
    if re.search(r"(^|\W)(table[.\-_ ]|表\s*\d)|table-", value):
        return "table"
    if re.search(r"method|方法|模型|算法|approach", value):
        return "method"
    if re.search(r"result|实验|结果|evaluation|ablation|消融", value):
        return "result"
    if re.search(r"page=", value):
        return "page"
    return "section"


def extract_anchors(record: dict[str, Any], input_dir: Path, work: Path) -> list[dict[str, str]]:
    if record.get("extraction_error") and not record.get("text_path"):
        return []
    text = read_source(record, input_dir, work)
    rel = record["source_path"]
    anchors: list[dict[str, str]] = []
    seen: set[str] = set()

    def add(fragment: str, kind: str, excerpt: str = "") -> None:
        anchor = rel + "#" + fragment
        if fragment and anchor not in seen:
            seen.add(anchor)
            anchors.append({"anchor": anchor, "kind": kind, "source_path": rel, "excerpt": norm(excerpt)[:500]})

    for match in re.finditer(r"<a\s+[^>]*id=[\"']([^\"']+)[\"'][^>]*>\s*</a>|<[^>]*\sid=[\"']([^\"']+)[\"'][^>]*>", text, re.I):
        fragment = match.group(1) or match.group(2)
        # An explicit id is the anchor label; nearby figure text must not reclassify
        # an unambiguous method id (or vice versa).
        add(fragment, classify_anchor(fragment))
    for line in text.splitlines():
        heading = re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", line)
        if heading:
            fragment = slugify_heading(heading.group(1))
            add(fragment, classify_anchor(fragment, heading.group(1)), line)
        label = re.search(r"\b(Fig(?:ure)?\.?\s*\d+[A-Za-z]?|Table\s*\d+[A-Za-z]?)\b|([图表]\s*\d+[A-Za-z]?)", line, re.I)
        if label:
            raw = label.group(1) or label.group(2)
            fragment = re.sub(r"[.\s]+", "-", raw.lower()).strip("-")
            add(fragment, classify_anchor(fragment, raw), line)
    if record["media_type"] == "pdf":
        pages = text.split("\f")
        for number, page in enumerate(pages, 1):
            if norm(page):
                add(f"page={number}", "page", page[:500])
    return anchors


def build_anchor_registry(records: list[dict[str, Any]], input_dir: Path, work: Path) -> list[dict[str, str]]:
    anchors: list[dict[str, str]] = []
    for record in records:
        anchors.extend(extract_anchors(record, input_dir, work))
    return anchors


def evidence_record(evidence: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any] | None:
    source_path = evidence.get("source_path")
    text_path = evidence.get("text_path")
    for record in records:
        if source_path == record["source_path"] and (not text_path or text_path == record.get("text_path")):
            return record
    return None


def verify_excerpt(evidence: dict[str, Any], records: list[dict[str, Any]], input_dir: Path, work: Path) -> tuple[bool, str]:
    record = evidence_record(evidence, records)
    if not record:
        return False, "source_path/text_path is not a discovered material"
    if not norm(evidence.get("excerpt")):
        return False, "empty excerpt"
    try:
        text = read_source(record, input_dir, work)
    except InputError as exc:
        return False, str(exc)
    if norm(evidence["excerpt"]) not in norm(text):
        return False, "excerpt does not occur in the cited source text"
    locator = str(evidence.get("locator") or "")
    if not locator:
        return False, "missing locator"
    if locator.startswith("line="):
        try:
            line = int(locator.split("=", 1)[1])
            lines = text.splitlines()
            if not 1 <= line <= len(lines):
                return False, "line locator is outside the source"
            if norm(evidence["excerpt"]) not in norm("\n".join(lines[max(0, line - 3):line + 2])):
                return False, "excerpt is not near the line locator"
        except (ValueError, IndexError):
            return False, "invalid line locator"
    elif locator.startswith("page="):
        try:
            page = int(locator.split("=", 1)[1])
            pages = text.split("\f")
            if not 1 <= page <= len(pages) or norm(evidence["excerpt"]) not in norm(pages[page - 1]):
                return False, "excerpt is not on the located page"
        except (ValueError, IndexError):
            return False, "invalid page locator"
    else:
        fragments = {a["anchor"].split("#", 1)[1] for a in extract_anchors(record, input_dir, work)}
        if locator not in fragments:
            return False, "locator anchor is not present in the source"
    return True, "source_excerpt_and_locator_matched"


def empty_plan() -> dict[str, Any]:
    return {"sources": [], "claims": [], "groups": [], "gaps": [], "contributions": []}


def scaffold() -> str:
    return """# 引言与相关工作（待作者补全）

## 研究背景

[待补证据] 尚未提供基于实际材料的背景稿。 <!-- claim:PENDING-BACKGROUND -->

## 相关工作

[待补证据] 尚未提供按问题或方法路线组织的比较稿。 <!-- group:PENDING-GROUP -->

## 研究空白

[待补证据] 尚未提供由已引限制、未覆盖场景或冲突支持的空白推导。 <!-- gap:PENDING-GAP -->

## 贡献

[待补证据] 尚未提供与方法、图表和结果逐项对应的贡献。 <!-- contribution:PENDING-CONTRIBUTION -->
"""


def base_result(case: dict[str, Any]) -> dict[str, Any]:
    contract = case.get("output_contract", {})
    result = dict(contract)
    result.update({
        "case_id": case["case_id"],
        "status": "partial",
        "artifacts": {},
        "sources": [],
        "uncertainty": [],
        "change_records": [],
        "qa": {},
        "counts": {},
        "output_contract": contract,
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
    if case and isinstance(case.get("output_contract", {}), dict) and norm(case.get("case_id")):
        result = base_result(case)
    else:
        result = {"case_id": case.get("case_id", "unknown"), "status": "failed", "artifacts": {}, "sources": [],
                  "uncertainty": [], "change_records": [], "qa": {}, "counts": {}, "output_contract": case.get("output_contract", {})}
    result["status"] = "failed"
    result["uncertainty"] = [{"code": "input_or_runtime_error", "severity": "error", "message": f"{type(exc).__name__}: {exc}"}]
    result["change_records"] = [{"sequence": 1, "action": "fail_before_or_during_render", "detail": type(exc).__name__}]
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "result.json", result)

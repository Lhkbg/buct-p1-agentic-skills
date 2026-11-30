#!/usr/bin/env python3
"""Discover a runtime case, parse all supplied PDFs, and preserve its output contract."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

WORKFLOW_VERSION = "1.0.0"


def atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent, text=True)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def read_contract(input_dir: Path, case: dict) -> tuple[dict, str | None]:
    standalone = input_dir / "output_contract.json"
    if standalone.is_file():
        try:
            value = json.loads(standalone.read_text(encoding="utf-8"))
            if isinstance(value, dict):
                return value, "output_contract.json"
        except (OSError, UnicodeError, json.JSONDecodeError):
            return {}, "output_contract.json (unreadable)"
    value = case.get("output_contract")
    return (copy.deepcopy(value), "case.json:output_contract") if isinstance(value, dict) else ({}, None)


def contract_field_names(contract: dict) -> list[str]:
    if isinstance(contract.get("properties"), dict):
        return list(contract["properties"])
    metadata = {"$schema", "title", "description", "type", "required", "additionalProperties"}
    return [k for k in contract if k not in metadata]


def initial_result(case_id: str, contract: dict, contract_source: str | None, task_path: Path) -> dict:
    result = {"case_id": case_id, "status": "failed", "status_reason": "workflow has not completed",
              "task_result": None, "documents": [], "sources": [], "evidence": [], "uncertainty": [],
              "change_records": [{"sequence": 0, "action": "read_case_and_task", "task_md": task_path.name,
                                  "status": "completed"}],
              "output_contract": copy.deepcopy(contract),
              "output_contract_source": contract_source, "workflow_version": WORKFLOW_VERSION}
    for field in contract_field_names(contract):
        result.setdefault(field, None)
    return result


def public_copy(document_output: Path, final_dir: Path) -> None:
    final_dir.mkdir(parents=True, exist_ok=True)
    for name in ("document.json", "document.md", "blocks.jsonl", "tables.json", "manifest.json", "failure.json"):
        source = document_output / name
        if source.is_file():
            shutil.copyfile(source, final_dir / name)
    if (document_output / "previews").is_dir():
        (final_dir / "previews").mkdir(exist_ok=True)
        for preview in sorted((document_output / "previews").glob("*.png")):
            shutil.copyfile(preview, final_dir / "previews" / preview.name)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input-dir", type=Path, default=Path("/input"))
    ap.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    ap.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    ap.add_argument("--ocr", choices=("auto", "always", "never"), default="auto")
    ap.add_argument("--language", default="eng")
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--render-pages", default="first", help="'first', comma-separated pages, or empty")
    args = ap.parse_args(argv)
    input_dir, work_dir, output_dir = args.input_dir.resolve(), args.work_dir.resolve(), args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    case_path, task_path = input_dir / "case.json", input_dir / "task.md"
    case, task_text = {}, ""
    errors = []
    try:
        loaded = json.loads(case_path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError("case.json top level must be an object")
        case = loaded
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        errors.append(f"case.json: {exc}")
    try:
        task_text = task_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        errors.append(f"task.md: {exc}")
    case_id = case.get("case_id", case.get("id", "unknown-case-id"))
    if not isinstance(case_id, (str, int)):
        case_id = str(case_id)
    contract, contract_source = read_contract(input_dir, case)
    result = initial_result(str(case_id), contract, contract_source, task_path)
    result["uncertainty"].extend(errors)
    result["change_records"].append({"sequence": 1, "action": "save_early_result", "artifact": "result.json",
                                     "status": "completed"})
    atomic_json(output_dir / "result.json", result)
    try:
        (work_dir / "case.snapshot.json").write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (work_dir / "task.snapshot.md").write_text(task_text, encoding="utf-8")
    except OSError as exc:
        result["uncertainty"].append(f"work snapshot failed: {exc}")
    materials = sorted(p for p in input_dir.rglob("*") if p.is_file() and not p.is_symlink()) if input_dir.is_dir() else []
    pdfs = [p for p in materials if p.suffix.casefold() == ".pdf"]
    sources = []
    for path in materials:
        try:
            sources.append({"source_id": f"source-{len(sources)+1:03d}",
                            "path": path.relative_to(input_dir).as_posix(), "sha256": digest(path),
                            "bytes": path.stat().st_size})
        except OSError as exc:
            result["uncertainty"].append(f"cannot inventory {path.name}: {exc}")
    result["sources"] = sources
    parser = Path(__file__).resolve().with_name("parse_pdf.py")
    if not pdfs:
        result["uncertainty"].append("no PDF material was found under the input directory")
    for index, pdf in enumerate(pdfs):
        identity = digest(pdf)[:12]
        slug = re_safe_stem(pdf.stem)
        artifact_name = f"document-{index+1:03d}-{slug}-{identity}"
        parse_output = work_dir / artifact_name
        command = [sys.executable, str(parser), str(pdf), str(parse_output), "--ocr", args.ocr,
                   "--language", args.language, "--timeout", str(args.timeout)]
        if args.render_pages:
            command += ["--render-pages", args.render_pages]
        try:
            proc = subprocess.run(command, text=True, encoding="utf-8", errors="replace",
                                  capture_output=True, timeout=max(30, args.timeout * 4), check=False)
            returncode = proc.returncode
            stderr = proc.stderr.strip()[-2000:]
        except (OSError, subprocess.TimeoutExpired) as exc:
            returncode, stderr = 124, str(exc)
        final_dir = output_dir / "parsed" / artifact_name
        public_copy(parse_output, final_dir)
        document_json = final_dir / "document.json"
        doc_status, stats, uncertainties = "failed", {}, [stderr] if stderr else []
        if document_json.is_file():
            try:
                doc = json.loads(document_json.read_text(encoding="utf-8"))
                doc_status = doc.get("status", "partial")
                stats = doc.get("statistics", {})
                uncertainties += doc.get("uncertainty", [])
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                uncertainties.append(f"copied document.json unreadable: {exc}")
        relative_pdf = pdf.relative_to(input_dir).as_posix()
        document_record = {"source_path": relative_pdf, "source_sha256": identity and digest(pdf),
                           "status": doc_status, "parser_exit_code": returncode,
                           "editable_markdown": str((final_dir / "document.md").relative_to(output_dir)) if (final_dir / "document.md").is_file() else None,
                           "structured_json": str((final_dir / "document.json").relative_to(output_dir)) if document_json.is_file() else None,
                           "statistics": stats, "uncertainty": uncertainties}
        result["documents"].append(document_record)
        result["change_records"].append({"sequence": len(result["change_records"]), "action": "parse_pdf",
                                         "source": relative_pdf, "status": doc_status, "parser_exit_code": returncode})
        if returncode:
            result["status"] = "partial"
            result["status_reason"] = "at least one supplied PDF could not be parsed; remaining materials and partial artifacts were retained"
        atomic_json(output_dir / "result.json", result)
    statuses = [d["status"] for d in result["documents"]]
    if errors:
        result["status"], result["status_reason"] = "failed", "required case input could not be read"
    elif not pdfs:
        result["status"], result["status_reason"] = "partial", "no parsable PDF supplied; inspect listed sources or provide a PDF"
    elif all(s == "success" for s in statuses):
        result["status"], result["status_reason"] = "success", "all supplied PDFs parsed; task_result still requires task-specific completion"
    elif any(s in {"success", "partial"} for s in statuses):
        result["status"], result["status_reason"] = "partial", "some pages or PDFs have extraction limitations; inspect uncertainty fields"
    else:
        result["status"], result["status_reason"] = "failed", "no supplied PDF produced a parsed document"
    result["uncertainty"].append("run_case performs document parsing only; complete task_result from task.md and the cited parsed evidence, then use finalize_result.py")
    result["change_records"].append({"sequence": len(result["change_records"]), "action": "write_parse_workflow_result",
                                     "artifact": "result.json", "status": "completed"})
    atomic_json(output_dir / "result.json", result)
    print(json.dumps({"status": result["status"], "documents": len(result["documents"]),
                      "result": str(output_dir / "result.json")}, ensure_ascii=False))
    return 0 if result["documents"] and result["status"] != "failed" else 1


def re_safe_stem(value: str) -> str:
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in value).strip("-")
    return safe[:60] or "document"


if __name__ == "__main__":
    raise SystemExit(main())

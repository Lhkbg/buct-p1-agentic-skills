#!/usr/bin/env python3
"""Execute the /input -> /app/work -> /app/output LaTeX runtime contract."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
from typing import Any

from build import build_document
from common import InputError, change_records, input_sources, load_case, load_change_notes, replace_owned_tree, sha256_file, snapshot, write_json
from discover import discover
from qa import validate_sources
from render import render_pdf


def _next_logs(output: Path) -> Path:
    number = 1
    while (output / "logs" / f"run_{number:03d}").exists():
        number += 1
    path = output / "logs" / f"run_{number:03d}"
    path.mkdir(parents=True)
    return path


def _result_base(case: dict[str, Any]) -> dict[str, Any]:
    contract = case.get("output_contract", {})
    result = deepcopy(contract) if isinstance(contract, dict) else {}
    result.update({"case_id": case["case_id"], "output_contract": deepcopy(contract), "status": "failed", "sources": [], "uncertainty": [], "change_records": []})
    if case.get("synthetic") is True:
        result["synthetic"] = True
    return result


def _write_failure(input_dir: Path, output: Path, exc: Exception) -> None:
    try:
        case, _ = load_case(input_dir)
    except Exception:
        case = {"case_id": "unknown", "output_contract": {}}
    result = _result_base(case)
    result["uncertainty"] = [f"{type(exc).__name__}: {exc}"]
    result["error"] = {"type": type(exc).__name__, "message": str(exc)}
    try:
        result["sources"] = input_sources(input_dir)
    except Exception:
        pass
    result["contract_compliance"] = {"original_fields": sorted(case.get("output_contract", {})) if isinstance(case.get("output_contract", {}), dict) else [], "all_original_fields_present": True, "note": "Fields are retained even on failure; retained descriptive values are not evidence of completed artifacts."}
    write_json(output / "result.json", result)


def _contract_artifacts(case: dict[str, Any], output: Path) -> dict[str, Any]:
    contract = case.get("output_contract", {})
    required = case.get("required_artifacts", [])
    if isinstance(contract, dict) and not required:
        required = contract.get("required_artifacts", [])
    if isinstance(required, str):
        required = [required]
    checks = []
    if isinstance(required, list):
        for value in required:
            path = Path(str(value))
            safe = not path.is_absolute() and ".." not in path.parts
            checks.append({"path": str(value), "present": bool(safe and (output / path).is_file())})
    return {"required_artifacts": checks, "all_present": all(item["present"] for item in checks)}


def run(input_dir: Path, work: Path, output: Path, resume: bool, root_override: str | None, engine_override: str | None, max_runs: int, source_date_epoch: str | None) -> dict[str, Any]:
    case, task = load_case(input_dir)
    input_dir, work, output = input_dir.resolve(), work.resolve(), output.resolve()
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    state_path = work / "runtime-state.json"
    source = work / "source"
    original = work / "original"

    if resume:
        if not state_path.is_file() or not source.is_dir() or not original.is_dir():
            raise InputError("--resume requires a prior initialized work directory; no input was recopied")
        state = json.loads(state_path.read_text(encoding="utf-8"))
    else:
        if state_path.exists() or source.exists():
            raise InputError("Work directory is already initialized; use --resume to preserve edits or choose a fresh work directory")
        if (output / "result.json").exists():
            raise InputError("Output already contains result.json; choose a fresh output directory to avoid overwriting evidence")
        source.mkdir()
        for item in input_dir.iterdir():
            if item.name in {"case.json", "task.md"}:
                continue
            if item.is_symlink():
                raise InputError(f"Symlinked input forbidden: {item.name}")
            if item.is_dir():
                from common import copy_tree
                copy_tree(item, source / item.name)
            else:
                shutil.copyfile(item, source / item.name)
        from common import copy_tree
        copy_tree(source, original)
        provenance = output / "provenance"
        provenance.mkdir(exist_ok=True)
        shutil.copyfile(input_dir / "case.json", provenance / "case.json")
        shutil.copyfile(input_dir / "task.md", provenance / "task.md")
        replace_owned_tree(original, output / "source_snapshot", output, "source_snapshot")
        state = {"version": 1, "case_id": case["case_id"], "case_sha256": sha256_file(input_dir / "case.json"), "root": root_override, "engine": engine_override}
        write_json(state_path, state)
        write_json(output / "source-snapshot-manifest.json", {"files": snapshot(original)})

    root_choice = root_override or state.get("root")
    engine_choice = engine_override or state.get("engine")
    discovered = discover(source, case, task, root_choice, engine_choice)
    state.update({"root": discovered["root"], "engine": discovered["engine"]})
    write_json(state_path, state)
    write_json(output / "discovery.json", discovered)
    replace_owned_tree(source, output / "source", output, "source")

    logs = _next_logs(output)
    build = build_document(source, discovered["root"], work, logs, discovered["engine"], max_runs=max_runs, source_date_epoch=source_date_epoch)
    pdf_path = Path(build["pdf"]) if build.get("pdf") else None
    render = render_pdf(pdf_path, output, Path(discovered["root"]).stem)
    qa = validate_sources(source, discovered["root"], case, build, original)
    write_json(output / "qa_report.json", qa)
    changes = change_records(original, source, output / "changes")
    notes = load_change_notes(work)
    noted_paths = {note["path"] for note in notes}
    for change in changes:
        if change["path"] in noted_paths:
            change["semantic_note_required"] = False
            change["notes"] = [note for note in notes if note["path"] == change["path"]]
    write_json(output / "changes" / "change-records.json", changes)

    uncertainty = list(build.get("limitations", [])) + list(render.get("limitations", []))
    uncertainty.append(qa["checks"]["semantic_limits"])
    if qa["error_count"]:
        uncertainty.append(f"Deterministic QA reports {qa['error_count']} unresolved error(s); see qa_report.json.")
    if any(change["semantic_note_required"] for change in changes):
        uncertainty.append("Some edits lack change-notes.json provenance; inspect diffs and add path/reason/source notes for semantic changes.")
    if build.get("pdf") is None:
        uncertainty.append("No valid PDF was produced by this run; existing files were not substituted.")

    contract_artifacts = _contract_artifacts(case, output)
    if not contract_artifacts["all_present"]:
        qa["errors"].append({"category": "required_artifact_missing", "details": contract_artifacts["required_artifacts"]})
        qa["error_count"] = len(qa["errors"])
        write_json(output / "qa_report.json", qa)
    if build["status"] == "failed":
        status = "failed"
    elif build["status"] == "partial" or qa["error_count"] or not contract_artifacts["all_present"]:
        status = "partial"
    else:
        status = "success"

    root_output = Path("source") / discovered["root"]
    artifacts = [{"path": root_output.as_posix(), "kind": "editable_tex_root", "sha256": sha256_file(output / root_output)}]
    for kind, key in (("pdf_preview", "pdf"), ("png_preview", "png")):
        if render.get(key):
            artifacts.append({"path": render[key], "kind": kind, "sha256": render[key + "_sha256"]})
    result = _result_base(case)
    result.update({
        "status": status,
        "sources": input_sources(input_dir),
        "uncertainty": uncertainty,
        "change_records": changes,
        "artifacts": artifacts,
        "editable_source": "source",
        "source_snapshot": "source_snapshot",
        "main_tex": root_output.as_posix(),
        "pdf": render.get("pdf"), "preview": render.get("png"),
        "build": {"status": build["status"], "engine": build["engine"], "rounds": len(build["rounds"]), "converged": build["converged"], "report": f"logs/{logs.name}/build-report.json", "pdf_sha256": build.get("pdf_sha256"), "environment": build["environment"], "rebuild": build.get("rebuild")},
        "qa": qa,
        "discovery": discovered,
        "render": render,
        "contract_compliance": {
            "original_fields": sorted(case.get("output_contract", {})) if isinstance(case.get("output_contract", {}), dict) else [],
            "all_original_fields_present": all(key in result for key in case.get("output_contract", {})) if isinstance(case.get("output_contract", {}), dict) else True,
            **contract_artifacts,
        },
        "change_notes_file_used": bool(notes),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "official_test": False,
    })
    write_json(output / "result.json", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("/input"))
    parser.add_argument("--work", type=Path, default=Path("/app/work"))
    parser.add_argument("--output", type=Path, default=Path("/app/output"))
    parser.add_argument("--resume", action="store_true", help="Build existing work/source edits without recopying /input")
    parser.add_argument("--root", help="Project-relative root .tex; overrides detection")
    parser.add_argument("--engine", choices=["pdflatex", "xelatex", "lualatex"])
    parser.add_argument("--max-runs", type=int, default=6)
    parser.add_argument("--source-date-epoch", help="Optional fixed epoch for byte-reproducible TeX timestamps")
    args = parser.parse_args()
    try:
        result = run(args.input, args.work, args.output, args.resume, args.root, args.engine, args.max_runs, args.source_date_epoch)
    except Exception as exc:
        try:
            _write_failure(args.input, args.output, exc)
        except Exception as write_exc:
            print(f"ERROR failed to write result.json: {write_exc}", file=sys.stderr)
        print(f"ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "main_tex": result.get("main_tex"), "pdf": result.get("pdf"), "preview": result.get("preview"), "qa_errors": result["qa"]["error_count"], "result": "result.json"}, ensure_ascii=False))
    return 0 if result["status"] == "success" else 3 if result["status"] == "partial" else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Execute the bounded /input -> work -> output LaTeX runtime contract."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import time
from typing import Any

from build import build_document
from common import VERSION, InputError, assert_no_symlink_path, change_records, copy_tree, input_sources, load_case, load_change_notes, regular_file_within, replace_owned_tree, sha256_file, snapshot, write_json
from discover import discover
from qa import validate_sources
from render import render_pdf

MAX_CASE_SECONDS = 900.0


def _next_logs(output: Path) -> Path:
    number = 1
    while (output / "logs" / f"run_{number:03d}").exists():
        number += 1
    path = output / "logs" / f"run_{number:03d}"
    assert_no_symlink_path(path)
    path.mkdir(parents=True)
    return path


def _empty_render() -> dict[str, Any]:
    return {"pdf": None, "png": None, "pdf_sha256": None, "png_sha256": None, "status": "unavailable", "limitations": ["Rendering did not run; no PDF or PNG is claimed."]}


def _empty_qa() -> dict[str, Any]:
    return {"errors": [], "warnings": [], "checks": {"semantic_limits": "Source QA did not complete."}, "official_test": False, "error_count": 0, "warning_count": 0}


def _result_base(case: dict[str, Any]) -> dict[str, Any]:
    contract = case.get("output_contract", {})
    result = deepcopy(contract) if isinstance(contract, dict) else {}
    result.update({
        "case_id": case["case_id"], "skill_version": VERSION,
        "output_contract": deepcopy(contract), "status": "failed", "sources": [],
        "uncertainty": [], "change_records": [], "artifacts": [],
        "editable_source": None, "source_snapshot": None, "main_tex": None,
        "pdf": None, "preview": None,
        "build": {"status": "not_run", "engine": None, "rounds": 0, "converged": False, "report": None, "pdf_sha256": None},
        "qa": _empty_qa(), "discovery": None, "render": _empty_render(),
        "contract_compliance": {}, "change_notes_file_used": False,
        "official_test": False,
    })
    if case.get("synthetic") is True:
        result["synthetic"] = True
    return result


def _remove_current(path: Path) -> None:
    """Remove only a known current-output path without following symlinks."""
    assert_no_symlink_path(path.parent)
    if path.is_symlink():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


def _contract_artifacts(case: dict[str, Any], output: Path, writing_result: bool = True) -> dict[str, Any]:
    contract = case.get("output_contract", {})
    required = case.get("required_artifacts", [])
    if isinstance(contract, dict) and not required:
        required = contract.get("required_artifacts", [])
    if isinstance(required, str):
        required = [required]
    checks = []
    if isinstance(required, list):
        for value in required:
            relative = Path(str(value))
            lexical, present = regular_file_within(output, relative)
            del lexical
            deferred = writing_result and relative == Path("result.json") and not relative.is_absolute() and ".." not in relative.parts
            checks.append({
                "path": str(value), "present": bool(deferred or present),
                "verification": "written_with_this_result" if deferred else "regular_contained_file",
            })
    return {"required_artifacts": checks, "all_present": all(item["present"] for item in checks)}


def _write_failure(input_dir: Path, output: Path, exc: Exception) -> None:
    """Replace stale current QA/preview with a complete, honest failure result."""
    if output.is_symlink():
        raise InputError("Output directory itself may not be a symlink")
    output.mkdir(parents=True, exist_ok=True)
    try:
        case, _ = load_case(input_dir)
    except Exception:
        case = {"case_id": "unknown", "output_contract": {}}
    result = _result_base(case)
    error = {"type": type(exc).__name__, "message": str(exc)}
    qa = _empty_qa()
    qa["errors"] = [{"category": "runtime_or_input_failure", "message": str(exc), "error_type": type(exc).__name__}]
    qa["error_count"] = 1
    result.update({
        "uncertainty": [f"{type(exc).__name__}: {exc}", "No current build or preview is claimed; historical logs, if any, are retained."],
        "error": error, "qa": qa,
        "discovery": {"status": "failed", "error": error},
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    })
    try:
        result["sources"] = input_sources(input_dir)
    except Exception as source_exc:
        result["uncertainty"].append(f"Input hashing failed: {source_exc}")
    for name in ("preview", "qa_report.json", "render-report.json", "discovery.json", "changes/change-records.json"):
        try:
            _remove_current(output / name)
        except InputError as cleanup_exc:
            result["uncertainty"].append(f"Refused unsafe stale-output cleanup for {name}: {cleanup_exc}")
    write_json(output / "qa_report.json", qa)
    write_json(output / "render-report.json", result["render"])
    write_json(output / "discovery.json", result["discovery"])
    result["contract_compliance"] = {
        "original_fields": sorted(case.get("output_contract", {})) if isinstance(case.get("output_contract", {}), dict) else [],
        "all_original_fields_present": all(key in result for key in case.get("output_contract", {})) if isinstance(case.get("output_contract", {}), dict) else True,
        **_contract_artifacts(case, output),
    }
    write_json(output / "result.json", result)


def run(input_dir: Path, work: Path, output: Path, resume: bool, root_override: str | None, engine_override: str | None, max_runs: int, source_date_epoch: str | None, case_timeout: float = MAX_CASE_SECONDS, pass_timeout: float = 120) -> dict[str, Any]:
    started = time.monotonic()
    if not 0 < case_timeout <= MAX_CASE_SECONDS:
        raise InputError(f"case_timeout must be in (0, {MAX_CASE_SECONDS:g}] seconds")
    if pass_timeout <= 0:
        raise InputError("pass_timeout must be positive")
    final_deadline = started + case_timeout
    finalization_reserve = min(20.0, max(1.0, case_timeout * 0.1))
    build_deadline = final_deadline - finalization_reserve
    render_deadline = final_deadline - min(2.0, finalization_reserve / 4)

    case, task = load_case(input_dir)
    if output.is_symlink():
        raise InputError("Output directory itself may not be a symlink")
    input_dir, work, output = input_dir.resolve(), work.resolve(), output.resolve()
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    state_path = work / "runtime-state.json"
    source = work / "source"
    original = work / "original"
    current_input_manifest = snapshot(input_dir)

    if resume:
        if not state_path.is_file() or not source.is_dir() or not original.is_dir():
            raise InputError("--resume requires a prior initialized work directory; no input was recopied")
        state = json.loads(state_path.read_text(encoding="utf-8"))
        expected_manifest = state.get("input_manifest")
        if not isinstance(expected_manifest, list):
            raise InputError("Stored state has no input manifest; refusing unverifiable resume")
        drift = []
        if state.get("case_id") != case["case_id"]:
            drift.append("case_id")
        if state.get("case_sha256") != sha256_file(input_dir / "case.json"):
            drift.append("case.json")
        if state.get("task_sha256") != sha256_file(input_dir / "task.md"):
            drift.append("task.md")
        if expected_manifest != current_input_manifest:
            drift.append("input files/metadata")
        if drift:
            raise InputError("Resume input drift detected (" + ", ".join(drift) + "); use a fresh work/output run so sources match bytes actually built")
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
                copy_tree(item, source / item.name)
            else:
                shutil.copyfile(item, source / item.name)
        copy_tree(source, original)
        provenance = output / "provenance"
        assert_no_symlink_path(provenance)
        provenance.mkdir(exist_ok=True)
        shutil.copyfile(input_dir / "case.json", provenance / "case.json")
        shutil.copyfile(input_dir / "task.md", provenance / "task.md")
        replace_owned_tree(original, output / "source_snapshot", output, "source_snapshot")
        state = {
            "version": 2, "skill_version": VERSION, "case_id": case["case_id"],
            "case_sha256": sha256_file(input_dir / "case.json"),
            "task_sha256": sha256_file(input_dir / "task.md"),
            "input_manifest": current_input_manifest,
            "root": root_override, "engine": engine_override,
        }
        write_json(state_path, state)
        write_json(output / "source-snapshot-manifest.json", {"files": snapshot(original)})

    root_choice = root_override or state.get("root")
    engine_choice = engine_override or state.get("engine")
    discovered = discover(source, case, task, root_choice, engine_choice)
    state.update({"root": discovered["root"], "engine": discovered["engine"], "skill_version": VERSION})
    write_json(state_path, state)
    write_json(output / "discovery.json", discovered)
    replace_owned_tree(source, output / "source", output, "source")

    logs = _next_logs(output)
    build = build_document(source, discovered["root"], work, logs, discovered["engine"], max_runs=max_runs, timeout=pass_timeout, source_date_epoch=source_date_epoch, deadline=build_deadline)
    pdf_path = Path(build["pdf"]) if build["status"] != "failed" and build.get("pdf") else None
    render = render_pdf(pdf_path, output, Path(discovered["root"]).stem, deadline=render_deadline)
    qa = validate_sources(source, discovered["root"], case, build, original)
    if build.get("pdf") and not render.get("pdf"):
        qa["errors"].append({"category": "render_pdf_unavailable", "message": "The engine produced a candidate PDF, but final validation/render did not approve it; no PDF is claimed.", "render_status": render.get("status")})
        qa["error_count"] = len(qa["errors"])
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
    if not render.get("pdf"):
        uncertainty.append("No validated PDF is published by this run; existing files were not substituted.")

    contract_artifacts = _contract_artifacts(case, output)
    if not contract_artifacts["all_present"]:
        qa["errors"].append({"category": "required_artifact_missing", "details": contract_artifacts["required_artifacts"]})
        qa["error_count"] = len(qa["errors"])
        write_json(output / "qa_report.json", qa)
    if build["status"] == "failed" or render.get("status") == "invalid":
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
        "build": {"status": build["status"], "engine": build["engine"], "rounds": len(build["rounds"]), "converged": build["converged"], "report": f"logs/{logs.name}/build-report.json", "pdf_sha256": build.get("pdf_sha256"), "environment": build["environment"], "rebuild": build.get("rebuild"), "case_timeout_seconds": case_timeout, "finalization_reserve_seconds": finalization_reserve},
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
    # A required result.json is verified only as this newly written regular file,
    # never as a stale file left by an earlier run.
    _, result_file_valid = regular_file_within(output, "result.json")
    if not result_file_valid:
        raise InputError("Newly written result.json failed regular-file verification")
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
    parser.add_argument("--case-timeout", type=float, default=MAX_CASE_SECONDS, help="Monotonic whole-case budget, at most 900 seconds")
    parser.add_argument("--pass-timeout", type=float, default=120, help="Per-process cap, further limited by remaining case time")
    args = parser.parse_args()
    try:
        result = run(args.input, args.work, args.output, args.resume, args.root, args.engine, args.max_runs, args.source_date_epoch, args.case_timeout, args.pass_timeout)
    except Exception as exc:
        try:
            _write_failure(args.input, args.output, exc)
        except Exception as write_exc:
            print(f"ERROR failed to write result.json: {write_exc}", file=sys.stderr)
        print(f"ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"case_id": result["case_id"], "skill_version": result["skill_version"], "status": result["status"], "main_tex": result.get("main_tex"), "pdf": result.get("pdf"), "preview": result.get("preview"), "qa_errors": result["qa"]["error_count"], "result": "result.json"}, ensure_ascii=False))
    return 0 if result["status"] == "success" else 3 if result["status"] == "partial" else 1


if __name__ == "__main__":
    raise SystemExit(main())

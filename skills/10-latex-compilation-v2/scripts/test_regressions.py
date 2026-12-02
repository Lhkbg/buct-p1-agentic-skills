#!/usr/bin/env python3
"""Independent standard-library regressions for the seventeen v2 audit areas."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import traceback
from typing import Any, Callable
from unittest import mock

import build
import run_case
from common import VERSION, InputError, change_records, load_change_notes, regular_file_within, sha256_file, write_json
from discover import discover
from parse_log import parse_bibliography_log, parse_log
from qa import validate_sources
from render import render_pdf


class SkipRegression(Exception):
    pass


CaseFunction = Callable[[Path], dict[str, Any] | None]
CASES: list[tuple[str, str, CaseFunction]] = []


def regression(area: int, name: str) -> Callable[[CaseFunction], CaseFunction]:
    def decorate(function: CaseFunction) -> CaseFunction:
        CASES.append((area, name, function))
        return function
    return decorate


def fixture_input(base: Path, tex: str | None = None, required: list[str] | None = None) -> Path:
    source = base / "input"
    project = source / "project"
    project.mkdir(parents=True)
    (project / "main.tex").write_text(tex or "\\documentclass{article}\n\\title{Fixture}\n\\author{Author}\n\\begin{document}\nFixture.\n\\end{document}\n", encoding="utf-8")
    case = {
        "case_id": "synthetic-regression", "synthetic": True,
        "main_tex": "project/main.tex", "engine": "pdflatex",
        "output_contract": {"manuscript": "editable source", "required_artifacts": required or []},
    }
    (source / "case.json").write_text(json.dumps(case), encoding="utf-8")
    (source / "task.md").write_text("Synthetic regression fixture; not an official test.\n", encoding="utf-8")
    return source


def fake_build(status: str = "failed", pdf: str | None = None) -> dict[str, Any]:
    return {
        "skill_version": VERSION, "root": "project/main.tex", "engine": "pdflatex",
        "status": status, "converged": status == "success", "rounds": [],
        "bibliography_runs": [], "bibliography_diagnostics": [], "diagnostics": [],
        "root_causes": [], "unresolved_references": [], "unresolved_citations": [],
        "overfull_boxes": [], "limitations": ["Mocked build probe; no real compilation claimed."],
        "environment": {"shell_escape": False}, "rebuild": {},
        "pdf": pdf, "pdf_sha256": sha256_file(Path(pdf)) if pdf and Path(pdf).is_file() else None,
    }


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


@regression(1, "later_failed_pass_cannot_reuse_earlier_pdf")
def stale_pdf_between_passes(base: Path) -> None:
    source = fixture_input(base) / "project"
    calls = 0

    def fake_run(argv: list[str], cwd: Path, env: dict[str, str], timeout: float, deadline: float | None = None) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        output = Path(next(arg.split("=", 1)[1] for arg in argv if arg.startswith("-output-directory=")))
        if calls == 1:
            (output / "main.pdf").write_bytes(b"%PDF-earlier-pass")
            (output / "main.log").write_text("First pass synthetic log\n", encoding="utf-8")
            code = 0
        else:
            # Deliberately create no PDF: the old implementation retained pass 1.
            (output / "main.log").write_text("./main.tex:9: Undefined control sequence.\n", encoding="utf-8")
            code = 1
        return {"argv": argv, "returncode": code, "stdout": "", "stderr": "", "timeout": False, "timeout_seconds": timeout, "duration_seconds": 0.0}

    with mock.patch.object(build.shutil, "which", return_value="/mock/pdflatex"), mock.patch.object(build, "tool_version", return_value="mock"), mock.patch.object(build, "_run", side_effect=fake_run):
        report = build.build_document(source, "main.tex", base / "work", base / "logs", max_runs=2)
    assert calls == 2 and report["status"] == "failed"
    assert report["pdf"] is None and report["pdf_sha256"] is None
    assert not (base / "work/build/main.pdf").exists()
    assert not (base / "logs/main.pdf").exists()
    assert any("final build failed" in item for item in report["limitations"])


@regression(1, "run_case_never_publishes_pdf_or_png_for_failed_build")
def failed_run_clears_previews(base: Path) -> None:
    input_dir = fixture_input(base)
    output = base / "output"
    (output / "preview").mkdir(parents=True)
    (output / "preview/old.pdf").write_bytes(b"%PDF-stale")
    (output / "preview/page-1.png").write_bytes(b"\x89PNG\r\n\x1a\nstale")
    stale_pdf = base / "stale.pdf"
    stale_pdf.write_bytes(b"%PDF-stale")
    with mock.patch.object(run_case, "build_document", return_value=fake_build("failed", str(stale_pdf))):
        result = run_case.run(input_dir, base / "work", output, False, None, None, 2, None)
    assert result["status"] == "failed" and result["pdf"] is None and result["preview"] is None
    assert not (output / "preview/old.pdf").exists() and not (output / "preview/page-1.png").exists()
    assert not list((output / "preview").glob("*.pdf"))


@regression(2, "early_resume_failure_replaces_stale_qa_and_has_complete_schema")
def early_failure_schema(base: Path) -> None:
    input_dir = fixture_input(base)
    output = base / "output"
    (output / "preview").mkdir(parents=True)
    (output / "preview/stale.pdf").write_bytes(b"%PDF-stale")
    write_json(output / "qa_report.json", {"errors": [], "error_count": 0, "official_test": False})
    script = Path(__file__).resolve().parent / "run_case.py"
    proc = subprocess.run([sys.executable, str(script), "--input", str(input_dir), "--work", str(base / "missing-work"), "--output", str(output), "--resume"], capture_output=True, text=True, timeout=20, check=False)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    result = load(output / "result.json")
    required = {"case_id", "skill_version", "output_contract", "status", "sources", "uncertainty", "change_records", "artifacts", "editable_source", "main_tex", "pdf", "preview", "build", "qa", "discovery", "render", "contract_compliance", "official_test"}
    assert required <= set(result) and result["status"] == "failed"
    assert result["skill_version"] == VERSION and result["pdf"] is None and result["preview"] is None
    assert result["build"]["status"] == "not_run" and result["qa"]["error_count"] == 1
    assert load(output / "qa_report.json")["error_count"] == 1
    assert not (output / "preview/stale.pdf").exists()


@regression(3, "timeout_bytes_decode_and_structured_build_report")
def timeout_bytes_and_report(base: Path) -> None:
    source = fixture_input(base) / "project"
    expired = subprocess.TimeoutExpired(["pdflatex"], 0.1, output=b"partial stdout\n", stderr=b"partial stderr\n")
    with mock.patch.object(build.subprocess, "run", side_effect=expired):
        outcome = build._run(["pdflatex"], source, {}, 1)
    assert outcome["timeout"] and isinstance(outcome["stdout"], str) and "partial stdout" in outcome["stdout"]
    assert isinstance(outcome["stderr"], str) and "partial stderr" in outcome["stderr"]
    with mock.patch.object(build.shutil, "which", return_value="/mock/pdflatex"), mock.patch.object(build, "tool_version", return_value="mock"), mock.patch.object(build.subprocess, "run", side_effect=expired):
        report = build.build_document(source, "main.tex", base / "work", base / "logs", max_runs=1)
    stored = load(base / "logs/build-report.json")
    assert report["status"] == "failed" and stored["tool_error"]["category"] == "timeout"
    assert stored["rounds"][0]["timed_out"] and "partial stdout" in (base / "logs/pass-01.console.log").read_text(encoding="utf-8")


@regression(3, "one_short_real_tex_timeout_when_available")
def short_real_timeout(base: Path) -> dict[str, Any]:
    if not shutil.which("pdflatex"):
        raise SkipRegression("pdflatex is not installed; mocked timeout and missing-compiler tests remain explicit")
    source = base / "source"
    source.mkdir()
    (source / "main.tex").write_text("\\documentclass{article}\n\\begin{document}\n\\loop\\iftrue\\repeat\n\\end{document}\n", encoding="utf-8")
    report = build.build_document(source, "main.tex", base / "work", base / "logs", max_runs=1, timeout=0.35)
    assert report["status"] == "failed" and report.get("tool_error", {}).get("category") == "timeout", report
    assert report["rounds"][0]["timed_out"] and report["pdf"] is None
    return {"real_tex_timeout": True, "duration_seconds": report["rounds"][0]["duration_seconds"]}


@regression(4, "remaining_time_caps_subprocess_and_expired_deadline_skips_exec")
def remaining_time_cap(base: Path) -> None:
    source = fixture_input(base) / "project"
    with mock.patch.object(build.subprocess, "run") as proc:
        outcome = build._run(["never-run"], source, {}, 100, deadline=time.monotonic() - 1)
    assert outcome["returncode"] == 124 and outcome["timeout"] and not proc.called
    observed: list[float] = []

    def immediate(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        observed.append(kwargs["timeout"])
        return subprocess.CompletedProcess(argv, 1, "", "synthetic failure")

    with mock.patch.object(build.shutil, "which", return_value="/mock/pdflatex"), mock.patch.object(build, "tool_version", return_value="mock"), mock.patch.object(build.subprocess, "run", side_effect=immediate):
        report = build.build_document(source, "main.tex", base / "work", base / "logs", max_runs=1, timeout=120, deadline=time.monotonic() + 0.08)
    assert report["status"] == "failed" and len(observed) == 1
    assert 0 < observed[0] <= 0.08


@regression(4, "run_case_uses_monotonic_deadline_and_finalization_reserve")
def case_deadline_reserve(base: Path) -> None:
    input_dir = fixture_input(base)
    captured: dict[str, float] = {}

    def capture_build(*args: Any, **kwargs: Any) -> dict[str, Any]:
        captured["build_deadline"] = kwargs["deadline"]
        captured["pass_timeout"] = kwargs["timeout"]
        return fake_build("failed")

    def capture_render(*args: Any, **kwargs: Any) -> dict[str, Any]:
        captured["render_deadline"] = kwargs["deadline"]
        return run_case._empty_render()

    before = time.monotonic()
    with mock.patch.object(run_case, "build_document", side_effect=capture_build), mock.patch.object(run_case, "render_pdf", side_effect=capture_render):
        result = run_case.run(input_dir, base / "work", base / "output", False, None, None, 2, None, case_timeout=2, pass_timeout=100)
    after = time.monotonic()
    assert captured["pass_timeout"] == 100
    assert before + 0.5 <= captured["build_deadline"] <= after + 1.0
    assert captured["build_deadline"] < captured["render_deadline"] <= after + 2.0
    assert result["build"]["finalization_reserve_seconds"] == 1.0


@regression(5, "direct_undefined_control_and_existing_nested_path_resolution")
def direct_log_and_paths(base: Path) -> None:
    source = base / "source"
    (source / "project/sections").mkdir(parents=True)
    (source / "project/main.tex").write_text("root\n", encoding="utf-8")
    (source / "project/sections/results.tex").write_text("section\n", encoding="utf-8")
    log = base / "sample.log"
    log.write_text("./main.tex:5: Undefined control sequence.\n./sections/results.tex:8: Undefined control sequence.\n./absent.tex:9: Undefined control sequence.\n", encoding="utf-8")
    # Direct paths are resolved from the root cwd; main.tex exists there.
    report = parse_log(log, Path("project/main.tex"), source)
    direct = [d for d in report["diagnostics"] if d["category"] == "undefined_control_sequence"]
    assert len(direct) == 3 and all(d["severity"] == "error" for d in direct)
    assert direct[0]["file"] == "project/main.tex" and direct[0]["line"] == 5
    assert direct[1]["file"] == "project/sections/results.tex"
    assert direct[2]["file"] == "./absent.tex"


@regression(6, "biber_straight_quote_and_biblatex_citation_commands")
def biber_and_biblatex(base: Path) -> None:
    source = fixture_input(base) / "project"
    main = source / "main.tex"
    main.write_text("\\documentclass{article}\n\\usepackage{biblatex}\n\\addbibresource{refs.bib}\n\\begin{document}\n\\autocite{a}\\parencite[see][2]{b}\\textcite{c}\\nocite{d}\n\\end{document}\n", encoding="utf-8")
    (source / "refs.bib").write_text("@article{a,author={A}}\n@article{b,author={B}}\n@article{c,author={C}}\n", encoding="utf-8")
    log = base / "biber-quote.log"
    log.write_text("LaTeX Warning: Citation 'missingKey' on page 1 undefined on input line 7.\n", encoding="utf-8")
    parsed = parse_log(log, Path("main.tex"), source)
    assert parsed["unresolved_citations"][0]["line"] == 7
    qa = validate_sources(source, "main.tex", {"case_id": "x", "output_contract": {}}, parsed)
    missing = {e.get("citation") for e in qa["errors"] if e["category"] == "undefined_citation_static"}
    assert missing == {"d"}, missing


@regression(6, "bibtex_biber_warnings_and_errors_reach_qa")
def bibliography_log_qa(base: Path) -> None:
    source = fixture_input(base) / "project"
    diagnostics = parse_bibliography_log("Warning--empty author in fixture\nERROR - BibTeX subsystem: citation 'lost' undefined\n", "biber")
    assert {d["severity"] for d in diagnostics} == {"warning", "error"}
    qa = validate_sources(source, "main.tex", {"case_id": "x", "output_contract": {}}, {"diagnostics": [], "bibliography_diagnostics": diagnostics})
    assert any(w["category"] == "bibliography_warning" for w in qa["warnings"])
    assert any(e["category"] == "undefined_citation" for e in qa["errors"])


@regression(7, "final_log_duplicate_label_is_qa_error")
def duplicate_label_promoted(base: Path) -> None:
    source = fixture_input(base) / "project"
    diagnostic = {"category": "duplicate_label", "severity": "warning", "message": "Label 'eq:x' multiply defined", "file": "main.tex", "line": 8, "evidence": "macro-created duplicate"}
    qa = validate_sources(source, "main.tex", {"case_id": "x", "output_contract": {}}, {"diagnostics": [diagnostic]})
    assert any(e["category"] == "log_duplicate_label" for e in qa["errors"])


@regression(8, "resume_rejects_case_task_and_input_drift")
def resume_drift(base: Path) -> None:
    input_dir = fixture_input(base)
    work, output = base / "work", base / "output"
    with mock.patch.object(run_case, "build_document", return_value=fake_build("failed")):
        run_case.run(input_dir, work, output, False, None, None, 2, None)
        task = input_dir / "task.md"
        original_task = task.read_bytes()
        task.write_bytes(original_task + b"drift\n")
        try:
            run_case.run(input_dir, work, output, True, None, None, 2, None)
            raise AssertionError("task drift was accepted")
        except InputError as exc:
            assert "drift" in str(exc)
        task.write_bytes(original_task)
        case_path = input_dir / "case.json"
        original_case = case_path.read_bytes()
        changed = load(case_path)
        changed["output_contract"]["manuscript"] = "drifted"
        case_path.write_text(json.dumps(changed), encoding="utf-8")
        try:
            run_case.run(input_dir, work, output, True, None, None, 2, None)
            raise AssertionError("case drift was accepted")
        except InputError as exc:
            assert "drift" in str(exc)
        case_path.write_bytes(original_case)
        (input_dir / "new-resource.txt").write_text("drift", encoding="utf-8")
        try:
            run_case.run(input_dir, work, output, True, None, None, 2, None)
            raise AssertionError("input manifest drift was accepted")
        except InputError as exc:
            assert "drift" in str(exc)


@regression(9, "output_and_required_artifact_symlinks_are_not_valid")
def output_symlink_escape(base: Path) -> None:
    output = base / "output"
    output.mkdir()
    outside = base / "outside.txt"
    outside.write_text("do not modify", encoding="utf-8")
    (output / "escape.txt").symlink_to(outside)
    _, valid = regular_file_within(output, "escape.txt")
    assert not valid
    contract = run_case._contract_artifacts({"output_contract": {"required_artifacts": ["escape.txt"]}}, output)
    assert not contract["all_present"] and not contract["required_artifacts"][0]["present"]
    try:
        write_json(output / "escape.txt", {"bad": True})
        raise AssertionError("symlink write was accepted")
    except InputError:
        pass
    assert outside.read_text(encoding="utf-8") == "do not modify"
    original, current = base / "original", base / "current"
    original.mkdir()
    current.mkdir()
    (original / "main.tex").write_text("old\n", encoding="utf-8")
    (current / "main.tex").write_text("new\n", encoding="utf-8")
    external_changes = base / "external-changes"
    external_changes.mkdir()
    (output / "changes").symlink_to(external_changes, target_is_directory=True)
    try:
        change_records(original, current, output / "changes")
        raise AssertionError("symlinked changes directory was accepted")
    except InputError:
        pass
    assert list(external_changes.iterdir()) == []


@regression(10, "required_result_json_is_deferred_to_current_write_not_stale_file")
def self_required_artifact(base: Path) -> None:
    input_dir = fixture_input(base, required=["result.json"])
    output = base / "output"
    case, _ = __import__("common").load_case(input_dir)
    pending = run_case._contract_artifacts(case, output)
    assert pending["all_present"] and pending["required_artifacts"][0]["verification"] == "written_with_this_result"
    with mock.patch.object(run_case, "build_document", return_value=fake_build("success")), mock.patch.object(run_case, "render_pdf", return_value=run_case._empty_render()):
        result = run_case.run(input_dir, base / "work", output, False, None, None, 2, None)
    assert result["status"] == "success", result["uncertainty"]
    assert result["contract_compliance"]["all_present"]
    assert (output / "result.json").is_file() and not (output / "result.json").is_symlink()


@regression(11, "qa_input_resolution_matches_engine_cwd_not_source_root")
def input_engine_cwd(base: Path) -> None:
    source = base / "source"
    (source / "project").mkdir(parents=True)
    (source / "project/main.tex").write_text("\\documentclass{article}\n\\begin{document}\n\\input{shared}\n\\end{document}\n", encoding="utf-8")
    (source / "shared.tex").write_text("Wrong source-root fallback.\n", encoding="utf-8")
    qa = validate_sources(source, "project/main.tex", {"case_id": "x", "output_contract": {}}, {"diagnostics": []})
    assert any(e["category"] == "missing_input" for e in qa["errors"])
    assert qa["checks"]["reachable_tex_files"] == ["project/main.tex"]
    (source / "project/shared.tex").write_text("Correct engine-cwd input.\n", encoding="utf-8")
    qa = validate_sources(source, "project/main.tex", {"case_id": "x", "output_contract": {}}, {"diagnostics": []})
    assert not any(e["category"] == "missing_input" for e in qa["errors"])
    assert "project/shared.tex" in qa["checks"]["reachable_tex_files"]


@regression(12, "parenthesized_bibtex_entry_is_parsed")
def parenthesized_bib_entry(base: Path) -> None:
    source = fixture_input(base) / "project"
    (source / "main.tex").write_text("\\documentclass{article}\n\\begin{document}\n\\cite{paren}\n\\bibliographystyle{plain}\n\\bibliography{refs}\n\\end{document}\n", encoding="utf-8")
    (source / "refs.bib").write_text("@article(paren,\n author={Synthetic}\n)\n", encoding="utf-8")
    qa = validate_sources(source, "main.tex", {"case_id": "x", "output_contract": {}}, {"diagnostics": []})
    assert qa["checks"]["bib_entries"] == 1
    assert not any(e["category"] == "undefined_citation_static" for e in qa["errors"])


@regression(13, "stale_diffs_removed_and_flattening_collisions_prevented")
def diff_hygiene(base: Path) -> None:
    original, current, diffs = base / "original", base / "current", base / "changes"
    (original / "a").mkdir(parents=True)
    (current / "a").mkdir(parents=True)
    for root in (original, current):
        (root / "a/b.tex").write_text("old\n", encoding="utf-8")
        (root / "a__b.tex").write_text("old\n", encoding="utf-8")
    (current / "a/b.tex").write_text("new one\n", encoding="utf-8")
    (current / "a__b.tex").write_text("new two\n", encoding="utf-8")
    diffs.mkdir()
    (diffs / "stale.diff").write_text("stale", encoding="utf-8")
    records = change_records(original, current, diffs)
    paths = [record["diff"] for record in records]
    assert len(paths) == 2 and len(set(paths)) == 2 and all(path for path in paths)
    assert not (diffs / "stale.diff").exists()
    assert all((base / path).is_file() for path in paths)


@regression(13, "empty_or_unsafe_change_note_fields_rejected")
def change_note_validation(base: Path) -> None:
    for note in ({"path": "", "reason": "r", "source": "s"}, {"path": "main.tex", "reason": " ", "source": "s"}, {"path": "main.tex", "reason": "r", "source": ""}, {"path": "../main.tex", "reason": "r", "source": "s"}):
        write_json(base / "change-notes.json", [note])
        try:
            load_change_notes(base)
            raise AssertionError(f"invalid note accepted: {note}")
        except InputError:
            pass


@regression(14, "graphics_demo_placeholder_and_missing_literal_asset_are_honest")
def graphics_assets(base: Path) -> None:
    source = fixture_input(base) / "project"
    (source / "main.tex").write_text("\\documentclass{article}\n\\usepackage[demo]{graphicx}\n\\graphicspath{{figs/}}\n\\begin{document}\n\\includegraphics{missing}\n\\end{document}\n", encoding="utf-8")
    case = {"case_id": "x", "output_contract": {}}
    qa = validate_sources(source, "main.tex", case, {"diagnostics": []})
    assert any(e["category"] == "missing_graphics" for e in qa["errors"])
    assert any(w["category"] == "graphics_placeholder_mode" for w in qa["warnings"])
    (source / "figs").mkdir()
    (source / "figs/missing.png").write_text("Existence fixture only; not bundled or rendered.", encoding="utf-8")
    qa = validate_sources(source, "main.tex", case, {"diagnostics": []})
    assert not any(e["category"] == "missing_graphics" for e in qa["errors"])
    assert qa["checks"]["graphics_resources"][0]["resolved"] == "figs/missing.png"
    assert qa["checks"]["graphics_resources"][0]["placeholder_mode"] is True


@regression(15, "effective_last_template_definition_and_conflicts")
def template_effective_definition(base: Path) -> None:
    source = fixture_input(base) / "project"
    main = source / "main.tex"
    case = {"case_id": "x", "output_contract": {}, "template_required_fields": ["title"]}
    main.write_text("\\title{Good}\n\\title{}\n", encoding="utf-8")
    qa = validate_sources(source, "main.tex", case, {"diagnostics": []})
    assert any(e["category"] == "template_required_field" for e in qa["errors"])
    assert qa["checks"]["template_required_fields"][0]["effective_definition"] == 2
    main.write_text("\\title{First}\n\\title{Second}\n", encoding="utf-8")
    qa = validate_sources(source, "main.tex", case, {"diagnostics": []})
    assert any(e["category"] == "template_field_conflict" for e in qa["errors"])
    main.write_text("\\title{TODO}\n\\title{Final}\n", encoding="utf-8")
    qa = validate_sources(source, "main.tex", case, {"diagnostics": []})
    assert not any(e["category"] == "template_required_field" for e in qa["errors"])
    assert any(w["category"] == "template_field_overridden" for w in qa["warnings"])


@regression(16, "signature_only_fake_pdf_rejected_by_pdfinfo")
def fake_pdf_pdfinfo(base: Path) -> None:
    if not shutil.which("pdfinfo"):
        raise SkipRegression("pdfinfo unavailable; renderer-proof regression still runs")
    fake = base / "fake.pdf"
    fake.write_bytes(b"%PDF-1.4\nthis is not a PDF\n")
    report = render_pdf(fake, base / "output", "fake")
    assert report["status"] == "invalid" and report["pdf"] is None and report["png"] is None
    assert not (base / "output/preview/fake.pdf").exists()


@regression(16, "renderer_failure_without_pdfinfo_cannot_leave_pdf_claim")
def fake_pdf_renderer(base: Path) -> None:
    fake = base / "fake.pdf"
    fake.write_bytes(b"%PDF-1.4\nsignature only\n")
    with mock.patch("render.shutil.which", side_effect=lambda tool: None if tool == "pdfinfo" else "/mock/pdftoppm"), mock.patch("render._invoke", return_value={"returncode": 1, "stdout": "", "stderr": "Syntax Error: invalid", "timed_out": False}):
        report = render_pdf(fake, base / "output", "fake")
    assert report["status"] == "invalid" and report["pdf"] is None and report["png"] is None
    assert not (base / "output/preview/fake.pdf").exists()


@regression(17, "automatic_discovery_includes_uppercase_tex")
def uppercase_tex_discovery(base: Path) -> None:
    source = base / "source"
    source.mkdir()
    (source / "MAIN.TEX").write_text("\\documentclass{article}\n\\begin{document}\nUppercase suffix.\n\\end{document}\n", encoding="utf-8")
    report = discover(source, {"case_id": "x", "output_contract": {}}, "Compile MAIN.TEX")
    assert report["root"] == "MAIN.TEX" and report["tex_files"] == ["MAIN.TEX"]


@regression(17, "version_and_public_url_metadata")
def version_metadata(base: Path) -> None:
    del base
    bundle = Path(__file__).resolve().parent.parent
    assert VERSION == "2.0.0"
    assert (bundle / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()[0].strip() == "https://github.com/Lhkbg/buct-p1-agentic-skills/tree/main/skills/10-latex-compilation-v2"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("/tmp/latex-build-qa-v2-regressions.json"), help="JSON summary path (outside the submission)")
    args = parser.parse_args()
    tests: list[dict[str, Any]] = []
    passed = failed = skipped = 0
    with tempfile.TemporaryDirectory(prefix="latex-v2-regressions-", dir="/tmp") as temporary:
        root = Path(temporary)
        for index, (area, name, function) in enumerate(CASES, 1):
            fixture = root / f"{index:02d}-{name}"
            fixture.mkdir()
            started = time.monotonic()
            record: dict[str, Any] = {"area": area, "name": name}
            try:
                details = function(fixture)
                record["status"] = "pass"
                if details:
                    record["details"] = details
                passed += 1
            except SkipRegression as exc:
                record.update({"status": "skipped", "reason": str(exc)})
                skipped += 1
            except Exception as exc:
                record.update({"status": "fail", "error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc(limit=8)})
                failed += 1
            record["duration_seconds"] = round(time.monotonic() - started, 6)
            tests.append(record)
    summary = {
        "synthetic": True, "official_test": False,
        "status": "pass" if failed == 0 else "fail",
        "total": len(tests), "passed": passed, "failed": failed, "skipped": skipped,
        "skill_version": VERSION,
        "tools": {tool: shutil.which(tool) for tool in ("pdflatex", "bibtex", "biber", "pdfinfo", "pdftoppm")},
        "tests": tests,
        "notes": ["All fixtures are synthetic and isolated beneath /tmp.", "No official score, official case, prepared answer, network install, Makefile, rc file, or shell escape is used.", "Skipped real-tool probes are explicit and do not hide any failed assertion."],
    }
    write_json(args.output, summary)
    print(json.dumps({key: summary[key] for key in ("synthetic", "official_test", "status", "total", "passed", "failed", "skipped")}, ensure_ascii=False))
    for test in tests:
        if test["status"] == "fail":
            print(f"FAIL area {test['area']} {test['name']}: {test['error']}", file=sys.stderr)
        elif test["status"] == "skipped":
            print(f"SKIP area {test['area']} {test['name']}: {test['reason']}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

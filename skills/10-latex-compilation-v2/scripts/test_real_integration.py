#!/usr/bin/env python3
"""Real end-to-end TeX integration tests with isolated synthetic fixtures."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import traceback
from typing import Any, Callable


SCRIPTS = Path(__file__).resolve().parent
BUNDLE = SCRIPTS.parent
RUN_CASE = SCRIPTS / "run_case.py"
CaseFunction = Callable[[Path], dict[str, Any]]
CASES: list[tuple[str, tuple[str, ...], CaseFunction]] = []


class SkipRealTest(Exception):
    """A whole test is skipped because one of its real tools is absent."""


def integration(name: str, *tools: str) -> Callable[[CaseFunction], CaseFunction]:
    def decorate(function: CaseFunction) -> CaseFunction:
        CASES.append((name, tools, function))
        return function
    return decorate


def load(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(value, dict), f"Expected a JSON object in {path.name}"
    return value


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fixture(base: Path, tex: str, *, root: str = "main.tex", files: dict[str, str] | None = None,
            required: list[str] | None = None, automatic_root: bool = False) -> Path:
    """Create only small, self-authored UTF-8 text fixtures beneath one test directory."""
    input_dir = base / "input"
    project = input_dir / "project"
    project.mkdir(parents=True)
    (project / root).write_text(tex, encoding="utf-8")
    for name, text in (files or {}).items():
        path = project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    case: dict[str, Any] = {
        "case_id": "synthetic-real-integration",
        "synthetic": True,
        "engine": "pdflatex",
        "output_contract": {"manuscript": "editable source"},
    }
    if not automatic_root:
        case["main_tex"] = f"project/{root}"
    if required is not None:
        case["required_artifacts"] = required
    (input_dir / "case.json").write_text(json.dumps(case), encoding="utf-8")
    (input_dir / "task.md").write_text(
        f"Compile project/{root}. This is a self-authored synthetic integration fixture, not an official test.\n",
        encoding="utf-8",
    )
    return input_dir


def invoke(input_dir: Path, work: Path, output: Path, *, resume: bool = False) -> subprocess.CompletedProcess[str]:
    argv = [
        sys.executable, str(RUN_CASE), "--input", str(input_dir), "--work", str(work),
        "--output", str(output), "--source-date-epoch", "946684800",
        "--case-timeout", "120", "--pass-timeout", "40",
    ]
    if resume:
        argv.append("--resume")
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(argv, capture_output=True, text=True, timeout=150, check=False, env=env)


def build_report(output: Path, run: int = 1) -> dict[str, Any]:
    return load(output / "logs" / f"run_{run:03d}" / "build-report.json")


def assert_process(proc: subprocess.CompletedProcess[str], expected: int) -> None:
    assert proc.returncode == expected, (
        f"run_case returned {proc.returncode}, expected {expected}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    )


def assert_published_pdf_png(result: dict[str, Any], output: Path) -> dict[str, str]:
    """These assertions are used only by tests requiring pdfinfo and pdftoppm."""
    assert result["render"]["status"] == "pdf_and_png", result["render"]
    assert result["render"]["pdfinfo_valid"] is True
    assert result["pdf"] and result["preview"]
    pdf = output / result["pdf"]
    png = output / result["preview"]
    assert pdf.is_file() and pdf.read_bytes()[:5] == b"%PDF-"
    assert png.is_file() and png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert result["render"]["pdf_sha256"] == sha256(pdf)
    assert result["render"]["png_sha256"] == sha256(png)
    return {"pdf_sha256": sha256(pdf), "png_sha256": sha256(png)}


def assert_no_published_preview(result: dict[str, Any], output: Path) -> None:
    assert result["pdf"] is None and result["preview"] is None
    preview = output / "preview"
    if preview.exists():
        assert not list(preview.rglob("*.pdf")), "A stale or failed PDF remains published"
        assert not list(preview.rglob("*.png")), "A stale or failed PNG remains published"
    assert load(output / "render-report.json")["pdf"] is None


def valid_tex(body: str = "A clean synthetic document.") -> str:
    return "\\documentclass{article}\n\\begin{document}\n" + body + "\n\\end{document}\n"


@integration("direct_real_undefined_control_sequence_is_root_cause", "pdflatex")
def direct_undefined(base: Path) -> dict[str, Any]:
    tex = valid_tex("Before.\n\\DefinitelyUndefinedRealIntegration\nAfter.")
    input_dir = fixture(base, tex)
    output = base / "output"
    proc = invoke(input_dir, base / "work", output)
    assert_process(proc, 1)
    result = load(output / "result.json")
    report = build_report(output)
    assert result["status"] == "failed" and report["status"] == "failed"
    log = (output / "logs/run_001/pass-01.tex.log").read_text(encoding="utf-8")
    direct = re.search(r"^\./main\.tex:(\d+): Undefined control sequence\.$", log, re.MULTILINE)
    assert direct, "The real TeX log did not contain the required direct file:line diagnostic"
    roots = report.get("root_causes", [])
    assert len(roots) == 1 and roots[0]["category"] == "undefined_control_sequence", roots
    assert roots[0]["file"] == "project/main.tex" and roots[0]["line"] == int(direct.group(1))
    assert roots[0]["root_cause"] is True
    assert_no_published_preview(result, output)
    return {"line": roots[0]["line"], "category": roots[0]["category"], "rounds": len(report["rounds"])}


@integration("real_second_pass_failure_publishes_no_stale_pdf_or_png", "pdflatex", "bibtex")
def second_pass_failure(base: Path) -> dict[str, Any]:
    # This deliberately tiny BST is self-authored. It makes BibTeX succeed while
    # deterministically writing an undefined command into the .bbl for pass two.
    bst = """ENTRY { author } { } { }
READ
FUNCTION {begin.bib}
{
  "\\DefinitelyBrokenRealBBL" write$
  newline$
}
EXECUTE {begin.bib}
"""
    bib = "@article{secondpass, author={Synthetic Author}, title={Synthetic Title}, journal={Synthetic Journal}, year={2026}}\n"
    tex = valid_tex("The first pass produces a real PDF.\\cite{secondpass}\n\\bibliographystyle{latebreak}\n\\bibliography{refs}")
    input_dir = fixture(base, tex, files={"refs.bib": bib, "latebreak.bst": bst})
    output = base / "output"
    proc = invoke(input_dir, base / "work", output)
    assert_process(proc, 1)
    result = load(output / "result.json")
    report = build_report(output)
    assert result["status"] == "failed" and report["status"] == "failed"
    assert len(report["rounds"]) == 2, report["rounds"]
    assert report["rounds"][0]["returncode"] == 0 and report["rounds"][1]["returncode"] != 0
    first_log = (output / "logs/run_001/pass-01.tex.log").read_text(encoding="utf-8")
    assert re.search(r"Output written on .*main\.pdf \(1 page", first_log), "Pass one did not really write a PDF"
    assert len(report["bibliography_runs"]) == 1
    bib_run = report["bibliography_runs"][0]
    assert bib_run["tool"] == "bibtex" and bib_run["returncode"] == 0, bib_run
    assert report["pdf"] is None and report["pdf_sha256"] is None
    assert not (output / "logs/run_001/main.pdf").exists()
    assert_no_published_preview(result, output)
    return {"pass_returncodes": [r["returncode"] for r in report["rounds"]], "bibtex_returncode": 0}


@integration("parenthesized_bibtex_entry_builds_and_resolves", "pdflatex", "bibtex", "pdfinfo", "pdftoppm")
def parenthesized_bibtex(base: Path) -> dict[str, Any]:
    bib = """@article(paren,
  author = {Synthetic Author},
  title = {Parenthesized Entry},
  journal = {Synthetic Journal},
  year = {2026}
)
"""
    tex = valid_tex("A resolved citation~\\cite{paren}.\n\\bibliographystyle{plain}\n\\bibliography{refs}")
    input_dir = fixture(base, tex, files={"refs.bib": bib})
    output = base / "output"
    proc = invoke(input_dir, base / "work", output)
    assert_process(proc, 0)
    result = load(output / "result.json")
    report = build_report(output)
    assert result["status"] == "success" and report["converged"] is True
    assert report["bibliography_runs"][0]["tool"] == "bibtex"
    assert report["bibliography_runs"][0]["returncode"] == 0
    assert not report["unresolved_citations"]
    assert result["qa"]["checks"]["citations"] == 1
    assert result["qa"]["checks"]["bib_entries"] == 1
    assert result["qa"]["error_count"] == 0
    hashes = assert_published_pdf_png(result, output)
    return {"citations": 1, "bib_entries": 1, "rounds": len(report["rounds"]), **hashes}


@integration("biblatex_biber_citation_commands_build_and_count", "pdflatex", "biber", "pdfinfo", "pdftoppm")
def valid_biber(base: Path) -> dict[str, Any]:
    bib = "".join(
        f"@article{{{key}, author={{Synthetic {key.title()}}}, title={{{key.title()} Title}}, journal={{Synthetic Journal}}, year={{2026}}}}\n"
        for key in ("auto", "paren", "text")
    )
    tex = """\\documentclass{article}
\\usepackage[backend=biber,style=numeric]{biblatex}
\\addbibresource{refs.bib}
\\begin{document}
Automatic~\\autocite{auto}; parenthetical~\\parencite{paren}; textual~\\textcite{text}.
\\printbibliography
\\end{document}
"""
    input_dir = fixture(base, tex, files={"refs.bib": bib})
    output = base / "output"
    proc = invoke(input_dir, base / "work", output)
    assert_process(proc, 0)
    result = load(output / "result.json")
    report = build_report(output)
    assert result["status"] == "success" and report["converged"] is True
    assert report["bibliography_runs"][0]["tool"] == "biber"
    assert report["bibliography_runs"][0]["returncode"] == 0
    assert not report["unresolved_citations"]
    # Three commands cite three distinct keys: the static count must be exactly three.
    assert result["qa"]["checks"]["citations"] == 3, result["qa"]["checks"]
    assert result["qa"]["checks"]["bib_entries"] == 3
    assert result["qa"]["error_count"] == 0
    hashes = assert_published_pdf_png(result, output)
    return {"citations": 3, "bib_entries": 3, "rounds": len(report["rounds"]), **hashes}


@integration("missing_biber_entry_is_partial_with_citation_bib_evidence", "pdflatex", "biber")
def missing_biber(base: Path) -> dict[str, Any]:
    bib = "@article{present, author={Synthetic Author}, title={Present Entry}, journal={Synthetic Journal}, year={2026}}\n"
    tex = """\\documentclass{article}
\\usepackage[backend=biber,style=numeric]{biblatex}
\\addbibresource{refs.bib}
\\begin{document}
Present~\\autocite{present}; missing~\\parencite{missing}.
\\printbibliography
\\end{document}
"""
    input_dir = fixture(base, tex, files={"refs.bib": bib})
    output = base / "output"
    proc = invoke(input_dir, base / "work", output)
    assert_process(proc, 3)
    result = load(output / "result.json")
    report = build_report(output)
    assert result["status"] == "partial"
    errors = result["qa"]["errors"]
    static = [e for e in errors if e["category"] == "undefined_citation_static" and e.get("citation") == "missing"]
    logged = [e for e in errors if e["category"] == "log_undefined_citation" and "missing" in str(e.get("message"))]
    bib_evidence = [
        e for e in errors + result["qa"]["warnings"]
        if e.get("tool") == "biber" and "missing" in str(e.get("message"))
    ]
    assert static and logged, errors
    assert bib_evidence, "Missing Biber database-entry evidence did not reach QA"
    assert report["bibliography_runs"][0]["tool"] == "biber"
    assert any("missing" in str(d.get("message")) for d in report["bibliography_diagnostics"])
    return {
        "static_missing_citation_errors": len(static), "log_missing_citation_errors": len(logged),
        "biber_qa_records": len(bib_evidence), "status": result["status"],
    }


@integration("macro_created_duplicate_label_is_partial_despite_pdf", "pdflatex", "pdfinfo", "pdftoppm")
def macro_duplicate_label(base: Path) -> dict[str, Any]:
    tex = """\\documentclass{article}
\\newcommand{\\SyntheticRepeatedLabel}{\\label{sec:duplicate}}
\\begin{document}
\\section{One}\\SyntheticRepeatedLabel
\\section{Two}\\SyntheticRepeatedLabel
Reference~\\ref{sec:duplicate}.
\\end{document}
"""
    input_dir = fixture(base, tex)
    output = base / "output"
    proc = invoke(input_dir, base / "work", output)
    assert_process(proc, 3)
    result = load(output / "result.json")
    report = build_report(output)
    assert result["status"] == "partial"
    assert report["status"] == "success" and report["converged"] is True
    assert any(d["category"] == "duplicate_label" for d in report["diagnostics"])
    errors = result["qa"]["errors"]
    assert any(e["category"] == "log_duplicate_label" for e in errors), errors
    assert not any(e["category"] == "duplicate_label" for e in errors), "The duplicate was visible statically, not macro-created"
    hashes = assert_published_pdf_png(result, output)
    return {"build_status": report["status"], "case_status": result["status"], **hashes}


@integration("graphicx_demo_missing_literal_image_cannot_pass", "pdflatex", "pdfinfo", "pdftoppm")
def graphics_demo_missing(base: Path) -> dict[str, Any]:
    tex = """\\documentclass{article}
\\usepackage[demo]{graphicx}
\\graphicspath{{figures/}}
\\begin{document}
\\includegraphics[width=0.5\\textwidth]{definitely-missing-real-integration-image}
\\end{document}
"""
    input_dir = fixture(base, tex)
    output = base / "output"
    proc = invoke(input_dir, base / "work", output)
    assert_process(proc, 3)
    result = load(output / "result.json")
    report = build_report(output)
    assert result["status"] == "partial" and report["status"] == "success"
    assert any(e["category"] == "missing_graphics" for e in result["qa"]["errors"])
    assert any(w["category"] == "graphics_placeholder_mode" for w in result["qa"]["warnings"])
    resource = result["qa"]["checks"]["graphics_resources"][0]
    assert resource["resolved"] is None and resource["placeholder_mode"] is True
    hashes = assert_published_pdf_png(result, output)
    return {"build_status": report["status"], "case_status": result["status"], "asset_resolved": False, **hashes}


@integration("automatic_uppercase_main_tex_compiles", "pdflatex", "pdfinfo", "pdftoppm")
def uppercase_root(base: Path) -> dict[str, Any]:
    input_dir = fixture(base, valid_tex("Uppercase root discovery and compilation."), root="MAIN.TEX", automatic_root=True)
    output = base / "output"
    proc = invoke(input_dir, base / "work", output)
    assert_process(proc, 0)
    result = load(output / "result.json")
    report = build_report(output)
    assert result["status"] == "success"
    assert result["main_tex"] == "source/project/MAIN.TEX"
    assert result["discovery"]["root"] == "project/MAIN.TEX"
    assert result["discovery"]["root_detection"]["method"] == "scored_structure"
    assert report["rounds"][0]["argv"][-1] == "MAIN.TEX"
    hashes = assert_published_pdf_png(result, output)
    return {"root": result["main_tex"], "method": result["discovery"]["root_detection"]["method"], **hashes}


@integration("required_result_json_succeeds_on_clean_project", "pdflatex", "pdfinfo", "pdftoppm")
def required_result(base: Path) -> dict[str, Any]:
    input_dir = fixture(base, valid_tex(), required=["result.json"])
    output = base / "output"
    proc = invoke(input_dir, base / "work", output)
    assert_process(proc, 0)
    result = load(output / "result.json")
    assert result["status"] == "success" and result["qa"]["error_count"] == 0
    compliance = result["contract_compliance"]
    assert compliance["all_present"] is True
    assert compliance["required_artifacts"] == [{
        "path": "result.json", "present": True, "verification": "written_with_this_result",
    }]
    result_path = output / "result.json"
    assert result_path.is_file() and not result_path.is_symlink()
    hashes = assert_published_pdf_png(result, output)
    return {"required_artifact": "result.json", "verification": "written_with_this_result", **hashes}


@integration("resume_input_or_task_drift_fails_and_clears_stale_preview", "pdflatex", "pdfinfo", "pdftoppm")
def resume_drift(base: Path) -> dict[str, Any]:
    input_dir = fixture(base, valid_tex())
    work, output = base / "work", base / "output"
    first = invoke(input_dir, work, output)
    assert_process(first, 0)
    initial = load(output / "result.json")
    assert initial["status"] == "success"
    assert_published_pdf_png(initial, output)
    old_pdf = output / initial["pdf"]
    assert old_pdf.is_file()

    task_path = input_dir / "task.md"
    original_task = task_path.read_bytes()
    task_path.write_bytes(original_task + b"Only task bytes changed.\n")
    task_resume = invoke(input_dir, work, output, resume=True)
    assert_process(task_resume, 2)
    task_result = load(output / "result.json")
    assert task_result["status"] == "failed" and task_result["build"]["status"] == "not_run"
    assert task_result["error"]["type"] == "InputError"
    assert "task.md" in task_result["error"]["message"] and "drift" in task_result["error"]["message"]
    assert_no_published_preview(task_result, output)

    task_path.write_bytes(original_task)
    main_path = input_dir / "project/main.tex"
    main_path.write_bytes(main_path.read_bytes() + b"% Only input bytes changed.\n")
    input_resume = invoke(input_dir, work, output, resume=True)
    assert_process(input_resume, 2)
    input_result = load(output / "result.json")
    assert input_result["status"] == "failed" and input_result["build"]["status"] == "not_run"
    assert "input files/metadata" in input_result["error"]["message"]
    assert_no_published_preview(input_result, output)
    assert (output / "logs/run_001/build-report.json").is_file(), "Historical evidence should be retained"
    return {"task_drift_returncode": task_resume.returncode, "input_drift_returncode": input_resume.returncode,
            "stale_pdf_published": False, "stale_png_published": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("/tmp/latex-build-qa-v2-real-integration.json"),
                        help="JSON summary path outside the submission")
    args = parser.parse_args()
    output_path = args.output.resolve()
    try:
        output_path.relative_to(BUNDLE)
    except ValueError:
        pass
    else:
        parser.error("--output must be outside the submission")

    tests: list[dict[str, Any]] = []
    passed = failed = skipped = 0
    with tempfile.TemporaryDirectory(prefix="latex-v2-real-integration-", dir="/tmp") as temporary:
        root = Path(temporary)
        for index, (name, tools, function) in enumerate(CASES, 1):
            case_dir = root / f"{index:02d}-{name}"
            case_dir.mkdir()
            started = time.monotonic()
            record: dict[str, Any] = {"name": name, "required_tools": list(tools)}
            missing = [tool for tool in tools if shutil.which(tool) is None]
            try:
                if missing:
                    raise SkipRealTest("Required executable(s) absent: " + ", ".join(missing))
                record["details"] = function(case_dir)
                record["status"] = "pass"
                passed += 1
            except SkipRealTest as exc:
                record.update({"status": "skipped", "reason": str(exc)})
                skipped += 1
            except Exception as exc:
                record.update({"status": "fail", "error": f"{type(exc).__name__}: {exc}",
                               "traceback": traceback.format_exc(limit=10)})
                failed += 1
            record["duration_seconds"] = round(time.monotonic() - started, 6)
            tests.append(record)

    summary = {
        "synthetic": True,
        "official_test": False,
        "status": "pass" if failed == 0 else "fail",
        "total": len(tests), "passed": passed, "failed": failed, "skipped": skipped,
        "tools": {tool: shutil.which(tool) for tool in ("pdflatex", "bibtex", "biber", "pdfinfo", "pdftoppm")},
        "tests": tests,
        "notes": [
            "Every non-skipped case invokes run_case.py and its real build_document subprocess pipeline; there are no mocks.",
            "All fixtures are self-authored text created in isolated temporary directories and removed after the run.",
            "A case is skipped as a whole only when one of its declared required executables is absent; skips are not passes.",
            "No official case, prepared answer, network, Makefile, rc file, shell escape, third-party code, or bundled binary output is used.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({key: summary[key] for key in ("synthetic", "official_test", "status", "total", "passed", "failed", "skipped")},
                     ensure_ascii=False))
    for test in tests:
        if test["status"] == "fail":
            print(f"FAIL {test['name']}: {test['error']}", file=sys.stderr)
        elif test["status"] == "skipped":
            print(f"SKIP {test['name']}: {test['reason']}", file=sys.stderr)
    print(f"JSON summary: {output_path}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

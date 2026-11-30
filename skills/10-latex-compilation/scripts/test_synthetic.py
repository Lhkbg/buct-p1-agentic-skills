#!/usr/bin/env python3
"""Real synthetic integration/fault-repair tests; writes only beneath /tmp."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any

from build import build_document
from common import sha256_file, write_json
from qa import validate_sources


def _run(argv: list[str], env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, capture_output=True, text=True, env=env, timeout=240, check=False)


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _copy_logs(source: Path, destination: Path) -> None:
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    for path in source.glob("*"):
        if path.is_file() and path.suffix in {".json", ".log", ".blg", ".fls"}:
            shutil.copyfile(path, destination / path.name)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, default=Path("/tmp/latex-skill-test-artifacts"))
    args = parser.parse_args()
    artifacts = args.artifacts.resolve()
    if Path("/tmp") not in artifacts.parents:
        parser.error("--artifacts must be beneath /tmp")
    if artifacts.exists():
        shutil.rmtree(artifacts)
    artifacts.mkdir(parents=True)
    scripts = Path(__file__).resolve().parent
    bundle = scripts.parent
    fixture_input = bundle / "examples" / "synthetic" / "input"
    tests: list[dict[str, Any]] = []
    overall = True

    with tempfile.TemporaryDirectory(prefix="latex-skill-tests-", dir="/tmp") as temporary:
        temp = Path(temporary)
        normal_work, normal_output = temp / "normal-work", temp / "normal-output"
        proc = _run([sys.executable, str(scripts / "run_case.py"), "--input", str(fixture_input), "--work", str(normal_work), "--output", str(normal_output), "--source-date-epoch", "946684800"])
        normal_record: dict[str, Any] = {"name": "normal_end_to_end", "returncode": proc.returncode, "stdout": proc.stdout.strip(), "stderr": proc.stderr.strip()}
        try:
            assert proc.returncode == 0, proc.stdout + proc.stderr
            result = _load(normal_output / "result.json")
            assert result["status"] == "success" and result["case_id"] == "synthetic-latex-build-qa-001"
            assert result["build"]["converged"] and result["build"]["rounds"] >= 2
            assert result["contract_compliance"]["all_original_fields_present"]
            for key in result["output_contract"]:
                assert key in result
            pdf = normal_output / result["pdf"]
            assert pdf.read_bytes()[:5] == b"%PDF-" and result["build"]["pdf_sha256"] == sha256_file(pdf)
            if shutil.which("pdftoppm"):
                assert result["preview"] and (normal_output / result["preview"]).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
            normal_record.update({"status": "pass", "rounds": result["build"]["rounds"], "pdf_sha256": result["build"]["pdf_sha256"], "png_sha256": result["render"].get("png_sha256"), "qa_errors": result["qa"]["error_count"]})
        except (AssertionError, KeyError, TypeError) as exc:
            normal_record.update({"status": "fail", "error": str(exc)})
            overall = False
        tests.append(normal_record)
        if (normal_output / "logs" / "run_001").is_dir():
            _copy_logs(normal_output / "logs" / "run_001", artifacts / "logs" / "normal")

        # A second isolated run tests byte reproducibility without changing source.
        repeat_output = temp / "repeat-output"
        repeat = _run([sys.executable, str(scripts / "run_case.py"), "--input", str(fixture_input), "--work", str(temp / "repeat-work"), "--output", str(repeat_output), "--source-date-epoch", "946684800"])
        repeat_record: dict[str, Any] = {"name": "fixed_epoch_repeatability", "returncode": repeat.returncode}
        try:
            assert repeat.returncode == 0, repeat.stdout + repeat.stderr
            first_hash = _load(normal_output / "result.json")["build"]["pdf_sha256"]
            second_hash = _load(repeat_output / "result.json")["build"]["pdf_sha256"]
            assert first_hash == second_hash, f"PDF hashes differ: {first_hash} vs {second_hash}"
            repeat_record.update({"status": "pass", "pdf_sha256": second_hash, "byte_identical_pdf": True})
        except (AssertionError, KeyError) as exc:
            repeat_record.update({"status": "fail", "error": str(exc)})
            overall = False
        tests.append(repeat_record)

        # Resume must preserve edits, produce a diff, and consume provenance notes.
        resume_record: dict[str, Any] = {"name": "resume_snapshot_and_change_record"}
        try:
            main_tex = normal_work / "source" / "project" / "main.tex"
            main_tex.write_text(main_tex.read_text(encoding="utf-8") + "% formatting-only resume test\n", encoding="utf-8")
            write_json(normal_work / "change-notes.json", [{"path": "project/main.tex", "reason": "Synthetic formatting-only resume test comment", "source": "task.md synthetic test instruction"}])
            resumed = _run([sys.executable, str(scripts / "run_case.py"), "--input", str(fixture_input), "--work", str(normal_work), "--output", str(normal_output), "--resume", "--source-date-epoch", "946684800"])
            resumed_result = _load(normal_output / "result.json")
            assert resumed.returncode == 0 and resumed_result["status"] == "success"
            assert len(resumed_result["change_records"]) == 1 and resumed_result["change_records"][0]["path"] == "project/main.tex"
            assert resumed_result["change_records"][0]["semantic_note_required"] is False
            assert (normal_output / "logs" / "run_002" / "build-report.json").is_file()
            resume_record.update({"status": "pass", "changes": 1, "second_run_logs": True})
        except (AssertionError, KeyError, OSError) as exc:
            resume_record.update({"status": "fail", "error": str(exc)})
            overall = False
        tests.append(resume_record)

        repairs = {
            "missing-package": [("\\usepackage{definitely_missing_latex_qa_package}\n", "")],
            "undefined-reference": [("eq:missing", "eq:present"), ("missing2026", "fixture2026")],
            "syntax-error": [("y = \\frac{1}{2 .", "y = \\frac{1}{2} .")],
        }
        expected = {
            "missing-package": ("failed", "missing_package"),
            "undefined-reference": ("partial", "undefined_reference"),
            "syntax-error": ("failed", "syntax_error"),
        }
        for name, replacements in repairs.items():
            fixture = fixture_input / "broken" / name
            before_logs = temp / name / "before-logs"
            before = build_document(fixture, "main.tex", temp / name / "before-work", before_logs, "pdflatex", max_runs=5, source_date_epoch="946684800")
            _copy_logs(before_logs, artifacts / "logs" / f"{name}-before")
            record: dict[str, Any] = {"name": f"diagnose_and_repair_{name}", "before_status": before["status"], "before_diagnostics": [{"category": d["category"], "file": d["file"], "line": d["line"], "line_confidence": d.get("line_confidence"), "root_cause": d["root_cause"], "cascade_candidate": d["cascade_candidate"]} for d in before.get("diagnostics", [])]}
            try:
                expected_status, category = expected[name]
                assert before["status"] == expected_status, f"Unexpected before status {before['status']}"
                matching = [d for d in before.get("diagnostics", []) if d["category"] == category]
                assert matching and matching[0]["file"] == "main.tex" and matching[0]["line"] is not None
                if expected_status == "failed":
                    assert len(before.get("root_causes", [])) == 1
                    assert before.get("pdf") is None
                if name == "undefined-reference":
                    static_before = validate_sources(fixture, "main.tex", {"case_id": "synthetic", "output_contract": {}}, before)
                    assert any(e["category"] == "undefined_reference_static" for e in static_before["errors"])
                    assert any(e["category"] == "undefined_citation_static" for e in static_before["errors"])

                repaired = temp / name / "repaired-source"
                shutil.copytree(fixture, repaired)
                path = repaired / "main.tex"
                text = path.read_text(encoding="utf-8")
                for old, new in replacements:
                    assert old in text
                    text = text.replace(old, new, 1)
                path.write_text(text, encoding="utf-8")
                after_logs = temp / name / "after-logs"
                after = build_document(repaired, "main.tex", temp / name / "after-work", after_logs, "pdflatex", max_runs=5, source_date_epoch="946684800")
                _copy_logs(after_logs, artifacts / "logs" / f"{name}-after")
                assert after["status"] == "success" and after["converged"], after.get("limitations")
                assert after.get("pdf") and Path(after["pdf"]).read_bytes()[:5] == b"%PDF-"
                static_after = validate_sources(repaired, "main.tex", {"case_id": "synthetic", "output_contract": {}}, after)
                assert not static_after["errors"], static_after["errors"]
                record.update({"status": "pass", "after_status": after["status"], "after_rounds": len(after["rounds"]), "after_pdf_sha256": after["pdf_sha256"], "minimal_replacements": [{"before": old, "after": new} for old, new in replacements]})
            except (AssertionError, KeyError, OSError) as exc:
                record.update({"status": "fail", "error": str(exc)})
                overall = False
            tests.append(record)

        # Real layout overflow must be caught by log QA, then fixed by changing width.
        overflow_source = temp / "overflow-source"
        overflow_source.mkdir()
        overflow_main = overflow_source / "main.tex"
        overflow_main.write_text("\\documentclass{article}\n\\title{Synthetic Overflow}\n\\author{Synthetic Author}\n\\begin{document}\n\\noindent\\rule{1.2\\paperwidth}{1pt}\n\\end{document}\n", encoding="utf-8")
        overflow_record: dict[str, Any] = {"name": "overfull_box_detection_and_width_repair"}
        try:
            overflow_before = build_document(overflow_source, "main.tex", temp / "overflow-before-work", temp / "overflow-before-logs", "pdflatex", source_date_epoch="946684800")
            _copy_logs(temp / "overflow-before-logs", artifacts / "logs" / "overflow-before")
            overflow_qa = validate_sources(overflow_source, "main.tex", {"case_id": "synthetic", "output_contract": {}}, overflow_before)
            assert overflow_before["overfull_boxes"] and any(e["category"] == "log_overfull_box" for e in overflow_qa["errors"])
            overflow_main.write_text(overflow_main.read_text(encoding="utf-8").replace("1.2\\paperwidth", "0.5\\paperwidth", 1), encoding="utf-8")
            overflow_after = build_document(overflow_source, "main.tex", temp / "overflow-after-work", temp / "overflow-after-logs", "pdflatex", source_date_epoch="946684800")
            _copy_logs(temp / "overflow-after-logs", artifacts / "logs" / "overflow-after")
            assert overflow_after["status"] == "success" and not overflow_after["overfull_boxes"]
            overflow_record.update({"status": "pass", "before_count": len(overflow_before["overfull_boxes"]), "after_count": 0, "repair": "1.2\\paperwidth -> 0.5\\paperwidth"})
        except (AssertionError, KeyError, OSError) as exc:
            overflow_record.update({"status": "fail", "error": str(exc)})
            overall = False
        tests.append(overflow_record)

        # Missing \\input and required template fields are independent deterministic checks.
        missing_input_source = temp / "missing-input-source"
        missing_input_source.mkdir()
        (missing_input_source / "main.tex").write_text("\\documentclass{article}\n\\title{Synthetic Missing Input}\n\\author{Synthetic Author}\n\\begin{document}\n\\input{absent-file}\n\\end{document}\n", encoding="utf-8")
        missing_input_record: dict[str, Any] = {"name": "missing_input_detection"}
        try:
            missing_input = build_document(missing_input_source, "main.tex", temp / "missing-input-work", temp / "missing-input-logs", "pdflatex", source_date_epoch="946684800")
            _copy_logs(temp / "missing-input-logs", artifacts / "logs" / "missing-input")
            matched = [d for d in missing_input.get("diagnostics", []) if d["category"] == "missing_file"]
            assert missing_input["status"] == "failed" and matched and matched[0]["line"] == 5
            missing_input_record.update({"status": "pass", "file": matched[0]["file"], "line": matched[0]["line"], "line_confidence": matched[0].get("line_confidence")})
        except (AssertionError, IndexError, KeyError) as exc:
            missing_input_record.update({"status": "fail", "error": str(exc)})
            overall = False
        tests.append(missing_input_record)

        template_record: dict[str, Any] = {"name": "template_required_field_detection"}
        try:
            template_qa = validate_sources(fixture_input / "project", "main.tex", {"case_id": "synthetic", "output_contract": {}, "template_required_fields": ["title", "author", "date"]}, {"diagnostics": []})
            assert any(e["category"] == "template_required_field" and e.get("field") == "date" for e in template_qa["errors"])
            template_record.update({"status": "pass", "missing_field": "date"})
        except (AssertionError, KeyError) as exc:
            template_record.update({"status": "fail", "error": str(exc)})
            overall = False
        tests.append(template_record)

        # Simulate a machine without TeX by removing PATH; no PDF may be claimed.
        missing_logs = temp / "missing-compiler-logs"
        env = os.environ.copy()
        env["PATH"] = str(temp / "empty-path")
        missing = _run([sys.executable, str(scripts / "build.py"), "--source", str(fixture_input / "project"), "--root", "main.tex", "--work", str(temp / "missing-compiler-work"), "--logs", str(missing_logs), "--engine", "pdflatex"], env=env)
        _copy_logs(missing_logs, artifacts / "logs" / "missing-compiler")
        missing_record: dict[str, Any] = {"name": "missing_compiler_is_honest_failure", "returncode": missing.returncode}
        try:
            report = _load(missing_logs / "build-report.json")
            assert missing.returncode == 1 and report["status"] == "failed" and report["pdf"] is None
            assert report["tool_error"]["category"] == "missing_compiler"
            missing_record.update({"status": "pass", "pdf_claimed": False, "message": report["limitations"][0]})
        except (AssertionError, KeyError) as exc:
            missing_record.update({"status": "fail", "error": str(exc)})
            overall = False
        tests.append(missing_record)

    summary = {"synthetic": True, "official_test": False, "status": "pass" if overall else "fail", "tests": tests, "notes": ["All compilation claims come from real subprocesses and fresh PDF signatures.", "No baseline-agent comparison or official fixed case was run."]}
    write_json(artifacts / "test-results.json", summary)
    print(json.dumps({"status": summary["status"], "tests": len(tests), "artifacts": str(artifacts)}, ensure_ascii=False))
    return 0 if overall else 1


if __name__ == "__main__":
    raise SystemExit(main())

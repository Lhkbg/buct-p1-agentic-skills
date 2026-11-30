#!/usr/bin/env python3
"""Offline synthetic positive/negative tests; all temporary artifacts stay under /tmp."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
RUNNER = ROOT / "scripts" / "run_case.py"
EXAMPLE = ROOT / "examples" / "synthetic" / "input"
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, value: dict[str, Any]) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def prepare(base: Path, name: str) -> tuple[Path, Path, Path]:
    case = base / (name + "-input")
    shutil.copytree(EXAMPLE, case)
    work = base / (name + "-work")
    work.mkdir()
    shutil.copy2(case / "writing_plan.json", work / "writing_plan.json")
    shutil.copy2(case / "manuscript.md", work / "manuscript.md")
    return case, work, base / (name + "-output")


def run(case: Path, work: Path, output: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(RUNNER), "--input", str(case), "--work", str(work), "--output", str(output)],
                          text=True, capture_output=True, env=ENV, timeout=45, check=False)


def codes(output: Path) -> set[str]:
    report = load(output / "qa_report.json")
    return {item["code"] for item in report["errors"] + report["warnings"]}


def normal(base: Path) -> dict[str, Any]:
    case, work, output = prepare(base, "normal")
    proc = run(case, work, output)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    result = load(output / "result.json")
    assert result["status"] == "success", result["uncertainty"]
    assert result["case_id"] == "synthetic-intro-related-001" and result["synthetic"] is True
    assert result["custom_contract_field"] == "preserved-verbatim"
    assert result["output_contract"] == load(case / "case.json")["output_contract"]
    assert result["qa"]["official_test"] is False and result["uncertainty"] == []
    assert all(s["verification"]["metadata_source_match"] == "pass" for s in result["sources"])
    assert all(s["verification"]["online_verification"] == "not_checked" for s in result["sources"])
    manuscript = (output / "manuscript.md").read_text(encoding="utf-8")
    assert manuscript == (case / "manuscript.md").read_text(encoding="utf-8")
    assert "[@synth-a-2022]" in manuscript and "<!-- gap:GAP1 -->" in manuscript
    for artifact in load(case / "case.json")["output_contract"]["required_artifacts"]:
        assert (output / artifact).is_file(), artifact
    assert "C-RW1" in (output / "evidence_matrix.md").read_text(encoding="utf-8")
    assert "materials/own-paper.md#table-1" in (output / "contribution_alignment.md").read_text(encoding="utf-8")
    # Same inputs and work files must produce byte-identical JSON and manuscript.
    second = base / "normal-repeat-output"
    repeat = run(case, work, second)
    assert repeat.returncode == 0
    assert (second / "result.json").read_bytes() == (output / "result.json").read_bytes()
    assert (second / "manuscript.md").read_bytes() == (output / "manuscript.md").read_bytes()
    return {"status": "pass", "observed": result["status"], "sources": len(result["sources"]),
            "claims": result["counts"]["claims"], "deterministic_repeat": True}


def expected_partial(base: Path, name: str, expected_code: str,
                     mutate: Callable[[Path, Path], None]) -> dict[str, Any]:
    case, work, output = prepare(base, name)
    mutate(case, work)
    proc = run(case, work, output)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    result = load(output / "result.json")
    assert result["status"] == "partial", result
    found = codes(output)
    assert expected_code in found, (expected_code, sorted(found))
    assert (output / "manuscript.md").is_file() and result["case_id"] == "synthetic-intro-related-001"
    assert result["custom_contract_field"] == "preserved-verbatim"
    report = load(output / "qa_report.json")
    return {"status": "pass", "observed": "partial", "expected_code": expected_code,
            "all_error_codes": sorted(item["code"] for item in report["errors"])}


def no_source(base: Path) -> dict[str, Any]:
    def mutate(case: Path, work: Path) -> None:
        path = work / "manuscript.md"
        path.write_text(path.read_text(encoding="utf-8").replace("[@synth-a-2022]", "[@unknown-source]", 1), encoding="utf-8")
    return expected_partial(base, "no-source", "citation_source_missing", mutate)


def contribution_without_anchor(base: Path) -> dict[str, Any]:
    def mutate(case: Path, work: Path) -> None:
        path = work / "writing_plan.json"; plan = load(path)
        plan["contributions"][0]["evidence_anchors"] = []
        save(path, plan)
    return expected_partial(base, "contribution-no-anchor", "contribution_without_result_anchor", mutate)


def gap_without_evidence(base: Path) -> dict[str, Any]:
    def mutate(case: Path, work: Path) -> None:
        path = work / "writing_plan.json"; plan = load(path)
        plan["gaps"][0]["basis_claim_ids"] = []
        save(path, plan)
    return expected_partial(base, "gap-no-evidence", "gap_without_evidence", mutate)


def metadata_mismatch(base: Path) -> dict[str, Any]:
    def mutate(case: Path, work: Path) -> None:
        path = work / "writing_plan.json"; plan = load(path)
        plan["sources"][0]["title"] = "与底稿不一致的合成题名"
        save(path, plan)
    return expected_partial(base, "metadata-mismatch", "metadata_mismatch", mutate)


def section_missing(base: Path) -> dict[str, Any]:
    def mutate(case: Path, work: Path) -> None:
        path = work / "manuscript.md"
        path.write_text(path.read_text(encoding="utf-8").replace("## 研究空白", "## 其他说明"), encoding="utf-8")
    return expected_partial(base, "section-missing", "required_section_missing", mutate)


def wording_flags(base: Path) -> dict[str, Any]:
    def mutate(case: Path, work: Path) -> None:
        draft = work / "manuscript.md"
        text = draft.read_text(encoding="utf-8").replace("## 研究背景\n", "## 研究背景\n\n近年来受到广泛关注。\n", 1)
        text = text.replace("单条件基线为0.40。", "单条件基线为0.40，误差显著降低。")
        draft.write_text(text, encoding="utf-8")
        plan_path = work / "writing_plan.json"; plan = load(plan_path)
        plan["claims"][-1]["statement"] += "，误差显著降低"
        save(plan_path, plan)
    observed = expected_partial(base, "wording-flags", "vague_background", mutate)
    # The report is removed with the temporary directory; expected_partial already captured both codes.
    assert "overstrength_claim" in observed["all_error_codes"], observed
    return observed


def missing_plan_and_draft(base: Path) -> dict[str, Any]:
    case = base / "missing-plan-input"; shutil.copytree(EXAMPLE, case)
    work = base / "missing-plan-work"; work.mkdir()
    output = base / "missing-plan-output"
    proc = run(case, work, output)
    assert proc.returncode == 0
    result = load(output / "result.json")
    found = codes(output)
    assert result["status"] == "partial" and {"writing_plan_missing", "draft_missing"} <= found
    assert "[待补证据]" in (output / "manuscript.md").read_text(encoding="utf-8")
    return {"status": "pass", "observed": "partial", "explicit_scaffold": True}


def malformed_case(base: Path) -> dict[str, Any]:
    case, work, output = prepare(base, "malformed")
    (case / "case.json").write_text('{"case_id": ', encoding="utf-8")
    proc = run(case, work, output)
    assert proc.returncode != 0
    result = load(output / "result.json")
    assert result["status"] == "failed" and result["uncertainty"][0]["code"] == "input_or_runtime_error"
    return {"status": "pass", "observed": "failed", "nonzero_exit": True}


def main() -> int:
    reports = {}
    with tempfile.TemporaryDirectory(prefix="introrel-synthetic-", dir="/tmp") as temp:
        base = Path(temp)
        tests = [("normal", normal), ("no_source_citation", no_source),
                 ("contribution_without_figure_or_result", contribution_without_anchor),
                 ("gap_without_evidence", gap_without_evidence), ("metadata_mismatch", metadata_mismatch),
                 ("required_section_missing", section_missing), ("vague_and_strength_markers", wording_flags),
                 ("missing_plan_and_draft", missing_plan_and_draft), ("malformed_case", malformed_case)]
        for name, function in tests:
            try:
                reports[name] = function(base)
            except (AssertionError, subprocess.TimeoutExpired) as exc:
                reports[name] = {"status": "fail", "error": str(exc)}
                print(json.dumps({"synthetic": True, "official_test": False, "tests": reports}, ensure_ascii=False, indent=2))
                return 1
    print(json.dumps({"synthetic": True, "official_test": False, "status": "pass", "tests": reports}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

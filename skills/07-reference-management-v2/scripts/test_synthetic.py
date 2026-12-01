#!/usr/bin/env python3
"""Run offline synthetic positive and negative tests in isolated temporary folders."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
RUNNER = ROOT / "scripts" / "run_case.py"
EXAMPLE = ROOT / "examples" / "synthetic" / "input"
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")


def run(input_dir: Path, work: Path, output: Path, decisions: dict | None = None) -> subprocess.CompletedProcess[str]:
    work.mkdir(parents=True, exist_ok=True)
    inspected = subprocess.run([sys.executable, str(RUNNER), "--input", str(input_dir), "--work", str(work), "--output", str(output), "--inspect-only"], text=True, capture_output=True, env=ENV, timeout=30)
    if inspected.returncode != 0:
        return inspected
    source_decisions = input_dir / "decisions.json"
    if source_decisions.is_file(): shutil.copy2(source_decisions, work / "decisions.json")
    if decisions is not None: (work / "decisions.json").write_text(json.dumps(decisions, ensure_ascii=False, indent=2), encoding="utf-8")
    return subprocess.run([sys.executable, str(RUNNER), "--input", str(input_dir), "--work", str(work), "--output", str(output)], text=True, capture_output=True, env=ENV, timeout=90)


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def normal(base: Path) -> dict[str, object]:
    case = base / "normal"; shutil.copytree(EXAMPLE, case)
    proc = run(case, base / "normal-work", base / "normal-output")
    assert proc.returncode == 0, proc.stderr + proc.stdout
    out = base / "normal-output"; result = load(out / "result.json"); text = (out / "manuscript.md").read_text(encoding="utf-8")
    assert result["status"] == "success", result["uncertainty"]
    assert result["case_id"] == "synthetic-reference-cascade-001" and result["custom_contract_field"] == "preserved-verbatim"
    assert result["output_contract"]["deliverable"] == "editable_manuscript_and_synchronized_references"
    assert "方法乙降低了合成实验误差[1]。\n方法甲在小样本上更稳定[2]。" in text
    assert "已有综述支持这一判断。" in text and "已有综述支持这一判断[1]" not in text
    assert "图1显示方法甲的趋势与基线一致[3]。" in text and "复现实验再次使用方法乙[1]。" in text
    assert "[4]" not in text and "preprint2023" not in (out / "library.bib").read_text(encoding="utf-8")
    assert text.count("\n[1] ") == 1 and text.count("\n[2] ") == 1 and text.count("\n[3] ") == 1
    actions = [c["action"] for c in result["change_records"]]
    assert actions.count("citation_insert") == 1 and actions.count("citation_delete") == 1 and actions.count("block_move") == 1
    assert actions.count("dedup_merge") == 1 and actions.count("dedup_reject") == 2
    assert result["counts"]["output_entries"] == 3
    assert any(u["code"] == "merged_field_conflict" and u["field"] == "year" for u in result["uncertainty"])
    assert all(s.get("verification") != "verified_online" for s in result["sources"] if "entry_id" in s)
    # Conversion and deterministic package checks.
    sys.path.insert(0, str(ROOT / "scripts")); from refman import parse_ris
    converted, issues = parse_ris((out / "library.ris").read_text(encoding="utf-8"), "library.ris")
    assert len(converted) == 3 and not issues and all(e["fields"].get("doi") for e in converted)
    with zipfile.ZipFile(out / "reference-management-bundle.zip") as z:
        assert "manuscript.md" in z.namelist() and "audit/snapshots/library.bib" in z.namelist()
        assert json.loads(z.read("result.json")) == result
    return {"status":"pass", "cascade":True, "merge":True, "reject_mismerge":2, "orphan_entries_reported":2, "ris_entries":len(converted)}


def docx_roundtrip(base: Path) -> dict[str, object]:
    case = base / "docx"; shutil.copytree(EXAMPLE, case)
    text = (case / "materials" / "manuscript.md").read_text(encoding="utf-8")
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"; ET.register_namespace("w", ns)
    xml = ET.Element(f"{{{ns}}}document"); body = ET.SubElement(xml, f"{{{ns}}}body")
    for line in text.splitlines():
        p = ET.SubElement(body, f"{{{ns}}}p"); r = ET.SubElement(p, f"{{{ns}}}r"); t = ET.SubElement(r, f"{{{ns}}}t"); t.text = line
    ET.SubElement(body, f"{{{ns}}}sectPr")
    with zipfile.ZipFile(case / "materials" / "manuscript.docx", "w") as z:
        z.writestr("word/document.xml", ET.tostring(xml, encoding="utf-8", xml_declaration=True))
        z.writestr("[Content_Types].xml", "<?xml version='1.0' encoding='UTF-8'?><Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'><Default Extension='rels' ContentType='application/vnd.openxmlformats-package.relationships+xml'/><Default Extension='xml' ContentType='application/xml'/><Override PartName='/word/document.xml' ContentType='application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml'/></Types>")
        z.writestr("_rels/.rels", "<?xml version='1.0' encoding='UTF-8'?><Relationships xmlns='http://schemas.openxmlformats.org/package/2006/relationships'><Relationship Id='rId1' Type='http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument' Target='word/document.xml'/></Relationships>")
        z.writestr("word/_rels/document.xml.rels", "<?xml version='1.0' encoding='UTF-8'?><Relationships xmlns='http://schemas.openxmlformats.org/package/2006/relationships'/>")
    (case / "materials" / "manuscript.md").unlink()
    contract = load(case / "case.json"); contract["manuscript"] = "materials/manuscript.docx"; (case / "case.json").write_text(json.dumps(contract), encoding="utf-8")
    proc = run(case, base / "docx-work", base / "docx-output")
    assert proc.returncode == 0, proc.stderr + proc.stdout
    sys.path.insert(0, str(ROOT / "scripts")); from refman import Document
    result = load(base / "docx-output" / "result.json"); doc = Document.load(base / "docx-output" / "manuscript.docx")
    paragraphs = [b["text"] for b in doc.blocks]
    assert result["status"] == "success" and "方法乙降低了合成实验误差[1]。" in paragraphs and "方法甲在小样本上更稳定[2]。" in paragraphs
    assert paragraphs.index("方法乙降低了合成实验误差[1]。") < paragraphs.index("方法甲在小样本上更稳定[2]。")
    assert any(x.startswith("[3] Chen, C.") for x in paragraphs)
    return {"status":"pass", "editable_docx":True, "physical_block_move":True, "reference_paragraphs":3}


def missing_doi(base: Path) -> dict[str, object]:
    case = base / "missing-doi"; shutil.copytree(EXAMPLE, case)
    bib = case / "materials" / "library.bib"; bib.write_text(bib.read_text(encoding="utf-8").replace("  doi = {10.1000/synthetic.methodb}\n", ""), encoding="utf-8")
    decisions = load(case / "decisions.json"); decisions["options"]["require_doi"] = True
    proc = run(case, base / "missing-doi-work", base / "missing-doi-output", decisions)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    result = load(base / "missing-doi-output" / "result.json")
    assert result["status"] == "partial"
    assert any(u["code"] == "source_verification" and u["entry_id"] == "methodb2022" and u["status"] == "missing_doi" for u in result["uncertainty"])
    return {"status":"pass", "observed":"partial", "reason":"required DOI missing"}


def orphan(base: Path) -> dict[str, object]:
    case = base / "orphan"; shutil.copytree(EXAMPLE, case)
    manuscript = case / "materials" / "manuscript.md"; text = manuscript.read_text(encoding="utf-8").replace("## 参考文献", "悬空引文[9]。\n\n## 参考文献")
    manuscript.write_text(text, encoding="utf-8")
    proc = run(case, base / "orphan-work", base / "orphan-output")
    assert proc.returncode != 0
    result = load(base / "orphan-output" / "result.json")
    assert result["status"] == "failed" and "9" in str(result["uncertainty"])
    return {"status":"pass", "observed":"failed", "reason":"citation [9] has no entry"}


def bad_file(base: Path) -> dict[str, object]:
    case = base / "bad-file"; shutil.copytree(EXAMPLE, case)
    (case / "materials" / "library.bib").write_bytes(b"@article{bad,\xff\xfe}")
    proc = run(case, base / "bad-file-work", base / "bad-file-output")
    assert proc.returncode != 0
    result = load(base / "bad-file-output" / "result.json")
    assert result["status"] == "failed" and result["case_id"] == "synthetic-reference-cascade-001"
    assert any(u["code"] == "input_or_runtime_error" for u in result["uncertainty"])
    return {"status":"pass", "observed":"failed", "reason":"invalid UTF-8 library"}


def undecided(base: Path) -> dict[str, object]:
    case = base / "undecided"; shutil.copytree(EXAMPLE, case)
    decisions = load(case / "decisions.json"); decisions["dedup_decisions"] = []
    proc = run(case, base / "undecided-work", base / "undecided-output", decisions)
    assert proc.returncode == 0
    result = load(base / "undecided-output" / "result.json")
    assert result["status"] == "partial" and len([u for u in result["uncertainty"] if u["code"] == "undecided_duplicate_candidate"]) == 3
    return {"status":"pass", "observed":"partial", "undecided_candidates":3}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument("--include-failures", action="store_true"); parser.add_argument("--keep", type=Path, help="Optional parent for temporary test artifacts"); args = parser.parse_args()
    if args.keep: args.keep.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="refman-synthetic-", dir=args.keep) as temp:
        base = Path(temp); reports = {"normal":normal(base), "docx_roundtrip":docx_roundtrip(base)}
        if args.include_failures:
            reports.update({"missing_doi":missing_doi(base), "orphan_citation":orphan(base), "bad_file":bad_file(base), "undecided_duplicates":undecided(base)})
        print(json.dumps({"synthetic":True, "official_test":False, "tests":reports}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try: raise SystemExit(main())
    except (AssertionError, subprocess.TimeoutExpired) as exc:
        print(json.dumps({"synthetic":True, "status":"fail", "error":str(exc)}, ensure_ascii=False), file=sys.stderr); raise SystemExit(1)

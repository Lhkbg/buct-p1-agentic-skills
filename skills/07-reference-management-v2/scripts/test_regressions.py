#!/usr/bin/env python3
"""Independent, offline regression tests for the current reference manager v2.

These are synthetic tests, not the official evaluator.  The standard runner is
exercised through subprocesses; direct refman calls are used where urllib must
be mocked.  Every test owns an isolated TemporaryDirectory.
"""
from __future__ import annotations

import os
import sys

# Set this before importing the implementation so test discovery cannot leave
# bytecode caches beside the submitted scripts.
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
sys.dont_write_bytecode = True

import base64
import io
import json
import shutil
import subprocess
import tempfile
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
RUNNER = SCRIPTS / "run_case.py"
EXAMPLE = ROOT / "examples" / "synthetic" / "input"
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
sys.path.insert(0, str(SCRIPTS))
import refman  # noqa: E402

W_NS = refman.W_NS
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
PIC_NS = "http://schemas.openxmlformats.org/drawingml/2006/picture"
DEFAULT_DECISIONS = object()


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def xml_signature(node: ET.Element) -> tuple:
    """Namespace-aware structure independent of serializer prefix choices."""
    return (
        node.tag,
        tuple(sorted(node.attrib.items())),
        node.text,
        node.tail,
        tuple(xml_signature(child) for child in list(node)),
    )


class FakeResponse:
    def __init__(self, payload: bytes, status: int = 200) -> None:
        self.payload = payload
        self.status = status

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *_args: object) -> bool:
        return False

    def read(self, _limit: int = -1) -> bytes:
        return self.payload


class RegressionTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory(prefix="refman-regressions-")
        self.base = Path(self._temporary.name)

    def tearDown(self) -> None:
        self._temporary.cleanup()

    def copy_example(self, name: str) -> Path:
        case = self.base / name
        shutil.copytree(EXAMPLE, case)
        return case

    def custom_case(
        self,
        name: str,
        manuscript: str,
        library: str,
        *,
        library_name: str = "library.bib",
        contract: dict | None = None,
        task: str = "Synthetic regression fixture; no official data.\n",
    ) -> Path:
        case = self.base / name
        materials = case / "materials"
        materials.mkdir(parents=True)
        (materials / "manuscript.md").write_text(manuscript, encoding="utf-8")
        (materials / library_name).write_text(library, encoding="utf-8")
        (case / "task.md").write_text(task, encoding="utf-8")
        write_json(case / "case.json", {
            "case_id": "synthetic-regression-" + name,
            "synthetic": True,
            "manuscript": "materials/manuscript.md",
            "library": "materials/" + library_name,
            "output_contract": contract or {},
        })
        return case

    def single_entry_case(self, name: str, *, contract: dict | None = None) -> Path:
        manuscript = (
            "A synthetic claim[1].\n\n"
            "## References\n\n"
            "[1] Doe, Jane. Synthetic Verification Title[J]. Synthetic Journal, "
            "2024, 12(3): 10-20. DOI: 10.1000/synthetic.verify.\n"
        )
        library = """@article{verify2024,
  author = {Doe, Jane},
  title = {Synthetic Verification Title},
  journal = {Synthetic Journal},
  year = {2024},
  volume = {12},
  number = {3},
  pages = {10--20},
  doi = {10.1000/synthetic.verify}
}
"""
        return self.custom_case(name, manuscript, library, contract=contract)

    def inspect_only(self, case: Path, work: Path, output: Path) -> subprocess.CompletedProcess[str]:
        work.mkdir(parents=True, exist_ok=True)
        return subprocess.run(
            [sys.executable, str(RUNNER), "--input", str(case), "--work", str(work),
             "--output", str(output), "--inspect-only"],
            text=True, capture_output=True, env=ENV, cwd=self.base, timeout=30, check=False,
        )

    def install_decisions(self, case: Path, work: Path, decisions: object = DEFAULT_DECISIONS) -> None:
        destination = work / "decisions.json"
        if destination.exists():
            destination.unlink()
        if decisions is DEFAULT_DECISIONS:
            source = case / "decisions.json"
            if source.is_file():
                shutil.copy2(source, destination)
        else:
            write_json(destination, decisions)

    def apply_only(
        self,
        case: Path,
        work: Path,
        output: Path,
        *,
        office_preview: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        command = [sys.executable, str(RUNNER), "--input", str(case), "--work", str(work), "--output", str(output)]
        if office_preview:
            command.append("--office-preview")
        return subprocess.run(
            command, text=True, capture_output=True, env=ENV, cwd=self.base,
            timeout=120, check=False,
        )

    def run_pipeline(
        self,
        case: Path,
        work: Path,
        output: Path,
        decisions: object = DEFAULT_DECISIONS,
        *,
        office_preview: bool = False,
    ) -> tuple[subprocess.CompletedProcess[str], subprocess.CompletedProcess[str]]:
        inspected = self.inspect_only(case, work, output)
        self.assertEqual(inspected.returncode, 0, inspected.stdout + inspected.stderr)
        self.install_decisions(case, work, decisions)
        applied = self.apply_only(case, work, output, office_preview=office_preview)
        return inspected, applied

    def assert_exception_failed(self, proc: subprocess.CompletedProcess[str], output: Path) -> dict:
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn("Traceback (most recent call last)", proc.stderr)
        result_path = output / "result.json"
        self.assertTrue(result_path.is_file(), proc.stdout + proc.stderr)
        result = load_json(result_path)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result.get("artifacts"), {})
        self.assertEqual(result.get("change_records"), [])
        self.assertTrue(any(item.get("code") == "input_or_runtime_error" for item in result["uncertainty"]))
        self.assertFalse((output / "reference-management-bundle.zip").exists())
        return result

    def test_01_stale_manuscript_task_and_library_rejected_by_standard_runner(self) -> None:
        mutations = (
            ("manuscript", Path("materials/manuscript.md"), "\nStale manuscript mutation.\n"),
            ("task", Path("task.md"), "\nStale task mutation.\n"),
            ("library", Path("materials/library.bib"), "\n% stale library mutation\n"),
        )
        for label, relative, suffix in mutations:
            with self.subTest(input=label):
                case = self.copy_example("stale-" + label)
                work, output = self.base / (label + "-work"), self.base / (label + "-output")
                inspected = self.inspect_only(case, work, output)
                self.assertEqual(inspected.returncode, 0, inspected.stdout + inspected.stderr)
                before = load_json(work / "inspection.json")["input_fingerprint"]
                self.install_decisions(case, work)
                with (case / relative).open("a", encoding="utf-8") as handle:
                    handle.write(suffix)
                applied = self.apply_only(case, work, output)
                result = self.assert_exception_failed(applied, output)
                detail = result["uncertainty"][0]["detail"]
                self.assertIn("changed since inspection", detail)
                self.assertIn("rerun inspect", detail)
                self.assertEqual(load_json(work / "inspection.json")["input_fingerprint"], before)

    def test_02_unmatched_reference_is_never_mapped_by_library_order(self) -> None:
        entries = [refman.make_entry(
            "first_library_entry", "article",
            {"title": "Entirely Known Title", "author": "Doe, Jane", "year": "2024"},
            "ordered.bib", 1,
        )]
        refs = [{"number": 1, "block_id": "B0099", "text": "Nobody. An Unrelated Unmatched Reference. 1999."}]
        number_map, details, diagnostics = refman.map_references(entries, refs)
        self.assertEqual(number_map, {})
        self.assertEqual(details[0]["status"], "unresolved_no_match")
        self.assertIsNone(details[0]["entry_id"])
        self.assertEqual(details[0]["candidate_entry_ids"], [])
        self.assertIn("library order is never used", diagnostics[0])

    def test_03_fake_and_missing_evidence_quotes_are_rejected(self) -> None:
        for label in ("fake", "missing"):
            with self.subTest(quote=label):
                case = self.copy_example("evidence-" + label)
                decisions = load_json(case / "decisions.json")
                evidence = decisions["citation_insertions"][0]["evidence"]
                if label == "fake":
                    evidence["quote"] = "This fabricated quote is not present in the inspected title."
                else:
                    evidence.pop("quote")
                applied = self.run_pipeline(
                    case, self.base / (label + "-work"), self.base / (label + "-output"), decisions,
                )[1]
                result = self.assert_exception_failed(applied, self.base / (label + "-output"))
                self.assertIn("quote", result["uncertainty"][0]["detail"].lower())

    def test_04_null_options_and_unknown_nested_option_fail_cleanly(self) -> None:
        variants = (
            ("null", None),
            ("unknown-nested", {"formatting": {"citation_style": "author_date"}}),
        )
        for label, options in variants:
            with self.subTest(options=label):
                case = self.copy_example("options-" + label)
                decisions = load_json(case / "decisions.json")
                decisions["options"] = options
                work, output = self.base / (label + "-work"), self.base / (label + "-output")
                applied = self.run_pipeline(case, work, output, decisions)[1]
                result = self.assert_exception_failed(applied, output)
                error = result["uncertainty"][0]
                self.assertEqual(error["type"], "InputError")
                self.assertIn("options", error["detail"])

    def test_05_noop_required_insertion_and_verification_cannot_be_success(self) -> None:
        contract = {"required_actions": ["citation_insertion", "source_verification"]}
        case = self.single_entry_case("noop-required", contract=contract)
        # Deliberately claim both no-op actions completed; mechanical observations
        # must override these unsupported dispositions.
        decisions = {"action_dispositions": {
            "citation_insertion": {"status": "completed", "reason": "Unsupported claim of completed insertion"},
            "source_verification": {"status": "completed", "reason": "Unsupported claim of completed verification"},
        }}
        output = self.base / "noop-output"
        applied = self.run_pipeline(case, self.base / "noop-work", output, decisions)[1]
        self.assertEqual(applied.returncode, 0, applied.stdout + applied.stderr)
        result = load_json(output / "result.json")
        self.assertNotEqual(result["status"], "success")
        self.assertEqual(result["status"], "partial")
        coverage = result["action_coverage"]
        for action in ("citation_insertion", "source_verification"):
            self.assertTrue(coverage["actions"][action]["required"])
            self.assertEqual(coverage["actions"][action]["observed_status"], "blocked")
            self.assertEqual(coverage["actions"][action]["status"], "failed")
            self.assertEqual(coverage["actions"][action]["disposition_source"], "decision_conflict")
        self.assertEqual(set(coverage["unaddressed_required_actions"]), {"citation_insertion", "source_verification"})
        self.assertEqual(result["counts"]["citation_insertions"], 0)

    def test_06_valid_bibtex_prefix_plus_truncated_record_is_not_success(self) -> None:
        case = self.copy_example("truncated-bibtex")
        library_path = case / "materials" / "library.bib"
        valid_prefix = library_path.read_text(encoding="utf-8")
        library_path.write_text(valid_prefix + "\n@article{truncated,\n  title = {Unfinished Record}\n", encoding="utf-8")
        parsed, diagnostics = refman.parse_bibtex(library_path.read_text(encoding="utf-8"), "library.bib")
        self.assertEqual(len(parsed), 6)
        self.assertTrue(getattr(diagnostics, "fatal", False))
        self.assertIn("truncated_bibtex_record", {item["code"] for item in diagnostics.records})
        output = self.base / "truncated-output"
        inspected, applied = self.run_pipeline(case, self.base / "truncated-work", output)
        self.assertEqual(json.loads(inspected.stdout)["status"], "partial")
        self.assertNotEqual(applied.returncode, 0, applied.stdout + applied.stderr)
        self.assertNotIn("Traceback (most recent call last)", applied.stderr)
        result = load_json(output / "result.json")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["action_coverage"]["actions"]["format_conversion"]["status"], "failed")

    def test_07_unknown_ris_tag_on_cited_output_is_conversion_loss_partial(self) -> None:
        manuscript = (
            "A cited RIS claim[1].\n\n## References\n\n"
            "[1] Doe, Jane. RIS Private Field Title[J]. Synthetic Journal, 2024.\n"
        )
        ris = """TY  - JOUR
TI  - RIS Private Field Title
AU  - Doe, Jane
PY  - 2024
JO  - Synthetic Journal
ZZ  - private payload that must not vanish silently
ER  -
"""
        case = self.custom_case("ris-loss", manuscript, ris, library_name="library.ris")
        output = self.base / "ris-output"
        applied = self.run_pipeline(case, self.base / "ris-work", output, {})[1]
        self.assertEqual(applied.returncode, 0, applied.stdout + applied.stderr)
        result = load_json(output / "result.json")
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["counts"]["output_entries"], 1)
        losses = [item for item in result["uncertainty"] if item.get("code") == "conversion_loss_affects_output"]
        self.assertTrue(losses)
        self.assertEqual(losses[0].get("ledger_code"), "unknown_ris_field")
        self.assertIn("ZZ", losses[0].get("fields", []))
        self.assertIn("RIS Private Field Title", (output / "library.bib").read_text(encoding="utf-8"))

    def heading_move_case(self, name: str) -> Path:
        manuscript = """# Heading move fixture
## Alpha
Alpha body[1].
## Beta
Beta body[2].
### Beta detail
Detail retains beta[2].
## Appendix A
Appendix retains beta[2].
## References
[1] Alpha, Ann. Alpha Study Title[J]. Synthetic Journal, 2020. DOI: 10.1000/synthetic.alpha.
[2] Beta, Bob. Beta Study Title[J]. Synthetic Journal, 2021. DOI: 10.1000/synthetic.beta.
"""
        library = """@article{alpha2020,
  author = {Alpha, Ann}, title = {Alpha Study Title}, journal = {Synthetic Journal},
  year = {2020}, doi = {10.1000/synthetic.alpha}
}
@article{beta2021,
  author = {Beta, Bob}, title = {Beta Study Title}, journal = {Synthetic Journal},
  year = {2021}, doi = {10.1000/synthetic.beta}
}
"""
        return self.custom_case(name, manuscript, library)

    @staticmethod
    def block_id(inspection: dict, text: str) -> str:
        return next(block["id"] for block in inspection["manuscript"]["blocks"] if block["text"] == text)

    def test_08_heading_section_move_preserves_subsection_references_and_appendix(self) -> None:
        case = self.heading_move_case("heading-move")
        work, output = self.base / "heading-work", self.base / "heading-output"
        inspected = self.inspect_only(case, work, output)
        self.assertEqual(inspected.returncode, 0, inspected.stdout + inspected.stderr)
        inspection = load_json(work / "inspection.json")
        decisions = {"block_moves": [{
            "block_id": self.block_id(inspection, "## Beta"),
            "before_block_id": self.block_id(inspection, "## Alpha"),
            "reason": "Move the complete Beta heading section before Alpha",
        }]}
        self.install_decisions(case, work, decisions)
        applied = self.apply_only(case, work, output)
        self.assertEqual(applied.returncode, 0, applied.stdout + applied.stderr)
        result = load_json(output / "result.json")
        self.assertEqual(result["status"], "success", result["uncertainty"])
        text = (output / "manuscript.md").read_text(encoding="utf-8")
        self.assertLess(text.index("## Beta"), text.index("## Alpha"))
        self.assertLess(text.index("## Beta"), text.index("### Beta detail"))
        self.assertLess(text.index("### Beta detail"), text.index("## Alpha"))
        self.assertEqual(text.count("## Appendix A"), 1)
        self.assertEqual(text.count("## References"), 1)
        self.assertIn("Appendix retains beta[1].", text)
        self.assertIn("Alpha Study Title", text)
        self.assertIn("Beta Study Title", text)
        self.assertEqual(result["counts"]["output_entries"], 2)
        self.assertEqual(result["counts"]["block_moves"], 1)

    def test_09_nonheading_cross_section_move_is_rejected(self) -> None:
        case = self.heading_move_case("nonheading-move")
        work, output = self.base / "nonheading-work", self.base / "nonheading-output"
        inspected = self.inspect_only(case, work, output)
        self.assertEqual(inspected.returncode, 0, inspected.stdout + inspected.stderr)
        inspection = load_json(work / "inspection.json")
        decisions = {"block_moves": [{
            "block_id": self.block_id(inspection, "Alpha body[1]."),
            "before_block_id": self.block_id(inspection, "Beta body[2]."),
            "reason": "Unsafe nonheading cross-section move",
        }]}
        self.install_decisions(case, work, decisions)
        result = self.assert_exception_failed(self.apply_only(case, work, output), output)
        self.assertIn("non-heading block move", result["uncertainty"][0]["detail"])

    def apa_case(self, name: str) -> Path:
        manuscript = "Zulu result[@zulu2024].\nAlpha result[@alpha2023].\n"
        library = """@article{zulu2024,
  author = {Zulu, Zoe}, title = {Zulu Study}, journal = {Synthetic Journal}, year = {2024}
}
@article{alpha2023,
  author = {Alpha, Alice}, title = {Alpha Study}, journal = {Synthetic Journal}, year = {2023}
}
"""
        return self.custom_case(name, manuscript, library)

    def test_10_apa7_author_date_and_alphabetical_unnumbered_references(self) -> None:
        case = self.apa_case("apa-success")
        output = self.base / "apa-output"
        decisions = {"options": {"reference_format": "apa7", "citation_style": "author_date", "bibliography_scope": "cited"}}
        applied = self.run_pipeline(case, self.base / "apa-work", output, decisions)[1]
        self.assertEqual(applied.returncode, 0, applied.stdout + applied.stderr)
        result = load_json(output / "result.json")
        self.assertEqual(result["status"], "success", result["uncertainty"])
        manuscript = (output / "manuscript.md").read_text(encoding="utf-8")
        self.assertIn("Zulu result(Zulu, 2024).", manuscript)
        self.assertIn("Alpha result(Alpha, 2023).", manuscript)
        self.assertNotIn("[@", manuscript)
        references = (output / "references.md").read_text(encoding="utf-8")
        self.assertLess(references.index("Alpha, A."), references.index("Zulu, Z."))
        self.assertNotRegex(references, r"(?m)^\s*(?:\[\d+\]|\d+[.)])")
        change = next(item for item in result["change_records"] if item["action"] == "renumber_and_synchronize")
        self.assertEqual(change["alphabetical_order"], ["alpha2023", "zulu2024"])
        self.assertEqual(change["entry_number_map"], {})

    def test_11_numeric_apa7_is_rejected(self) -> None:
        case = self.apa_case("apa-numeric")
        output = self.base / "apa-numeric-output"
        decisions = {"options": {"reference_format": "apa7", "citation_style": "bracket"}}
        applied = self.run_pipeline(case, self.base / "apa-numeric-work", output, decisions)[1]
        result = self.assert_exception_failed(applied, output)
        self.assertIn("APA7 requires author_date", result["uncertainty"][0]["detail"])

    def verification_entry(self) -> dict:
        return refman.make_entry("verify2024", "article", {
            "doi": "10.1000/synthetic.verify", "title": "Synthetic Verification Title",
            "author": "Doe, Jane and Smith, John", "year": "2024",
            "journal": "Synthetic Journal", "volume": "12", "number": "3", "pages": "10--20",
        }, "synthetic.bib", 1)

    def test_12_mocked_empty_crossref_200_is_not_verified(self) -> None:
        for label, payload in (("zero-bytes", b""), ("empty-message", b'{"status":"ok","message":{}}')):
            with self.subTest(payload=label):
                with mock.patch.object(refman.urllib.request, "urlopen", return_value=FakeResponse(payload, 200)) as opened:
                    report = refman.verify_sources([self.verification_entry()], True)[0]
                opened.assert_called_once()
                self.assertNotEqual(report["status"], "verified_online")
                self.assertEqual(report["status"], "verification_error")
                self.assertIsNone(report["metadata_match"])

    def test_13_mocked_crossref_404_has_not_in_crossref_status(self) -> None:
        error = urllib.error.HTTPError(
            "https://api.crossref.org/works/10.1000%2Fsynthetic.verify", 404,
            "Not Found", hdrs=None, fp=io.BytesIO(b"synthetic missing"),
        )
        with mock.patch.object(refman.urllib.request, "urlopen", side_effect=error) as opened:
            report = refman.verify_sources([self.verification_entry()], True)[0]
        opened.assert_called_once()
        self.assertEqual(report["status"], "not_in_crossref")
        self.assertNotEqual(report["status"], "verified_online")
        self.assertIn("not proof", report["checks"][0])

    def test_14_requested_network_failure_yields_partial_result(self) -> None:
        case = self.single_entry_case("network-failure")
        work, output = self.base / "network-work", self.base / "network-output"
        refman.inspect_case(case, work)
        write_json(work / "decisions.json", {})
        with mock.patch.object(
            refman.urllib.request, "urlopen", side_effect=urllib.error.URLError("synthetic offline"),
        ) as opened:
            result = refman.apply_case(case, work, output, verify_online=True, office_preview=False)
        opened.assert_called_once()
        self.assertEqual(result["status"], "partial")
        verification = load_json(output / "verification.json")
        self.assertTrue(verification["online_requested"])
        self.assertEqual(verification["reports"][0]["status"], "online_unavailable")
        self.assertEqual(result["action_coverage"]["actions"]["source_verification"]["status"], "failed")
        self.assertTrue(any(
            item.get("code") == "source_verification" and item.get("status") == "online_unavailable"
            for item in result["uncertainty"]
        ))

    def test_15_crossref_author_container_and_page_mismatches_are_detected(self) -> None:
        message = {
            "DOI": "10.1000/synthetic.verify", "title": ["Synthetic Verification Title"],
            "author": [{"family": "Wrong", "given": "W."}],
            "issued": {"date-parts": [[2024]]}, "container-title": ["Wrong Journal"],
            "volume": "12", "issue": "3", "page": "99--100",
        }
        payload = json.dumps({"status": "ok", "message": message}).encode("utf-8")
        with mock.patch.object(refman.urllib.request, "urlopen", return_value=FakeResponse(payload)) as opened:
            report = refman.verify_sources([self.verification_entry()], True)[0]
        opened.assert_called_once()
        self.assertEqual(report["status"], "metadata_mismatch")
        self.assertFalse(report["metadata_match"])
        mismatches = {item["field"] for item in report["comparisons"] if item["status"] == "mismatch"}
        self.assertTrue({"author", "container", "pages"}.issubset(mismatches), report["comparisons"])

    def make_complex_docx_case(self, name: str) -> Path:
        """Build a valid minimal OPC fixture with rich, unchanged title nodes."""
        case = self.copy_example(name)
        for prefix, namespace in (("w", W_NS), ("r", R_NS), ("wp", WP_NS), ("a", A_NS), ("pic", PIC_NS)):
            ET.register_namespace(prefix, namespace)
        text = (case / "materials" / "manuscript.md").read_text(encoding="utf-8")
        root = ET.Element(f"{{{W_NS}}}document")
        body = ET.SubElement(root, f"{{{W_NS}}}body")
        for line_number, line in enumerate(text.splitlines()):
            paragraph = ET.SubElement(body, f"{{{W_NS}}}p")
            if line_number == 0:
                ET.SubElement(paragraph, f"{{{W_NS}}}bookmarkStart", {
                    f"{{{W_NS}}}id": "42", f"{{{W_NS}}}name": "SyntheticBookmark",
                })
                bold = ET.SubElement(paragraph, f"{{{W_NS}}}r")
                ET.SubElement(ET.SubElement(bold, f"{{{W_NS}}}rPr"), f"{{{W_NS}}}b")
                ET.SubElement(bold, f"{{{W_NS}}}t").text = "# "
                italic = ET.SubElement(paragraph, f"{{{W_NS}}}r")
                ET.SubElement(ET.SubElement(italic, f"{{{W_NS}}}rPr"), f"{{{W_NS}}}i")
                ET.SubElement(italic, f"{{{W_NS}}}t").text = "合成研究稿"
                hyperlink = ET.SubElement(paragraph, f"{{{W_NS}}}hyperlink", {f"{{{R_NS}}}id": "rIdHyper"})
                link_run = ET.SubElement(hyperlink, f"{{{W_NS}}}r")
                link_properties = ET.SubElement(link_run, f"{{{W_NS}}}rPr")
                ET.SubElement(link_properties, f"{{{W_NS}}}rStyle", {f"{{{W_NS}}}val": "Hyperlink"})
                drawing_run = ET.SubElement(paragraph, f"{{{W_NS}}}r")
                drawing = ET.fromstring(f"""
                    <w:drawing xmlns:w="{W_NS}" xmlns:r="{R_NS}" xmlns:wp="{WP_NS}"
                               xmlns:a="{A_NS}" xmlns:pic="{PIC_NS}">
                      <wp:inline distT="0" distB="0" distL="0" distR="0">
                        <wp:extent cx="9525" cy="9525"/>
                        <wp:docPr id="1" name="Synthetic drawing"/>
                        <a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">
                          <pic:pic>
                            <pic:nvPicPr><pic:cNvPr id="1" name="pixel.png"/><pic:cNvPicPr/></pic:nvPicPr>
                            <pic:blipFill><a:blip r:embed="rIdImage"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>
                            <pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="9525" cy="9525"/></a:xfrm>
                              <a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>
                          </pic:pic>
                        </a:graphicData></a:graphic>
                      </wp:inline>
                    </w:drawing>
                """)
                drawing_run.append(drawing)
                ET.SubElement(paragraph, f"{{{W_NS}}}bookmarkEnd", {f"{{{W_NS}}}id": "42"})
            else:
                run = ET.SubElement(paragraph, f"{{{W_NS}}}r")
                ET.SubElement(run, f"{{{W_NS}}}t").text = line
        ET.SubElement(body, f"{{{W_NS}}}sectPr")
        content_types = """<?xml version='1.0' encoding='UTF-8'?>
<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'>
<Default Extension='rels' ContentType='application/vnd.openxmlformats-package.relationships+xml'/>
<Default Extension='xml' ContentType='application/xml'/>
<Default Extension='png' ContentType='image/png'/>
<Override PartName='/word/document.xml' ContentType='application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml'/>
</Types>"""
        package_rels = """<?xml version='1.0' encoding='UTF-8'?>
<Relationships xmlns='http://schemas.openxmlformats.org/package/2006/relationships'>
<Relationship Id='rId1' Type='http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument' Target='word/document.xml'/>
</Relationships>"""
        document_rels = """<?xml version='1.0' encoding='UTF-8'?>
<Relationships xmlns='http://schemas.openxmlformats.org/package/2006/relationships'>
<Relationship Id='rIdHyper' Type='http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink' Target='https://example.invalid/synthetic' TargetMode='External'/>
<Relationship Id='rIdImage' Type='http://schemas.openxmlformats.org/officeDocument/2006/relationships/image' Target='media/image1.png'/>
</Relationships>"""
        # A valid 1x1 transparent PNG; no imaging package is needed.
        pixel = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        )
        docx = case / "materials" / "manuscript.docx"
        with zipfile.ZipFile(docx, "w") as archive:
            archive.writestr("word/document.xml", ET.tostring(root, encoding="utf-8", xml_declaration=True))
            archive.writestr("[Content_Types].xml", content_types)
            archive.writestr("_rels/.rels", package_rels)
            archive.writestr("word/_rels/document.xml.rels", document_rels)
            archive.writestr("word/media/image1.png", pixel)
        (case / "materials" / "manuscript.md").unlink()
        contract = load_json(case / "case.json")
        contract["manuscript"] = "materials/manuscript.docx"
        write_json(case / "case.json", contract)
        return case

    def test_16_docx_preserves_rich_unchanged_nodes_and_reports_real_preview(self) -> None:
        case = self.make_complex_docx_case("docx-rich")
        output = self.base / "docx-output"
        applied = self.run_pipeline(case, self.base / "docx-work", output, office_preview=True)[1]
        self.assertEqual(applied.returncode, 0, applied.stdout + applied.stderr)
        result = load_json(output / "result.json")
        source_docx = case / "materials" / "manuscript.docx"
        output_docx = output / "manuscript.docx"
        self.assertTrue(output_docx.is_file())
        with zipfile.ZipFile(source_docx) as source, zipfile.ZipFile(output_docx) as produced:
            source_root = ET.fromstring(source.read("word/document.xml"))
            output_root = ET.fromstring(produced.read("word/document.xml"))
            source_title = source_root.find(f".//{{{W_NS}}}body/{{{W_NS}}}p")
            output_title = output_root.find(f".//{{{W_NS}}}body/{{{W_NS}}}p")
            self.assertIsNotNone(source_title)
            self.assertIsNotNone(output_title)
            self.assertEqual(xml_signature(source_title), xml_signature(output_title))
            for local_name in ("b", "i", "hyperlink", "bookmarkStart", "bookmarkEnd", "drawing"):
                self.assertIsNotNone(output_title.find(f".//{{{W_NS}}}{local_name}"), local_name)
            for member in ("word/_rels/document.xml.rels", "word/media/image1.png", "[Content_Types].xml"):
                self.assertEqual(source.read(member), produced.read(member), member)
        preview = load_json(output / "audit" / "preview" / "preview.json")
        if preview["status"] == "completed":
            # A real LibreOffice/pdftoppm run must have produced actual files.
            self.assertGreaterEqual(preview.get("page_count", 0), 1)
            for relative in preview.get("files", []):
                self.assertTrue((output / relative).is_file(), relative)
            self.assertTrue(any(relative.endswith(".png") for relative in preview["files"]))
            self.assertEqual(result["status"], "success", result["uncertainty"])
        else:
            # Missing/failing renderers are explicit uncertainty, never a fake
            # success.  This branch is deterministic in its required contract.
            self.assertIn(preview["status"], {"unavailable", "failed"})
            self.assertEqual(result["status"], "partial")
            self.assertTrue(any(
                item.get("code") == "office_preview_" + preview["status"]
                for item in result["uncertainty"]
            ))

    def test_17_repeat_runs_have_deterministic_core_and_no_stale_packaging(self) -> None:
        case = self.copy_example("repeat-input")
        work1, output1 = self.base / "repeat-work-1", self.base / "repeat-output-1"
        work2, output2 = self.base / "repeat-work-2", self.base / "repeat-output-2"
        for work, output in ((work1, output1), (work2, output2)):
            inspected = self.inspect_only(case, work, output)
            self.assertEqual(inspected.returncode, 0, inspected.stdout + inspected.stderr)
            self.install_decisions(case, work)
        first = self.apply_only(case, work1, output1)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertEqual(load_json(output1 / "result.json")["status"], "success")

        output2.mkdir(parents=True)
        (output2 / "manuscript.docx").write_bytes(b"stale wrong-format artifact")
        (output2 / "orphan.txt").write_text("unmanaged stale content", encoding="utf-8")
        (output2 / "audit" / "preview").mkdir(parents=True)
        (output2 / "audit" / "preview" / "page-999.png").write_bytes(b"stale preview")
        with zipfile.ZipFile(output2 / "reference-management-bundle.zip", "w") as archive:
            archive.writestr("stale-success.txt", "must not survive")
        second = self.apply_only(case, work2, output2)
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertEqual(load_json(output2 / "result.json")["status"], "success")
        self.assertFalse((output2 / "manuscript.docx").exists())
        self.assertFalse((output2 / "audit" / "preview" / "page-999.png").exists())

        core = (
            "manuscript.md", "references.md", "library.bib", "library.ris", "changes.json",
            "verification.json", "coverage.json", "result.json", "audit/inspection.json", "audit/decisions.json",
        )
        for relative in core:
            self.assertEqual((output1 / relative).read_bytes(), (output2 / relative).read_bytes(), relative)
        with zipfile.ZipFile(output1 / "reference-management-bundle.zip") as first_zip, \
                zipfile.ZipFile(output2 / "reference-management-bundle.zip") as second_zip:
            names1, names2 = sorted(first_zip.namelist()), sorted(second_zip.namelist())
            self.assertEqual(names1, names2)
            self.assertNotIn("reference-management-bundle.zip", names2)
            self.assertNotIn("orphan.txt", names2)
            self.assertFalse(any("stale" in name or "page-999" in name for name in names2))
            for name in names2:
                self.assertEqual(first_zip.read(name), second_zip.read(name), name)
                self.assertEqual(second_zip.read(name), (output2 / name).read_bytes(), name)

    def test_18_dedup_1000_distinct_entries_avoids_all_pairs(self) -> None:
        count = 1000
        entries = []
        # Every id, DOI and full title is distinct.  Only 500 deliberately
        # blocked pairs share an author/year and normalized title prefix.
        for index in range(count):
            pair, variant = divmod(index, 2)
            title = f"Shared title {pair:04d} with a sufficiently long common tail variant {variant}"
            entries.append(refman.make_entry(
                f"entry_{index:04d}", "article", {
                    "title": title, "author": f"Author{pair:04d}, A", "year": "2024",
                    "doi": f"10.1000/synthetic.dedup.{index:04d}",
                }, "generated.bib", index + 1,
            ))
        self.assertEqual(len({entry["id"] for entry in entries}), count)
        self.assertEqual(len({entry["fields"]["title"] for entry in entries}), count)
        with mock.patch.object(
            refman.difflib, "SequenceMatcher", wraps=refman.difflib.SequenceMatcher,
        ) as sequence_matcher:
            candidates = refman.dedup_candidates(entries)
        all_pairs = count * (count - 1) // 2
        self.assertEqual(len(candidates), count // 2)
        self.assertEqual(sequence_matcher.call_count, count // 2)
        self.assertLess(sequence_matcher.call_count, all_pairs)

    def test_19_numeric_ranges_and_superscript_grouping(self) -> None:
        self.assertEqual(refman.expand_numbers("1-3,5，7–9"), [1, 2, 3, 5, 7, 8, 9])
        numbers = [11, 3, 1, 2, 2, 6, 5, 9, 10]
        self.assertEqual(refman.format_citation(numbers), "[1-3,5,6,9-11]")
        self.assertEqual(refman.format_citation(numbers, "superscript"), "<sup>[1-3,5,6,9-11]</sup>")
        self.assertEqual(refman.format_citation([2, 1], "superscript"), "<sup>[1,2]</sup>")

    def test_20_failure_rerun_cannot_reuse_previous_success_bundle(self) -> None:
        case = self.copy_example("failure-rerun")
        work, output = self.base / "rerun-work", self.base / "rerun-output"
        inspected = self.inspect_only(case, work, output)
        self.assertEqual(inspected.returncode, 0, inspected.stdout + inspected.stderr)
        self.install_decisions(case, work)
        first = self.apply_only(case, work, output)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertEqual(load_json(output / "result.json")["status"], "success")
        bundle = output / "reference-management-bundle.zip"
        self.assertTrue(bundle.is_file())
        with zipfile.ZipFile(bundle) as archive:
            self.assertEqual(json.loads(archive.read("result.json"))["status"], "success")

        decisions = load_json(case / "decisions.json")
        decisions["options"] = {"unknown_nested": {"enabled": True}}
        self.install_decisions(case, work, decisions)
        second = self.apply_only(case, work, output)
        result = self.assert_exception_failed(second, output)
        self.assertNotEqual(result["status"], "success")
        self.assertFalse(bundle.exists(), "failed rerun exposed the previous success bundle")
        self.assertFalse((output / "manuscript.md").exists())
        self.assertFalse((output / "library.bib").exists())
        self.assertEqual(result["change_records"], [])


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(stream=sys.stderr, verbosity=2).run(suite)
    failure_rows = [
        {"kind": kind, "test": test.id(), "detail": detail}
        for kind, records in (("failure", result.failures), ("error", result.errors))
        for test, detail in records
    ]
    # A subTest can contribute several failure records for one test method;
    # pass/fail counts therefore use unique test IDs, not raw record counts.
    failed_tests = {test.id() for test, _detail in result.failures + result.errors}
    skipped_tests = {test.id() for test, _reason in result.skipped}
    incomplete_tests = failed_tests | skipped_tests
    summary = {
        "synthetic": True,
        "official_test": False,
        "counts": {
            "total": result.testsRun,
            "passed": result.testsRun - len(incomplete_tests),
            "failed": len(failed_tests),
            "failures": len(result.failures),
            "errors": len(result.errors),
            "skipped": len(skipped_tests),
        },
        "failures": failure_rows,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())

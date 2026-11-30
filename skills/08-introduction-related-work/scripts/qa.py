#!/usr/bin/env python3
"""Independent deterministic QA for claim citations, evidence, gaps, anchors and contract."""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path
from typing import Any

from common import (
    InputError, STANDARD_RESULT_FIELDS, build_anchor_registry, classify_anchor,
    discover_materials, load_case, load_json, norm, read_text, verify_excerpt,
    write_json,
)
from render import load_plan

KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:+-]{0,127}$")
CLAIM_TYPES = {"literature_fact", "author_judgment", "own_method", "own_result", "pending_evidence"}
CANONICAL = {
    "background": r"研究背景|引言|introduction|background",
    "related_work": r"相关工作|related\s+work|literature\s+review",
    "gap": r"研究空白|研究缺口|research\s+gap|knowledge\s+gap|research\s+needs?",
    "contributions": r"贡献|contributions?",
}
VAGUE = ["近年来受到广泛关注", "越来越受到重视", "具有重要意义", "具有十分重要的意义", "相关研究很多", "研究较少"]
STRONG = ["首次", "首创", "最优", "最佳", "领先", "完全解决", "彻底解决", "显著优于", "大幅提升", "填补空白", "显著"]


def citations(text: str) -> set[str]:
    found: set[str] = set()
    for bracket in re.findall(r"\[([^\]\n]*@[A-Za-z0-9_:.+-]+[^\]\n]*)\]", text):
        found.update(re.findall(r"@([A-Za-z0-9_:.+-]+)", bracket))
    for group in re.findall(r"\\cite\w*\s*\{([^}]*)\}", text):
        found.update(k.strip() for k in group.split(",") if k.strip())
    return found


def plain(text: str) -> str:
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"\[[^\]\n]*@[A-Za-z0-9_:.+-]+[^\]\n]*\]", "", text)
    text = re.sub(r"\\cite\w*\s*\{[^}]*\}", "", text)
    return norm(text)


def headings(manuscript: str) -> list[dict[str, Any]]:
    return [{"level": len(m.group(1)), "title": m.group(2).strip(), "start": m.start(), "end": m.end()}
            for m in re.finditer(r"^(#{1,6})\s+(.+?)\s*$", manuscript, re.M)]


def section_texts(manuscript: str) -> dict[str, str]:
    heads = headings(manuscript)
    result: dict[str, str] = {}
    for index, head in enumerate(heads):
        end = len(manuscript)
        for later in heads[index + 1:]:
            if later["level"] <= head["level"]:
                end = later["start"]
                break
        for name, pattern in CANONICAL.items():
            if re.search(pattern, head["title"], re.I):
                result.setdefault(name, manuscript[head["end"]:end])
    return result


def anchor_text(anchor: str, manuscripts: list[str]) -> bool:
    return any(anchor in text for text in manuscripts)


def validate(input_dir: Path, work: Path, output: Path) -> dict[str, Any]:
    case, _task = load_case(input_dir)
    records = discover_materials(case, input_dir, work)
    plan, plan_exists = load_plan(work)
    result_path = output / "result.json"
    result = load_json(result_path) if result_path.is_file() else {}
    manuscript_name = result.get("artifacts", {}).get("manuscript", "manuscript.md")
    manuscript_path = output / manuscript_name
    manuscript = read_text(manuscript_path) if manuscript_path.is_file() else ""
    issues: list[dict[str, Any]] = []

    def add(code: str, message: str, severity: str = "error", **context: Any) -> None:
        issues.append({"code": code, "severity": severity, "message": message, **context})

    if not plan_exists:
        add("writing_plan_missing", "No writing plan; claim and evidence coverage cannot be established.")
    if not (work / "manuscript.md").is_file():
        add("draft_missing", "No agent-authored work/manuscript.md; only the explicit partial scaffold is available.")
    if not manuscript:
        add("manuscript_missing", "No editable manuscript was rendered.")

    # Source identity and metadata must match a local excerpt, not just look plausible.
    sources: dict[str, dict[str, Any]] = {}
    source_report: list[dict[str, Any]] = []
    for index, original in enumerate(plan["sources"]):
        source = copy.deepcopy(original)
        key = str(source.get("citation_key", ""))
        if not KEY_RE.fullmatch(key):
            add("invalid_citation_key", f"Invalid or missing citation key at sources[{index}].", source_index=index)
            continue
        if key in sources:
            add("duplicate_citation_key", f"Duplicate citation key: {key}", citation_key=key)
            continue
        sources[key] = source
        metadata_problems = []
        for field in ("title", "authors", "year", "venue", "source_path", "locator", "metadata_excerpt"):
            if not source.get(field):
                metadata_problems.append(f"missing {field}")
        evidence = {"source_path": source.get("source_path"), "text_path": source.get("text_path"),
                    "locator": source.get("locator"), "excerpt": source.get("metadata_excerpt", "")}
        matched, detail = verify_excerpt(evidence, records, input_dir, work)
        if not matched:
            metadata_problems.append(detail)
        excerpt = norm(source.get("metadata_excerpt"))
        excerpt_folded = excerpt.casefold()
        if source.get("title") and norm(source["title"]).casefold() not in excerpt_folded:
            metadata_problems.append("title differs from metadata_excerpt")
        if source.get("year") and not re.search(r"(?<!\d)" + re.escape(str(source["year"])) + r"(?!\d)", excerpt):
            metadata_problems.append("year differs from metadata_excerpt")
        for author in source.get("authors", []) if isinstance(source.get("authors"), list) else []:
            if norm(author).casefold() not in excerpt_folded:
                metadata_problems.append(f"author differs from metadata_excerpt: {author}")
        if source.get("authors") and not isinstance(source.get("authors"), list):
            metadata_problems.append("authors must be a list")
        if source.get("venue") and norm(source["venue"]).casefold() not in excerpt_folded:
            metadata_problems.append("venue differs from metadata_excerpt")
        if source.get("doi") and not re.fullmatch(r"10\.\d{4,9}/\S+", str(source["doi"]), re.I):
            metadata_problems.append("invalid DOI syntax")
        if source.get("doi") and str(source["doi"]).casefold() not in excerpt_folded:
            metadata_problems.append("DOI differs from metadata_excerpt")
        if source.get("url") and not re.match(r"https?://", str(source["url"])):
            metadata_problems.append("URL must use HTTP(S)")
        if metadata_problems:
            for problem in metadata_problems:
                add("metadata_mismatch" if "differs" in problem else "metadata_unverified",
                    f"{key}: {problem}", citation_key=key)
        source["verification"] = {"metadata_source_match": "fail" if metadata_problems else "pass",
                                  "online_verification": "not_checked", "detail": "; ".join(metadata_problems) if metadata_problems else detail}
        source_report.append(source)

    # Anchor registry is derived from source text. Optional custom anchors require their own exact excerpt.
    registry_list = build_anchor_registry(records, input_dir, work)
    registry = {a["anchor"]: a for a in registry_list}
    custom_anchors = plan.get("anchors", [])
    if not isinstance(custom_anchors, list):
        add("invalid_anchor_registry", "plan.anchors must be a list")
        custom_anchors = []
    for item in custom_anchors:
        if not isinstance(item, dict) or not item.get("anchor"):
            add("invalid_anchor", "Each custom anchor needs an anchor, source evidence and kind")
            continue
        ok, detail = verify_excerpt(item, records, input_dir, work)
        if not ok:
            add("anchor_evidence_mismatch", f"{item.get('anchor')}: {detail}")
            continue
        registry[str(item["anchor"])] = {"anchor": item["anchor"], "kind": item.get("kind") or classify_anchor(str(item["anchor"]), item["excerpt"]),
                                          "source_path": item["source_path"], "excerpt": norm(item["excerpt"])}

    blocks = [b for b in re.split(r"\n\s*\n", manuscript) if norm(b)]
    claim_blocks: dict[str, list[str]] = {}
    unknown_claim_markers = []
    for block in blocks:
        markers = re.findall(r"<!--\s*claim:([A-Za-z0-9_.:-]+)\s*-->", block)
        if len(markers) > 1:
            add("multiple_claims_per_block", "Use one claim anchor per paragraph/block for deterministic citation binding.", markers=markers)
        for marker in markers:
            claim_blocks.setdefault(marker, []).append(block)
        if citations(block) and not markers:
            add("citation_without_claim_anchor", "A cited block has no claim anchor; the evidence matrix cannot bind it.", excerpt=norm(block)[:240])

    claims: dict[str, dict[str, Any]] = {}
    verified_evidence: set[tuple[str, int]] = set()
    for index, claim in enumerate(plan["claims"]):
        claim_id = str(claim.get("claim_id", ""))
        if not claim_id:
            add("claim_id_missing", f"claims[{index}] has no claim_id")
            continue
        if claim_id in claims:
            add("duplicate_claim_id", f"Duplicate claim_id: {claim_id}", claim_id=claim_id)
            continue
        claims[claim_id] = claim
        kind = claim.get("claim_type")
        if kind not in CLAIM_TYPES:
            add("claim_type_invalid", f"{claim_id}: unsupported claim_type {kind!r}", claim_id=claim_id)
        if not norm(claim.get("statement")):
            add("claim_statement_missing", f"{claim_id}: statement is empty", claim_id=claim_id)
        located = claim_blocks.get(claim_id, [])
        if len(located) != 1:
            add("claim_anchor_missing", f"{claim_id}: expected exactly one manuscript claim anchor, found {len(located)}", claim_id=claim_id)
            continue
        block = located[0]
        if norm(claim.get("statement")) and norm(claim["statement"]) not in plain(block):
            add("claim_statement_mismatch", f"{claim_id}: plan statement is not verbatim in the manuscript block", claim_id=claim_id)
        declared = set(claim.get("citation_keys", [])) if isinstance(claim.get("citation_keys", []), list) else set()
        actual = citations(block)
        for key in sorted(declared | actual):
            if key not in sources:
                add("citation_source_missing", f"{claim_id}: citation key {key} has no source record", claim_id=claim_id, citation_key=key)
        if declared != actual:
            add("claim_citation_mismatch", f"{claim_id}: declared keys {sorted(declared)} differ from block keys {sorted(actual)}", claim_id=claim_id)
        if kind == "literature_fact" and not declared:
            add("literature_claim_uncited", f"{claim_id}: literature fact has no citation", claim_id=claim_id)
        if kind == "author_judgment" and "[作者判断]" not in block and "[author judgment]" not in block.lower():
            add("author_judgment_unmarked", f"{claim_id}: author judgment needs an explicit marker", claim_id=claim_id)
        if kind == "pending_evidence" and "[待补证据]" not in block and "[evidence needed]" not in block.lower():
            add("pending_evidence_unmarked", f"{claim_id}: pending evidence needs an explicit marker", claim_id=claim_id)
        evidence_list = claim.get("evidence", [])
        if not isinstance(evidence_list, list):
            add("evidence_list_invalid", f"{claim_id}: evidence must be a list", claim_id=claim_id)
            evidence_list = []
        if kind in {"literature_fact", "own_method", "own_result"} and not evidence_list:
            add("evidence_missing", f"{claim_id}: {kind} requires exact source evidence", claim_id=claim_id)
        if kind == "literature_fact" and not norm(claim.get("support_note")):
            add("support_note_missing", f"{claim_id}: explain how each excerpt supports the claim", claim_id=claim_id)
        for e_index, evidence in enumerate(evidence_list):
            if not isinstance(evidence, dict):
                add("evidence_invalid", f"{claim_id}: evidence[{e_index}] is not an object", claim_id=claim_id)
                continue
            ok, detail = verify_excerpt(evidence, records, input_dir, work)
            if not ok:
                add("evidence_not_matched", f"{claim_id}: {detail}", claim_id=claim_id)
            else:
                verified_evidence.add((claim_id, e_index))
            evidence_key = evidence.get("citation_key")
            if kind == "literature_fact":
                if evidence_key not in declared:
                    add("evidence_citation_mismatch", f"{claim_id}: evidence citation_key {evidence_key!r} is not declared", claim_id=claim_id)
                elif evidence_key in sources and evidence.get("source_path") != sources[evidence_key].get("source_path"):
                    add("evidence_citation_mismatch", f"{claim_id}: evidence for {evidence_key} points to a different source", claim_id=claim_id)
        if kind == "literature_fact":
            for key in sorted(declared):
                if not any(isinstance(e, dict) and e.get("citation_key") == key and (claim_id, e_i) in verified_evidence
                           for e_i, e in enumerate(evidence_list)):
                    add("claim_evidence_missing", f"{claim_id}: no verified excerpt for {key}", claim_id=claim_id, citation_key=key)

    for marker in claim_blocks:
        if marker not in claims and not marker.startswith("PENDING-"):
            unknown_claim_markers.append(marker)
            add("unknown_claim_anchor", f"Manuscript claim anchor {marker} is absent from writing_plan", claim_id=marker)

    # Related-work groups must compare works on shared dimensions rather than list summaries.
    group_ids: set[str] = set()
    for group in plan["groups"]:
        group_id = str(group.get("group_id", ""))
        if not group_id or group_id in group_ids:
            add("group_id_invalid", f"Missing or duplicate group_id: {group_id!r}")
            continue
        group_ids.add(group_id)
        if group.get("group_type") not in {"problem", "method", "technical_route"}:
            add("group_type_invalid", f"{group_id}: group by problem, method or technical_route", group_id=group_id)
        if not group.get("comparison_dimensions") or not norm(group.get("comparison")):
            add("group_comparison_missing", f"{group_id}: shared dimensions and a cross-work comparison are required", group_id=group_id)
        ids = group.get("claim_ids", [])
        keys: set[str] = set()
        for claim_id in ids:
            if claim_id not in claims:
                add("group_claim_unknown", f"{group_id}: unknown claim {claim_id}", group_id=group_id)
            elif claims[claim_id].get("section") != "related_work":
                add("group_claim_section", f"{group_id}: {claim_id} is not labeled related_work", group_id=group_id)
            else:
                keys.update(claims[claim_id].get("citation_keys", []))
        if len(ids) < 2 or len(keys) < 2:
            add("group_not_comparative", f"{group_id}: compare at least two cited works/claims", group_id=group_id)
        if not re.search(r"<!--\s*group:" + re.escape(group_id) + r"\s*-->", manuscript):
            add("group_anchor_missing", f"{group_id}: manuscript group anchor missing", group_id=group_id)
        if norm(group.get("comparison")) and norm(group["comparison"]) not in plain(manuscript):
            add("group_comparison_not_in_manuscript", f"{group_id}: comparison is not verbatim in manuscript", group_id=group_id)

    contribution_ids = {str(c.get("contribution_id")) for c in plan["contributions"]}
    gaps: set[str] = set()
    for gap in plan["gaps"]:
        gap_id = str(gap.get("gap_id", ""))
        if not gap_id or gap_id in gaps:
            add("gap_id_invalid", f"Missing or duplicate gap_id: {gap_id!r}")
            continue
        gaps.add(gap_id)
        if gap.get("gap_type") not in {"common_limitation", "uncovered_scenario", "conflict"}:
            add("gap_type_invalid", f"{gap_id}: unsupported gap type", gap_id=gap_id)
        basis = gap.get("basis_claim_ids", [])
        if not basis:
            add("gap_without_evidence", f"{gap_id}: no cited basis claims", gap_id=gap_id)
        keys: set[str] = set()
        for claim_id in basis:
            claim = claims.get(claim_id)
            if not claim:
                add("gap_basis_unknown", f"{gap_id}: unknown basis claim {claim_id}", gap_id=gap_id)
            elif claim.get("claim_type") != "literature_fact" or not claim.get("citation_keys"):
                add("gap_without_evidence", f"{gap_id}: basis {claim_id} is not a cited literature fact", gap_id=gap_id)
            else:
                keys.update(claim.get("citation_keys", []))
        if gap.get("gap_type") == "conflict" and (len(basis) < 2 or len(keys) < 2):
            add("gap_conflict_needs_two_sources", f"{gap_id}: conflict needs two cited claims from at least two sources", gap_id=gap_id)
        if not norm(gap.get("inference")) or not norm(gap.get("scope_limit")):
            add("gap_chain_incomplete", f"{gap_id}: inference and scope_limit are required", gap_id=gap_id)
        for contribution_id in gap.get("response_contribution_ids", []):
            if contribution_id not in contribution_ids:
                add("gap_response_unknown", f"{gap_id}: unknown response contribution {contribution_id}", gap_id=gap_id)
        marker = re.search(r"<!--\s*gap:" + re.escape(gap_id) + r"\s*-->", manuscript)
        if not marker:
            add("gap_anchor_missing", f"{gap_id}: manuscript gap anchor missing", gap_id=gap_id)
        elif norm(gap.get("statement")) not in plain(manuscript[manuscript.rfind("\n\n", 0, marker.start()) + 2: manuscript.find("\n\n", marker.end()) if manuscript.find("\n\n", marker.end()) >= 0 else len(manuscript)]):
            add("gap_statement_mismatch", f"{gap_id}: statement is not verbatim in the anchored block", gap_id=gap_id)

    seen_contributions: set[str] = set()
    for item in plan["contributions"]:
        cid = str(item.get("contribution_id", ""))
        if not cid or cid in seen_contributions:
            add("contribution_id_invalid", f"Missing or duplicate contribution_id: {cid!r}")
            continue
        seen_contributions.add(cid)
        claim = claims.get(str(item.get("claim_id")))
        if not claim:
            add("contribution_claim_unknown", f"{cid}: unknown contribution claim", contribution_id=cid)
        elif claim.get("claim_type") not in {"own_method", "own_result"}:
            add("contribution_claim_type", f"{cid}: contribution claim must be own_method or own_result", contribution_id=cid)
        method = registry.get(str(item.get("method_anchor")))
        if not method:
            add("contribution_method_anchor_missing", f"{cid}: method anchor is absent from actual materials", contribution_id=cid)
        elif method["kind"] not in {"method", "page"}:
            add("contribution_method_anchor_type", f"{cid}: method anchor is not a method section", contribution_id=cid)
        evidence_anchors = item.get("evidence_anchors", [])
        if not evidence_anchors:
            add("contribution_without_result_anchor", f"{cid}: no figure/table/result anchor", contribution_id=cid)
        for anchor in evidence_anchors:
            record = registry.get(str(anchor))
            if not record:
                add("contribution_result_anchor_missing", f"{cid}: unknown evidence anchor {anchor}", contribution_id=cid)
            elif record["kind"] not in {"figure", "table", "result", "page"}:
                add("contribution_result_anchor_type", f"{cid}: {anchor} is not a figure/table/result anchor", contribution_id=cid)
        if not norm(item.get("scope")):
            add("contribution_scope_missing", f"{cid}: state the supported scope", contribution_id=cid)
        marker = re.search(r"<!--\s*contribution:" + re.escape(cid) + r"\s*-->", manuscript)
        if not marker:
            add("contribution_anchor_missing", f"{cid}: manuscript contribution anchor missing", contribution_id=cid)
        elif norm(item.get("statement")) not in plain(manuscript):
            add("contribution_statement_mismatch", f"{cid}: statement is not verbatim in manuscript", contribution_id=cid)
        if item.get("contribution_type") == "experiment" and claim and claim.get("claim_type") != "own_result":
            add("contribution_result_type", f"{cid}: experiment contribution must map to own_result", contribution_id=cid)
        if item.get("contribution_type") == "method" and claim and claim.get("claim_type") != "own_method":
            add("contribution_method_type", f"{cid}: method contribution must map to own_method", contribution_id=cid)

    # Required sections must contain the corresponding traceable structures, not just headings.
    sections = section_texts(manuscript)
    required = ["background", "related_work", "gap", "contributions"]
    for name in required:
        if name not in sections:
            add("required_section_missing", f"Missing required section: {name}", section=name)
        elif not norm(plain(sections[name])):
            add("required_section_empty", f"Required section has no content: {name}", section=name)
    if "background" in sections and "<!-- claim:" not in sections["background"]:
        add("background_claims_missing", "Background has no claim-bound evidence or explicit judgment", section="background")
    if "related_work" in sections and not re.search(r"<!--\s*group:", sections["related_work"]):
        add("related_work_group_missing", "Related work has no group anchor", section="related_work")
    if "gap" in sections and not re.search(r"<!--\s*gap:", sections["gap"]):
        add("gap_section_anchor_missing", "Research-gap section has no derivation anchor", section="gap")
    if "contributions" in sections and not re.search(r"<!--\s*contribution:", sections["contributions"]):
        add("contribution_section_anchor_missing", "Contribution section has no alignment anchor", section="contributions")

    # Flag formulaic background and overstrength; only explicit claim-level supporting evidence can waive the latter.
    for block in blocks:
        for phrase in VAGUE:
            if phrase in block:
                add("vague_background", f"Formulaic/unsupported phrase requires replacement with a specific sourced claim: {phrase}", excerpt=norm(block)[:240])
        for phrase in STRONG:
            if phrase in block:
                markers = re.findall(r"<!--\s*claim:([A-Za-z0-9_.:-]+)\s*-->", block)
                supported = any(claims.get(m, {}).get("strength_supported") is True and
                                (claims[m].get("evidence") or claims[m].get("claim_type") == "own_result") for m in markers)
                if not supported:
                        add("overstrength_claim", f"Strong claim lacks claim-level strength_supported evidence: {phrase}", excerpt=norm(block)[:240])

    # Contract preservation and requested extra sections/artifacts.
    contract = case.get("output_contract", {})
    for key, value in contract.items():
        if key not in STANDARD_RESULT_FIELDS and result.get(key) != value:
            add("contract_field_not_preserved", f"Top-level contract field changed: {key}", field=key)
    if result.get("output_contract") != contract:
        add("contract_snapshot_mismatch", "output_contract snapshot differs from input")
    extra_sections = contract.get("required_sections", [])
    if isinstance(extra_sections, list):
        for section in extra_sections:
            if section in CANONICAL:
                continue
            if not any(str(section).casefold() in h["title"].casefold() for h in headings(manuscript)):
                add("contract_section_missing", f"Contract-required section heading not found: {section}", section=str(section))
    required_artifacts = contract.get("required_artifacts", [])
    if isinstance(required_artifacts, list):
        available = set(result.get("artifacts", {}).values()) | set(result.get("artifacts", {})) | {"result.json", "qa_report.json", "change_records.json"}
        for item in required_artifacts:
            if str(item) not in available:
                add("contract_artifact_missing", f"Contract-required artifact missing: {item}", artifact=str(item))
    style = str(contract.get("citation_style", "pandoc")).lower()
    if style not in {"pandoc", "markdown", "latex", "cite"}:
        add("contract_citation_style_unsupported", f"Deterministic citation QA supports pandoc/markdown or latex, not {style}")

    errors = [x for x in issues if x["severity"] == "error"]
    warnings = [x for x in issues if x["severity"] != "error"]
    return {
        "status": "fail" if errors else "pass",
        "synthetic": bool(case.get("synthetic", False)),
        "official_test": False,
        "errors": errors,
        "warnings": warnings,
        "sources": source_report,
        "checks": {
            "citation_keys": len(sources), "claims": len(claims), "claim_anchors": len(claim_blocks),
            "groups": len(group_ids), "gaps": len(gaps), "contributions": len(seen_contributions),
            "anchors": len(registry), "required_sections": required,
            "contract_fields_preserved": not any(x["code"].startswith("contract_") for x in errors),
        },
        "limits": [
            "Exact excerpt and locator matching prove textual provenance only; a person/agent must still judge semantic entailment.",
            "Claim types and strength_supported are author/agent declarations checked for structure, not independent scientific validation.",
            "Phrase screening is deliberately conservative and can false-positive on legitimate technical usage.",
            "No online DOI existence or bibliographic database verification is performed.",
        ],
    }


def finalize(output: Path, result: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    existing = result.get("uncertainty", [])
    combined = []
    seen = set()
    for item in existing + report["errors"] + report["warnings"]:
        marker = json.dumps(item, ensure_ascii=False, sort_keys=True)
        if marker not in seen:
            seen.add(marker)
            combined.append(item)
    result["sources"] = report["sources"]
    result["uncertainty"] = combined
    result["status"] = "partial" if report["errors"] else "success"
    result["qa"] = {"status": report["status"], "errors": len(report["errors"]), "warnings": len(report["warnings"]),
                    "report": "qa_report.json", "official_test": False}
    result.setdefault("counts", {}).update({"qa_errors": len(report["errors"]), "qa_warnings": len(report["warnings"])})
    result.setdefault("artifacts", {}).update({"qa_report": "qa_report.json", "change_records": "change_records.json"})
    changes = result.get("change_records", [])
    changes.append({"sequence": len(changes) + 1, "action": "independent_deterministic_qa",
                    "status": report["status"], "errors": len(report["errors"]), "warnings": len(report["warnings"])})
    result["change_records"] = changes
    write_json(output / "qa_report.json", report)
    write_json(output / "change_records.json", changes)
    write_json(output / "result.json", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("/input"))
    parser.add_argument("--work", type=Path, default=Path("/app/work"))
    parser.add_argument("--output", type=Path, default=Path("/app/output"))
    args = parser.parse_args()
    try:
        report = validate(args.input, args.work, args.output)
        result = load_json(args.output / "result.json")
        final = finalize(args.output, result, report)
        print(json.dumps({"phase": "qa", "status": final["status"], "errors": len(report["errors"]),
                          "warnings": len(report["warnings"])}, ensure_ascii=False))
        return 1 if report["errors"] else 0
    except (InputError, OSError, ValueError, KeyError) as exc:
        print(f"ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

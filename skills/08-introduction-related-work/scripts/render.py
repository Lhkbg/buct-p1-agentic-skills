#!/usr/bin/env python3
"""Render an agent-authored draft and its audit views; this module writes no new facts."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from common import (
    InputError, base_result, digest_bytes, empty_plan, load_case, load_json,
    norm, read_text, safe_name, scaffold, text_digest, write_json,
)


def md_cell(value: Any) -> str:
    if isinstance(value, list):
        value = "; ".join(str(v) for v in value)
    return norm(value).replace("|", "\\|")


def load_plan(work: Path) -> tuple[dict[str, Any], bool]:
    path = work / "writing_plan.json"
    if not path.is_file():
        return empty_plan(), False
    plan = load_json(path)
    if not isinstance(plan, dict):
        raise InputError("writing_plan.json must be an object")
    for key in ("sources", "claims", "groups", "gaps", "contributions"):
        plan.setdefault(key, [])
        if not isinstance(plan[key], list) or any(not isinstance(x, dict) for x in plan[key]):
            raise InputError(f"writing_plan.{key} must be a list of objects")
    return plan, True


def render_references(plan: dict[str, Any]) -> str:
    lines = ["# 引用与来源", "", "以下条目仅转写 writing_plan 中已提供的字段；本地核对状态见 result.json，未提供字段不作猜测。", ""]
    if not plan["sources"]:
        lines.append("[待补证据] 未提供文献来源。")
    for source in plan["sources"]:
        key = source.get("citation_key", "MISSING-KEY")
        authors = "; ".join(str(a) for a in source.get("authors", [])) or "[未提供作者]"
        year = source.get("year") or "[未提供年份]"
        title = source.get("title") or "[未提供题名]"
        venue = source.get("venue") or "[未提供来源]"
        lines.append(f"## `{key}` <!-- ref:{key} -->")
        lines.append("")
        lines.append(f"{authors} ({year}). {title}. {venue}.")
        identifiers = []
        if source.get("doi"):
            identifiers.append("DOI: " + str(source["doi"]))
        if source.get("url"):
            identifiers.append("URL: " + str(source["url"]))
        if identifiers:
            lines.append("; ".join(identifiers) + ".")
        lines.append(f"本地来源：`{source.get('source_path', '')}#{source.get('locator', '')}`。")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_evidence(plan: dict[str, Any]) -> str:
    lines = ["# 论断—证据矩阵", "", "类型仅区分文献事实、作者判断、本文方法/结果和待补证据；摘录匹配不等于语义支持已由机器证明。", "",
             "| claim_id | 章节 | 类型 | 具体论断 | 引文键 | 来源定位与摘录 | 支持说明 |",
             "|---|---|---|---|---|---|---|"]
    for claim in plan["claims"]:
        evidence = []
        for item in claim.get("evidence", []):
            evidence.append(f"{item.get('source_path', '')}#{item.get('locator', '')}: {item.get('excerpt', '')}")
        lines.append("| " + " | ".join([
            md_cell(claim.get("claim_id")), md_cell(claim.get("section")), md_cell(claim.get("claim_type")),
            md_cell(claim.get("statement")), md_cell(claim.get("citation_keys", [])), md_cell(evidence),
            md_cell(claim.get("support_note")),
        ]) + " |")
    return "\n".join(lines) + "\n"


def render_groups(plan: dict[str, Any], claims: dict[str, dict[str, Any]]) -> str:
    lines = ["# 相关工作分组与比较", ""]
    if not plan["groups"]:
        lines.append("[待补证据] 未提供分组。")
    for group in plan["groups"]:
        lines.extend([f"## {group.get('title', group.get('group_id', '未命名分组'))} <!-- group-table:{group.get('group_id', '')} -->", "",
                      f"- 分组依据：{group.get('group_type', '[未提供]')}",
                      f"- 共同比较维度：{'; '.join(group.get('comparison_dimensions', [])) or '[未提供]'}",
                      f"- 跨工作比较：{group.get('comparison', '[待补证据]')}", "",
                      "| claim_id | 文献事实/局限 | 引文键 |", "|---|---|---|"])
        for claim_id in group.get("claim_ids", []):
            claim = claims.get(claim_id, {})
            lines.append(f"| {md_cell(claim_id)} | {md_cell(claim.get('statement', '[未知 claim]'))} | {md_cell(claim.get('citation_keys', []))} |")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_gaps(plan: dict[str, Any], claims: dict[str, dict[str, Any]]) -> str:
    lines = ["# 研究空白推导链", "", "每条链必须从前提并置的已引论断出发；本文响应只说明对应关系，不自动证明空白已被解决。", ""]
    if not plan["gaps"]:
        lines.append("[待补证据] 未提供可核对的研究空白。")
    for gap in plan["gaps"]:
        lines.extend([f"## {gap.get('gap_id', '未命名空白')}：{gap.get('gap_type', '[未提供类型]')}", "",
                      f"**空白表述：** {gap.get('statement', '[待补证据]')}", "", "**前提：**"])
        for claim_id in gap.get("basis_claim_ids", []):
            claim = claims.get(claim_id, {})
            lines.append(f"- `{claim_id}`：{claim.get('statement', '[未知 claim]')} 引文：{', '.join(claim.get('citation_keys', [])) or '无'}")
        lines.extend([f"**推导：** {gap.get('inference', '[待补证据]')}",
                      f"**本文响应：** {', '.join(gap.get('response_contribution_ids', [])) or '[无对应贡献]'}",
                      f"**边界：** {gap.get('scope_limit', '[未提供]')}", ""])
    return "\n".join(lines).rstrip() + "\n"


def render_contributions(plan: dict[str, Any]) -> str:
    lines = ["# 贡献—方法—图表/结果对照", "",
             "| contribution_id | claim_id | 贡献表述 | 方法锚点 | 图表/结果锚点 | 适用范围 |",
             "|---|---|---|---|---|---|"]
    for item in plan["contributions"]:
        lines.append("| " + " | ".join([
            md_cell(item.get("contribution_id")), md_cell(item.get("claim_id")), md_cell(item.get("statement")),
            md_cell(item.get("method_anchor")), md_cell(item.get("evidence_anchors", [])), md_cell(item.get("scope")),
        ]) + " |")
    return "\n".join(lines) + "\n"


def render_case(input_dir: Path, work: Path, output: Path) -> dict[str, Any]:
    case, task = load_case(input_dir)
    from common import discover_materials  # Keep PDF extraction out of plan parsing.
    records = discover_materials(case, input_dir, work)
    output.mkdir(parents=True, exist_ok=True)
    plan, plan_exists = load_plan(work)
    draft_path = work / "manuscript.md"
    draft_exists = draft_path.is_file()
    manuscript = read_text(draft_path) if draft_exists else scaffold()
    contract = case.get("output_contract", {})
    manuscript_name = safe_name(str(contract.get("deliverable_filename", "manuscript.md")), "manuscript.md")
    if Path(manuscript_name).suffix.lower() not in {".md", ".txt", ".tex"}:
        manuscript_name += ".md"

    claims = {str(c.get("claim_id")): c for c in plan["claims"]}
    views = {
        manuscript_name: manuscript,
        "references.md": render_references(plan),
        "evidence_matrix.md": render_evidence(plan),
        "related_work_groups.md": render_groups(plan, claims),
        "gap_chains.md": render_gaps(plan, claims),
        "contribution_alignment.md": render_contributions(plan),
    }
    artifacts: dict[str, str] = {}
    changes: list[dict[str, Any]] = [{
        "sequence": 1, "action": "read_case", "case_id": case["case_id"],
        "task_sha256": text_digest(task),
        "materials": [{"source_path": r["source_path"], "sha256": r["sha256"]} for r in records],
    }]
    if plan_exists:
        changes.append({"sequence": len(changes) + 1, "action": "read_agent_writing_plan", "path": "writing_plan.json", "sha256": digest_bytes(work / "writing_plan.json")})
    if draft_exists:
        changes.append({"sequence": len(changes) + 1, "action": "read_agent_draft", "path": "manuscript.md", "sha256": digest_bytes(draft_path)})
    for name, content in views.items():
        path = output / name
        path.write_text(content, encoding="utf-8")
        key = "manuscript" if name == manuscript_name else Path(name).stem
        artifacts[key] = name
        changes.append({"sequence": len(changes) + 1, "action": "create_editable_artifact", "path": name,
                        "sha256": text_digest(content),
                        "origin": "agent_draft" if name == manuscript_name and draft_exists else
                                  "explicit_partial_scaffold" if name == manuscript_name else "agent_writing_plan"})

    result = base_result(case)
    result.update({"artifacts": artifacts, "sources": plan["sources"], "change_records": changes,
                   "counts": {"sources": len(plan["sources"]), "claims": len(plan["claims"]),
                              "groups": len(plan["groups"]), "gaps": len(plan["gaps"]),
                              "contributions": len(plan["contributions"]), "materials": len(records)}})
    uncertainty = []
    if not plan_exists:
        uncertainty.append({"code": "writing_plan_missing", "severity": "error", "message": "No agent-authored writing_plan.json; emitted an explicit partial scaffold."})
    if not draft_exists:
        uncertainty.append({"code": "draft_missing", "severity": "error", "message": "No agent-authored manuscript.md; emitted an explicit partial scaffold."})
    for record in records:
        if record.get("extraction_error"):
            uncertainty.append({"code": "material_extraction", "severity": "warning", "source_path": record["source_path"], "message": record["extraction_error"]})
    result["uncertainty"] = uncertainty
    # Save a usable partial result before independent QA.
    write_json(output / "result.json", result)
    write_json(output / "change_records.json", changes)
    return {"case": case, "task": task, "records": records, "plan": plan, "result": result,
            "manuscript_name": manuscript_name, "plan_exists": plan_exists, "draft_exists": draft_exists}

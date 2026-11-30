#!/usr/bin/env python3
"""Render agent-authored writing and structured facts without adding scientific values."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterator

from common import (
    InputError, base_result, digest_bytes, discover_materials, empty_plan, load_case,
    load_json, norm, read_text, scaffold, text_digest, write_json,
)

LIST_KEYS = ("parameters", "steps", "settings", "datasets", "baselines", "evaluation", "limitations", "gaps")


def load_plan(work: Path) -> tuple[dict[str, Any], bool]:
    path = work / "methods_plan.json"
    if not path.is_file():
        return empty_plan(), False
    plan = load_json(path)
    if not isinstance(plan, dict):
        raise InputError("methods_plan.json must be an object")
    for key in LIST_KEYS:
        plan.setdefault(key, [])
        if not isinstance(plan[key], list) or any(not isinstance(item, dict) for item in plan[key]):
            raise InputError(f"methods_plan.{key} must be a list of objects")
    plan.setdefault("reproducibility", {"commands": []})
    if not isinstance(plan["reproducibility"], dict):
        raise InputError("methods_plan.reproducibility must be an object")
    plan["reproducibility"].setdefault("commands", [])
    if not isinstance(plan["reproducibility"]["commands"], list):
        raise InputError("reproducibility.commands must be a list")
    return plan, True


def display(value: Any) -> str:
    if isinstance(value, dict) and "value" in value:
        value = value.get("value")
    if value is None or value == "":
        return "[待作者确认]"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, list):
        return ", ".join(display(item) for item in value)
    return norm(value)


def cell(value: Any) -> str:
    return display(value).replace("|", "\\|").replace("\n", " ")


def evidence_labels(items: Any) -> str:
    if not isinstance(items, list):
        return "[无来源]"
    labels = [f"{item.get('source_path', '?')}#{item.get('locator', '?')}"
              for item in items if isinstance(item, dict)]
    return "; ".join(labels) or "[无来源]"


def iter_evidence(value: Any, path: str = "plan") -> Iterator[tuple[str, dict[str, Any]]]:
    """Yield every evidence object with a stable JSON-like plan path."""
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}"
            if key == "evidence" and isinstance(child, list):
                for index, evidence in enumerate(child):
                    if isinstance(evidence, dict):
                        yield f"{child_path}[{index}]", evidence
            else:
                yield from iter_evidence(child, child_path)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from iter_evidence(child, f"{path}[{index}]")


def render_parameters(plan: dict[str, Any]) -> str:
    lines = [
        "# 参数表", "", "值、单位、对象、阶段和来源逐项转写；空值不作默认推断。", "",
        "| 参数 ID | 名称 | 值 | 单位 | 作用对象 | 阶段 | 来源定位 |",
        "|---|---|---|---|---|---|---|",
    ]
    if not plan["parameters"]:
        lines.append("| [待作者确认] | — | — | — | — | — | 无参数记录 |")
    for index, parameter in enumerate(plan["parameters"]):
        lines.append("| " + " | ".join([
            cell(parameter.get("id") or f"parameters[{index}]"), cell(parameter.get("name")),
            cell(parameter.get("value")), cell(parameter.get("unit") if parameter.get("unit") is not None else "无/未提供"),
            cell(parameter.get("object")), cell(parameter.get("phase", "shared")),
            cell(evidence_labels(parameter.get("evidence"))),
        ]) + " |")
    return "\n".join(lines) + "\n"


def render_reproducibility(plan: dict[str, Any]) -> str:
    repro = plan["reproducibility"]
    lines = [
        "# 可复现性清单", "",
        "| 项目 | 已记录内容 | 来源定位 |", "|---|---|---|",
    ]
    for key, label in (("code_version", "代码版本"), ("environment", "环境/依赖"), ("data_access", "数据获取")):
        fact = repro.get(key, {})
        lines.append(f"| {label} | {cell(fact)} | {cell(evidence_labels(fact.get('evidence') if isinstance(fact, dict) else []))} |")
    lines.extend(["", "## 命令", "", "| 命令 ID | 阶段 | 工作目录 | 命令 | 来源定位 |", "|---|---|---|---|---|"])
    for index, command in enumerate(repro["commands"]):
        if not isinstance(command, dict):
            continue
        command_fact = command.get("command")
        command_evidence = command.get("evidence") if isinstance(command.get("evidence"), list) else (
            command_fact.get("evidence", []) if isinstance(command_fact, dict) else []
        )
        lines.append("| " + " | ".join([
            cell(command.get("id") or f"commands[{index}]"), cell(command.get("phase")),
            cell(command.get("working_directory")), cell(command_fact), cell(evidence_labels(command_evidence)),
        ]) + " |")
    lines.extend(["", "命令仅在实际来源明确给出时列为已验证文本；是否能在当前机器成功执行需另行实测。", ""])
    return "\n".join(lines)


def render_questions(plan: dict[str, Any]) -> str:
    lines = ["# 作者确认与追问清单", ""]
    if not plan["gaps"]:
        lines.append("当前计划未登记追问；这不等于材料完备，仍以 `qa_report.json` 的缺口检查为准。")
    for index, gap in enumerate(plan["gaps"]):
        lines.extend([
            f"## {gap.get('id') or f'gaps[{index}]'}（{gap.get('status', 'open')}）", "",
            f"- 类型：{display(gap.get('kind', 'missing'))}",
            f"- 对应字段：`{display(gap.get('target'))}`",
            f"- 追问：{display(gap.get('question'))}",
            f"- 原因/影响：{display(gap.get('reason'))}",
            f"- 已见冲突值：{display(gap.get('observed_values', []))}",
            "",
        ])
    return "\n".join(lines).rstrip() + "\n"


def render_evidence(plan: dict[str, Any]) -> str:
    lines = [
        "# 证据索引", "",
        "本索引列出计划中的原文摘录与定位；机器核对结果见 `qa_report.json`。摘录匹配不证明语义蕴含。", "",
        "| 证据键 | 原文件 | 提取文本 | 定位 | 原文摘录 |", "|---|---|---|---|---|",
    ]
    found = False
    for path, evidence in iter_evidence(plan):
        found = True
        lines.append("| " + " | ".join([
            cell(path), cell(evidence.get("source_path")), cell(evidence.get("text_path", "—")),
            cell(evidence.get("locator")), cell(evidence.get("excerpt")),
        ]) + " |")
    if not found:
        lines.append("| — | — | — | — | [待作者确认] 无证据记录 |")
    return "\n".join(lines) + "\n"


def safe_filename(value: Any) -> str:
    name = Path(norm(value) or "methods.md").name
    if name in {"", ".", ".."} or "\x00" in name:
        name = "methods.md"
    if Path(name).suffix.lower() not in {".md", ".txt", ".tex"}:
        name += ".md"
    return name


def render_case(input_dir: Path, work: Path, output: Path) -> dict[str, Any]:
    case, task = load_case(input_dir)
    records = discover_materials(case, input_dir, work)
    plan, plan_exists = load_plan(work)
    if plan.get("case_id") and plan["case_id"] != case["case_id"]:
        raise InputError("methods_plan.case_id differs from case.json")
    draft_path = work / "manuscript.md"
    draft_exists = draft_path.is_file()
    manuscript = read_text(draft_path) if draft_exists else scaffold()
    output.mkdir(parents=True, exist_ok=True)
    manuscript_name = safe_filename(case.get("output_contract", {}).get("deliverable_filename", "methods.md"))
    views = {
        manuscript_name: manuscript,
        "parameter_table.md": render_parameters(plan),
        "reproducibility.md": render_reproducibility(plan),
        "author_questions.md": render_questions(plan),
        "evidence_index.md": render_evidence(plan),
    }
    changes: list[dict[str, Any]] = [{
        "sequence": 1, "action": "read_inputs", "case_id": case["case_id"],
        "task_sha256": text_digest(task),
        "materials": [{"source_path": record["source_path"], "sha256": record["sha256"]} for record in records],
    }]
    if plan_exists:
        changes.append({"sequence": 2, "action": "read_agent_methods_plan", "path": "methods_plan.json",
                        "sha256": digest_bytes(work / "methods_plan.json")})
    if draft_exists:
        changes.append({"sequence": len(changes) + 1, "action": "read_agent_manuscript", "path": "manuscript.md",
                        "sha256": digest_bytes(draft_path)})
    artifacts: dict[str, str] = {}
    for name, content in views.items():
        (output / name).write_text(content, encoding="utf-8")
        key = "manuscript" if name == manuscript_name else Path(name).stem
        artifacts[key] = name
        changes.append({"sequence": len(changes) + 1, "action": "create_editable_artifact", "path": name,
                        "sha256": text_digest(content),
                        "origin": "agent_draft" if name == manuscript_name and draft_exists else
                                  "partial_scaffold" if name == manuscript_name else "agent_methods_plan"})
    write_json(output / "methods_plan.json", plan)
    artifacts["methods_plan"] = "methods_plan.json"
    result = base_result(case)
    result.update({
        "artifacts": artifacts, "sources": records, "change_records": changes,
        "counts": {key: len(plan[key]) for key in LIST_KEYS} | {"materials": len(records)},
    })
    uncertainty: list[dict[str, Any]] = []
    if not plan_exists:
        uncertainty.append({"code": "methods_plan_missing", "severity": "error",
                            "message": "No agent-authored methods_plan.json; emitted an explicit partial scaffold."})
    if not draft_exists:
        uncertainty.append({"code": "manuscript_draft_missing", "severity": "error",
                            "message": "No agent-authored manuscript.md; emitted an explicit partial scaffold."})
    for record in records:
        if record.get("extraction_error"):
            uncertainty.append({"code": "material_extraction", "severity": "warning",
                                "source_path": record["source_path"], "message": record["extraction_error"]})
    for gap in plan["gaps"]:
        if gap.get("status", "open") == "open":
            uncertainty.append({"code": "author_confirmation_open", "severity": "warning",
                                "gap_id": gap.get("id"), "target": gap.get("target"),
                                "message": gap.get("question", "Author confirmation required")})
    result["uncertainty"] = uncertainty
    write_json(output / "result.json", result)
    write_json(output / "change_records.json", changes)
    return {"case": case, "records": records, "plan": plan, "result": result,
            "manuscript_name": manuscript_name, "plan_exists": plan_exists, "draft_exists": draft_exists}

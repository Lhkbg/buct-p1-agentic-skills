#!/usr/bin/env python3
"""Deterministic post-writing QA for provenance, phase consistency, gaps and contract."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from common import (
    InputError, PHASES, RUNTIME_FIELDS, discover_materials, load_case, load_json,
    norm, read_text, verify_excerpt, write_json,
)
from render import display, iter_evidence, load_plan

PHASE_PATTERNS = {
    "training": r"训练|train(?:ing)?",
    "validation": r"验证|valid(?:ation)?|dev(?:elopment)?",
    "testing": r"测试|test(?:ing)?",
}
SECTION_PATTERNS = {
    "steps": r"方法步骤|实验步骤|method(?:s|ology)?|procedure",
    "training": PHASE_PATTERNS["training"], "validation": PHASE_PATTERNS["validation"],
    "testing": PHASE_PATTERNS["testing"],
    "datasets": r"数据集|数据划分|datasets?|data\s+split",
    "baselines": r"基线|对照|baselines?|comparison",
    "reproducibility": r"复现|reproducib|reproduction",
    "limitations": r"限制|失效|limitations?|failure",
}
GAP_TRIGGER_CODES = {
    "required_fact_missing", "evidence_missing", "dataset_split_missing", "preprocessing_missing",
    "commands_missing", "parameter_conflict", "baseline_version_missing", "limitation_missing",
}


def headings(text: str) -> list[dict[str, Any]]:
    return [{"level": len(match.group(1)), "title": match.group(2).strip(),
             "start": match.start(), "end": match.end()}
            for match in re.finditer(r"^(#{1,6})\s+(.+?)\s*$", text, re.M)]


def anchor_block(text: str, kind: str, identifier: str) -> str | None:
    match = re.search(r"<!--\s*" + re.escape(kind) + r":" + re.escape(identifier) + r"\s*-->", text)
    if not match:
        return None
    start = text.rfind("\n\n", 0, match.start()) + 2
    end = text.find("\n\n", match.end())
    return text[start:end if end >= 0 else len(text)]


def anchor_count(text: str, kind: str, identifier: str) -> int:
    return len(re.findall(r"<!--\s*" + re.escape(kind) + r":" + re.escape(identifier) + r"\s*-->", text))


def heading_at(text: str, kind: str, identifier: str) -> str:
    match = re.search(r"<!--\s*" + re.escape(kind) + r":" + re.escape(identifier) + r"\s*-->", text)
    if not match:
        return ""
    candidates = [head for head in headings(text) if head["start"] < match.start()]
    return candidates[-1]["title"] if candidates else ""


def section_present(text: str, key: str) -> bool:
    return any(re.search(SECTION_PATTERNS[key], head["title"], re.I) for head in headings(text))


def is_empty(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


def value_in_excerpt(value: Any, excerpt: str) -> bool:
    if isinstance(value, bool) or value is None or isinstance(value, (list, dict)):
        return True
    folded = norm(excerpt).casefold()
    if isinstance(value, (int, float)):
        return re.search(r"(?<![\w.])" + re.escape(str(value)) + r"(?![\w.])", folded) is not None
    return norm(value).casefold() in folded


def validate(input_dir: Path, work: Path, output: Path) -> dict[str, Any]:
    case, _task = load_case(input_dir)
    records = discover_materials(case, input_dir, work)
    plan, plan_exists = load_plan(work)
    result = load_json(output / "result.json") if (output / "result.json").is_file() else {}
    manuscript_name = result.get("artifacts", {}).get("manuscript", "methods.md")
    manuscript_path = output / manuscript_name
    manuscript = read_text(manuscript_path) if manuscript_path.is_file() else ""
    issues: list[dict[str, Any]] = []
    evidence_report: list[dict[str, Any]] = []

    def add(code: str, message: str, severity: str = "error", **context: Any) -> None:
        issues.append({"code": code, "severity": severity, "message": message, **context})

    def check_anchor(kind: str, identifier: str, statement: Any = None, phase: str | None = None) -> None:
        if not identifier:
            return
        count = anchor_count(manuscript, kind, identifier)
        if count != 1:
            add("manuscript_anchor_missing", f"{kind}:{identifier} must occur exactly once; found {count}",
                target=f"{kind}:{identifier}")
            return
        block = anchor_block(manuscript, kind, identifier) or ""
        if not is_empty(statement) and norm(statement) not in norm(block):
            add("manuscript_fact_mismatch", f"{kind}:{identifier} planned text/value is absent from its manuscript block",
                target=f"{kind}:{identifier}")
        if phase in PHASES:
            title = heading_at(manuscript, kind, identifier)
            if not re.search(PHASE_PATTERNS[phase], title, re.I):
                add("condition_phase_mismatch",
                    f"{kind}:{identifier} is labeled {phase} but appears under heading {title!r}",
                    target=f"{kind}:{identifier}", expected_phase=phase, heading=title)

    def check_fact(fact: Any, target: str, required: bool = True) -> bool:
        if not isinstance(fact, dict) or "value" not in fact or is_empty(fact.get("value")):
            if required:
                add("required_fact_missing", f"Missing sourced value: {target}", target=target)
            return False
        evidence = fact.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            add("evidence_missing", f"No source evidence for {target}", target=target)
            return False
        valid = True
        for index, item in enumerate(evidence):
            if not isinstance(item, dict):
                add("evidence_invalid", f"Evidence is not an object at {target}[{index}]", target=target)
                valid = False
                continue
            ok, detail = verify_excerpt(item, records, input_dir, work)
            evidence_report.append({"target": target, "evidence_index": index, "status": "pass" if ok else "fail",
                                    "detail": detail, "source_path": item.get("source_path"),
                                    "locator": item.get("locator")})
            if not ok:
                add("evidence_not_matched", f"{target}: {detail}", target=target)
                valid = False
        return valid

    if not plan_exists:
        add("methods_plan_missing", "No agent-authored methods plan")
    if not (work / "manuscript.md").is_file():
        add("manuscript_draft_missing", "No agent-authored manuscript draft")
    if not manuscript:
        add("manuscript_missing", "No editable manuscript was rendered")

    # Verify every evidence object, including evidence attached to steps, datasets and conflicts.
    checked_ids: set[tuple[str, int]] = set()
    for path, evidence in iter_evidence(plan):
        ok, detail = verify_excerpt(evidence, records, input_dir, work)
        evidence_report.append({"target": path, "status": "pass" if ok else "fail", "detail": detail,
                                "source_path": evidence.get("source_path"), "locator": evidence.get("locator")})
        if not ok:
            add("evidence_not_matched", f"{path}: {detail}", target=path)

    parameter_ids: set[str] = set()
    parameter_groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for index, parameter in enumerate(plan["parameters"]):
        target = f"parameters[{index}]"
        identifier = norm(parameter.get("id"))
        if not identifier or identifier in parameter_ids:
            add("parameter_id_invalid", f"Missing or duplicate parameter id at {target}", target=target)
            continue
        parameter_ids.add(identifier)
        for field in ("name", "object"):
            if is_empty(parameter.get(field)):
                add("required_fact_missing", f"Parameter {identifier} lacks {field}", target=f"{target}.{field}")
        if "unit" not in parameter:
            add("required_fact_missing", f"Parameter {identifier} must state unit explicitly (null is allowed)",
                target=f"{target}.unit")
        if parameter.get("phase", "shared") not in PHASES + ("shared", "preprocessing"):
            add("phase_invalid", f"Parameter {identifier} has invalid phase", target=target)
        valid = check_fact(parameter, target)
        if valid and not any(value_in_excerpt(parameter.get("value"), item.get("excerpt", ""))
                             for item in parameter.get("evidence", []) if isinstance(item, dict)):
            add("parameter_value_not_in_source", f"Parameter {identifier} value is absent from all cited excerpts",
                target=target)
        check_anchor("param", identifier, parameter.get("value"), parameter.get("phase"))
        key = (norm(parameter.get("name")), norm(parameter.get("object")), norm(parameter.get("phase", "shared")))
        parameter_groups.setdefault(key, []).append(parameter)
    for (name, obj, phase), values in parameter_groups.items():
        distinct = {json.dumps(item.get("value"), ensure_ascii=False, sort_keys=True) for item in values}
        if len(distinct) > 1:
            add("parameter_conflict", f"Conflicting values for {name} on {obj} during {phase}",
                target=f"parameter:{name}:{phase}", observed_values=[item.get("value") for item in values])

    step_ids: set[str] = set()
    orders: set[int] = set()
    for index, step in enumerate(plan["steps"]):
        target = f"steps[{index}]"
        identifier, order = norm(step.get("id")), step.get("order")
        if not identifier or identifier in step_ids:
            add("step_id_invalid", f"Missing or duplicate step id at {target}", target=target)
            continue
        step_ids.add(identifier)
        if not isinstance(order, int) or isinstance(order, bool) or order < 1 or order in orders:
            add("step_order_invalid", f"Step {identifier} needs a unique positive integer order", target=target)
        else:
            orders.add(order)
        for field in ("input", "operation", "output", "decision"):
            if is_empty(step.get(field)):
                add("required_fact_missing", f"Step {identifier} lacks {field}", target=f"{target}.{field}")
        check_fact({"value": step.get("operation", "step"), "evidence": step.get("evidence")}, target)
        check_anchor("step", identifier, step.get("operation"))

    setting_by_phase: dict[str, dict[str, Any]] = {}
    for index, setting in enumerate(plan["settings"]):
        target = f"settings[{index}]"
        identifier, phase = norm(setting.get("id")), norm(setting.get("phase"))
        if phase not in PHASES:
            add("phase_invalid", f"Setting {identifier or index} has invalid phase", target=target)
            continue
        if phase in setting_by_phase:
            add("duplicate_phase_setting", f"Multiple settings records for {phase}", target=target)
        setting_by_phase[phase] = setting
        if not identifier:
            add("required_fact_missing", f"Setting at {target} lacks id", target=f"{target}.id")
        for field in ("hardware", "software_versions", "seed", "repeats"):
            check_fact(setting.get(field), f"{target}.{field}")
        check_anchor("setting", identifier, phase=phase)
        block = anchor_block(manuscript, "setting", identifier) or ""
        for field in ("hardware", "software_versions", "seed", "repeats"):
            value = setting.get(field, {}).get("value") if isinstance(setting.get(field), dict) else None
            if not is_empty(value) and display(value) not in norm(block):
                add("setting_value_mismatch", f"Setting {identifier} {field} value differs from manuscript",
                    target=f"{target}.{field}")
        repeats, seeds = setting.get("repeats", {}), setting.get("seed", {})
        if isinstance(seeds, dict) and isinstance(seeds.get("value"), list) and isinstance(repeats, dict):
            if isinstance(repeats.get("value"), int) and len(seeds["value"]) != repeats["value"]:
                add("seed_repeat_mismatch", f"Setting {identifier} seed count differs from repeats",
                    target=f"{target}.seed")
    for phase in PHASES:
        if phase not in setting_by_phase:
            add("required_fact_missing", f"No independent setting record for {phase}",
                target=f"settings.{phase}")

    dataset_ids: set[str] = set()
    for index, dataset in enumerate(plan["datasets"]):
        target = f"datasets[{index}]"
        identifier = norm(dataset.get("id"))
        if not identifier or identifier in dataset_ids:
            add("dataset_id_invalid", f"Missing or duplicate dataset id at {target}", target=target)
            continue
        dataset_ids.add(identifier)
        if is_empty(dataset.get("name")):
            add("required_fact_missing", f"Dataset {identifier} lacks name", target=f"{target}.name")
        check_fact({"value": dataset.get("name"), "evidence": dataset.get("evidence")}, f"{target}.name")
        check_fact(dataset.get("version"), f"{target}.version")
        check_fact(dataset.get("size"), f"{target}.size")
        preprocessing = dataset.get("preprocessing_step_ids", [])
        if not isinstance(preprocessing, list) or not preprocessing:
            add("preprocessing_missing", f"Dataset {identifier} has no linked preprocessing step", target=f"{target}.preprocessing")
        for step_id in preprocessing if isinstance(preprocessing, list) else []:
            if step_id not in step_ids:
                add("preprocessing_step_unknown", f"Dataset {identifier} cites unknown step {step_id}", target=target)
        splits = dataset.get("splits", [])
        by_subset: dict[str, Any] = {}
        for split_index, split in enumerate(splits if isinstance(splits, list) else []):
            if not isinstance(split, dict):
                add("dataset_split_invalid", f"Split is not an object at {target}", target=target)
                continue
            subset = norm(split.get("subset"))
            split_target = f"{target}.splits[{split_index}]"
            if subset not in PHASES or subset in by_subset:
                add("dataset_split_invalid", f"Invalid or duplicate subset {subset!r}", target=split_target)
                continue
            by_subset[subset] = split
            for field in ("count", "proportion", "random_method", "seed"):
                check_fact(split.get(field), f"{split_target}.{field}")
            if is_empty(split.get("purpose")):
                add("required_fact_missing", f"Dataset split lacks purpose", target=f"{split_target}.purpose")
        for subset in PHASES:
            if subset not in by_subset:
                add("dataset_split_missing", f"Dataset {identifier} lacks {subset} split",
                    target=f"{target}.splits.{subset}")
        check_anchor("dataset", identifier, dataset.get("name"))

    def check_metrics(metrics: Any, target: str, phase: str) -> set[str]:
        names: set[str] = set()
        if not isinstance(metrics, list) or not metrics:
            add("required_fact_missing", f"No evaluation metrics at {target}", target=f"{target}.metrics")
            return names
        for index, metric in enumerate(metrics):
            metric_target = f"{target}.metrics[{index}]"
            if not isinstance(metric, dict) or is_empty(metric.get("name")):
                add("required_fact_missing", f"Metric name missing at {metric_target}", target=metric_target)
                continue
            name = norm(metric["name"])
            names.add(name)
            for field in ("statistic", "repeats", "seed_set"):
                check_fact(metric.get(field), f"{metric_target}.{field}")
            setting = setting_by_phase.get(phase, {})
            expected_repeats = setting.get("repeats", {}).get("value") if isinstance(setting.get("repeats"), dict) else None
            actual_repeats = metric.get("repeats", {}).get("value") if isinstance(metric.get("repeats"), dict) else None
            if expected_repeats is not None and actual_repeats is not None and expected_repeats != actual_repeats:
                add("metric_repeat_mismatch", f"Metric {name} repeats differ from {phase} setting", target=metric_target)
            expected_seeds = setting.get("seed", {}).get("value") if isinstance(setting.get("seed"), dict) else None
            actual_seeds = metric.get("seed_set", {}).get("value") if isinstance(metric.get("seed_set"), dict) else None
            if expected_seeds is not None and actual_seeds is not None and expected_seeds != actual_seeds:
                add("metric_seed_mismatch", f"Metric {name} seeds differ from {phase} setting", target=metric_target)
        return names

    evaluation_names: set[str] = set()
    for index, evaluation in enumerate(plan["evaluation"]):
        target = f"evaluation[{index}]"
        phase = norm(evaluation.get("phase", "testing"))
        if phase not in PHASES:
            add("phase_invalid", f"Evaluation has invalid phase at {target}", target=target)
            phase = "testing"
        evaluation_names.update(check_metrics(evaluation.get("metrics"), target, phase))
        check_anchor("evaluation", norm(evaluation.get("id")), phase=phase)
    baseline_ids: set[str] = set()
    for index, baseline in enumerate(plan["baselines"]):
        target = f"baselines[{index}]"
        identifier = norm(baseline.get("id"))
        if not identifier or identifier in baseline_ids:
            add("baseline_id_invalid", f"Missing or duplicate baseline id at {target}", target=target)
            continue
        baseline_ids.add(identifier)
        if is_empty(baseline.get("name")):
            add("required_fact_missing", f"Baseline {identifier} lacks name", target=f"{target}.name")
        check_fact({"value": baseline.get("name"), "evidence": baseline.get("evidence")}, f"{target}.name")
        if not isinstance(baseline.get("version"), dict) or is_empty(baseline["version"].get("value")):
            add("baseline_version_missing", f"Baseline {identifier} lacks version", target=f"{target}.version")
        else:
            check_fact(baseline["version"], f"{target}.version")
        check_fact(baseline.get("same_budget"), f"{target}.same_budget")
        check_fact(baseline.get("budget"), f"{target}.budget")
        same_budget = baseline.get("same_budget")
        if not isinstance(same_budget, dict) or same_budget.get("value") is not True:
            add("baseline_budget_mismatch", f"Baseline {identifier} is not demonstrated to use the same budget",
                target=f"{target}.same_budget")
        names = check_metrics(baseline.get("metrics"), target, "testing")
        if evaluation_names and names != evaluation_names:
            add("metric_set_mismatch", f"Baseline {identifier} metrics {sorted(names)} differ from evaluation {sorted(evaluation_names)}",
                target=f"{target}.metrics")
        check_anchor("baseline", identifier, baseline.get("name"))

    repro = plan["reproducibility"]
    for field in ("code_version", "environment", "data_access"):
        check_fact(repro.get(field), f"reproducibility.{field}")
    commands = repro.get("commands", [])
    command_phases: set[str] = set()
    for index, command in enumerate(commands):
        target = f"reproducibility.commands[{index}]"
        if not isinstance(command, dict):
            add("command_invalid", f"Command is not an object at {target}", target=target)
            continue
        identifier, phase = norm(command.get("id")), norm(command.get("phase"))
        if phase not in PHASES:
            add("phase_invalid", f"Command {identifier or index} has invalid phase", target=target)
        else:
            command_phases.add(phase)
        if is_empty(command.get("working_directory")):
            add("required_fact_missing", f"Command {identifier} lacks working_directory", target=f"{target}.working_directory")
        check_fact(command.get("command"), f"{target}.command")
        command_value = command.get("command", {}).get("value") if isinstance(command.get("command"), dict) else None
        check_anchor("command", identifier, command_value, phase)
    for phase in PHASES:
        if phase not in command_phases:
            add("commands_missing", f"No reproduction command for {phase}", target=f"reproducibility.commands.{phase}")

    if not plan["limitations"]:
        add("limitation_missing", "No concrete limitation/failure scenario was supplied", target="limitations")
    for index, limitation in enumerate(plan["limitations"]):
        target = f"limitations[{index}]"
        identifier = norm(limitation.get("id"))
        for field in ("scenario", "expected_failure", "scope"):
            if is_empty(limitation.get(field)):
                add("required_fact_missing", f"Limitation {identifier} lacks {field}", target=f"{target}.{field}")
        check_fact({"value": limitation.get("scenario"), "evidence": limitation.get("evidence")}, target)
        check_anchor("limitation", identifier, limitation.get("scenario"))

    gaps: list[dict[str, Any]] = []
    gap_ids: set[str] = set()
    for index, gap in enumerate(plan["gaps"]):
        target = f"gaps[{index}]"
        identifier = norm(gap.get("id"))
        if not identifier or identifier in gap_ids:
            add("gap_id_invalid", f"Missing or duplicate gap id at {target}", target=target)
            continue
        gap_ids.add(identifier)
        gaps.append(gap)
        if gap.get("kind", "missing") not in {"missing", "conflict", "uncertain"}:
            add("gap_kind_invalid", f"Gap {identifier} has invalid kind", target=target)
        for field in ("target", "question", "reason"):
            if is_empty(gap.get(field)):
                add("required_fact_missing", f"Gap {identifier} lacks {field}", target=f"{target}.{field}")
        if gap.get("status", "open") not in {"open", "resolved"}:
            add("gap_status_invalid", f"Gap {identifier} has invalid status", target=target)
        observed_values = gap.get("observed_values", [])
        if gap.get("kind") == "conflict" and (not isinstance(observed_values, list) or len(observed_values) < 2):
            add("conflict_values_missing", f"Conflict {identifier} needs at least two observed values", target=target)
        block = anchor_block(manuscript, "gap", identifier)
        if block is None or "[待作者确认" not in block:
            add("gap_unmarked_in_manuscript", f"Gap {identifier} needs an anchor and explicit [待作者确认] marker",
                target=gap.get("target", target))

    def gap_covers(target: str, kind: str | None = None) -> bool:
        for gap in gaps:
            if gap.get("status", "open") != "open" or not norm(gap.get("target")):
                continue
            if kind and gap.get("kind", "missing") != kind:
                continue
            registered = norm(gap["target"])
            if target == registered or target.startswith(registered + ".") or registered.startswith(target + "."):
                return True
        return False

    for issue in list(issues):
        target = norm(issue.get("target"))
        if issue["code"] in GAP_TRIGGER_CODES and target and not gap_covers(target):
            add("unmarked_gap", f"Material gap is not registered for author confirmation: {target}",
                target=target, related_code=issue["code"])
        if issue["code"] == "parameter_conflict" and not gap_covers(target, "conflict"):
            add("unmarked_conflict", f"Conflict lacks an open conflict question: {target}", target=target)

    for key in SECTION_PATTERNS:
        if not section_present(manuscript, key):
            add("required_section_missing", f"Required manuscript section is absent: {key}", section=key)

    contract = case.get("output_contract", {})
    for key, value in contract.items():
        if key not in RUNTIME_FIELDS and result.get(key) != value:
            add("contract_field_not_preserved", f"Top-level output contract field changed: {key}", field=key)
    if result.get("output_contract") != contract:
        add("contract_snapshot_mismatch", "output_contract snapshot differs from input")
    required_sections = contract.get("required_sections", [])
    if isinstance(required_sections, list):
        for title in required_sections:
            if not any(norm(title).casefold() in head["title"].casefold() for head in headings(manuscript)):
                add("contract_section_missing", f"Contract-required heading not found: {title}", section=title)
    required_artifacts = contract.get("required_artifacts", [])
    available = set(result.get("artifacts", {})) | set(result.get("artifacts", {}).values()) | {
        "result.json", "qa_report.json", "change_records.json",
    }
    if isinstance(required_artifacts, list):
        for name in required_artifacts:
            if str(name) not in available:
                add("contract_artifact_missing", f"Contract-required artifact missing: {name}", artifact=name)

    errors = [issue for issue in issues if issue["severity"] == "error"]
    warnings = [issue for issue in issues if issue["severity"] != "error"]
    open_gaps = [gap for gap in gaps if gap.get("status", "open") == "open"]
    usage: dict[str, set[str]] = {}
    for item in evidence_report:
        if item.get("source_path"):
            usage.setdefault(item["source_path"], set()).add(item["target"])
    sources = []
    for record in records:
        enriched = dict(record)
        enriched["used_by"] = sorted(usage.get(record["source_path"], set()))
        sources.append(enriched)
    return {
        "status": "fail" if errors else "pass", "synthetic": bool(case.get("synthetic", False)),
        "official_test": False, "errors": errors, "warnings": warnings,
        "open_questions": [{"id": gap.get("id"), "target": gap.get("target"), "question": gap.get("question")}
                           for gap in open_gaps],
        "evidence": evidence_report, "sources": sources,
        "checks": {
            "parameters": len(parameter_ids), "steps": len(step_ids), "phases": sorted(setting_by_phase),
            "datasets": len(dataset_ids), "baselines": len(baseline_ids),
            "evidence_items": len(evidence_report),
            "evidence_matched": sum(item["status"] == "pass" for item in evidence_report),
            "open_questions": len(open_gaps),
            "contract_fields_preserved": not any(issue["code"].startswith("contract_") for issue in errors),
        },
        "limits": [
            "Exact excerpt/line/page matching proves textual provenance, not semantic entailment or scientific correctness.",
            "Anchors check only declared facts in their associated blocks; unanchored prose still requires human review.",
            "Commands are transcribed and checked against sources, not executed against external data or hardware.",
            "Budget equality, units and conflict declarations rely on agent transcription plus source excerpts; ambiguous semantics need author review.",
        ],
    }


def finalize(output: Path, result: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    combined: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in result.get("uncertainty", []) + report["errors"] + report["warnings"]:
        marker = json.dumps(item, ensure_ascii=False, sort_keys=True)
        if marker not in seen:
            seen.add(marker)
            combined.append(item)
    result["sources"] = report["sources"]
    result["uncertainty"] = combined
    result["status"] = "partial" if report["errors"] or report["open_questions"] else "success"
    result["qa"] = {"status": report["status"], "errors": len(report["errors"]),
                    "warnings": len(report["warnings"]), "open_questions": len(report["open_questions"]),
                    "report": "qa_report.json", "official_test": False}
    result.setdefault("counts", {}).update({"qa_errors": len(report["errors"]), "qa_warnings": len(report["warnings"]),
                                             "evidence_items": len(report["evidence"])})
    result.setdefault("artifacts", {}).update({"qa_report": "qa_report.json", "change_records": "change_records.json"})
    changes = result.get("change_records", [])
    changes.append({"sequence": len(changes) + 1, "action": "independent_deterministic_qa",
                    "status": report["status"], "errors": len(report["errors"]),
                    "open_questions": len(report["open_questions"])})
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
        final = finalize(args.output, load_json(args.output / "result.json"), report)
        print(json.dumps({"phase": "qa", "status": final["status"], "errors": len(report["errors"]),
                          "open_questions": len(report["open_questions"])}, ensure_ascii=False))
        return 1 if report["errors"] else 0
    except (InputError, OSError, ValueError, KeyError) as exc:
        print(f"ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

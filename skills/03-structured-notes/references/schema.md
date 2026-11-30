# 数据合同与检查边界

以下均为 UTF-8 JSON。`work/evidence.json` 是原文证据层，`work/notes.json` 是 Agent 语义层，`output/notes.json` 是展开证据后的可编辑交付层。数组顺序有意义，ID 不用数组下标代替。

## 1. evidence.json

```json
{
  "schema_version": "structured-reading-notes-v1",
  "sources": [
    {"source_id": "src-main", "path": "materials/paper.pdf", "sha256": "actual-input-hash"}
  ],
  "anchors": [
    {
      "anchor_id": "a-results-p2",
      "source_id": "src-main",
      "section": "3 Results",
      "paragraph": "p002",
      "page": {"pdf": 4, "printed": 3},
      "figure_table": null,
      "text": "Exact extracted source passage."
    }
  ],
  "outline": [
    {"source_id": "src-main", "section": "3 Results", "order": 3, "anchor_ids": ["a-results-p2"]}
  ]
}
```

- `source_id/anchor_id` 在各自集合唯一。source path 必须来自 init 的真实清单；若保留 hash，必须与输入一致。
- `section` 与 `text` 必填。`paragraph/page/figure_table` 至少一个非空；页/段可为字符串、数字、数组或对象，以适应不同原文结构。
- `quote` 不在 anchor 中，而在笔记引用中。它必须是 anchor.text 的精确 substring，最长 500 字符。
- outline 的 `source_id + section` 组合唯一，同一 source 内 order 唯一。每个 outline anchor 必须属于相同 source 与 section。
- 原文抽取常有换行/连字符问题。应保留实际采用的提取层，不能把看似相同但字符不同的“ cleaned quote ”冒充精确引用；清理规则及其不确定性另记 uncertainty。

## 2. notes.json 顶层

```json
{
  "schema_version": "structured-reading-notes-v1",
  "case_id": "actual-case-id",
  "status": "partial",
  "paper": {"title": "actual title", "citation": "actual supplied citation or empty"},
  "paper_card": {
    "problem": [], "data": [], "methods_conditions": [],
    "results": [], "conclusions": [], "limitations": []
  },
  "sections": [],
  "task_results": [],
  "knowledge_points": [],
  "conflicts": [],
  "uncertainty": [],
  "change_records": [],
  "contract_values": {}
}
```

`case_id` 与 case.json 相同。六字段必须是**非空数组**。sections 的 `(source_id, section, order)` 序列与 evidence.outline 完全一致。覆盖状态为：

- `covered`：有 purpose 和至少一条 notes；
- `partial/unreadable/out_of_scope`：必须有 coverage_reason，说明人工接管位置或任务边界。

`task_results` 形式：

```json
{"id": "answer-1", "question": "actual task question", "status": "partial", "notes": []}
```

`contract_values` 只承载实际合同额外要求的任务特定字段，例如 `answer`、`translation` 或 `qa`。不能覆盖 `case_id/status/sources/uncertainty/change_records/main_output/structured_output`；这些由程序从受检状态生成。常见的 `paper_card/section_notes/knowledge_points/conflicts/task_results/validation/artifacts` 有内置映射，其他字段必须使用 contract_values，否则空合同字段会报错并保持 partial。

## 3. 通用 note（论文卡、章节、问答与 KP 共用）

```json
{
  "id": "n-result-1",
  "text": "In the supplied condition, the reported value was 50%.",
  "type": "source_fact",
  "strength": "asserted",
  "key": true,
  "evidence": [{"anchor_id": "a-results-p2", "quote": "value was 50%"}]
}
```

- `id/text/type/strength/key/evidence` 显式存在；所有 note ID 全局唯一。
- type 为 `source_fact / author_interpretation / reader_inference / not_reported`。
- strength 为 `asserted / hedged / speculative / not_applicable`。实质 note 不允许 not_applicable。
- 每条 `key=true` 的实质 note 至少一条 evidence。章节 note 至少一条来自本章的锚点，其余可为跨章前提。
- not_reported 额外要求非空 `search_scope`，evidence 必须为空，strength=not_applicable，并存在 related_ids 包含该 note ID 的 `kind=not_reported` uncertainty。
- 非关键 note 允许空 evidence，但不能用它绕过关键结论的锚定义务；论文关键内容应标 key=true。

KP 额外字段：

```json
{
  "id": "kp-conditioned-effect",
  "canonical_name": "condition-scoped relation",
  "aliases": ["abbreviation or synonym"],
  "tags": ["method", "result"],
  "conflict_group": "conflict-optional"
}
```

`canonical_name` 非空；aliases/tags 必须存在且为数组。相同规范化规范名/alias 或 statement 会触发重复检查；同一真实冲突组可有相近名称，但不能待在冲突中绕过真正的语义去重。

## 4. conflicts、uncertainty、change_records

```json
{
  "conflicts": [{
    "conflict_id": "conflict-batch",
    "knowledge_point_ids": ["kp-a", "kp-b"],
    "status": "unresolved",
    "description": "Both statements and their conditions are retained; the cause is not established."
  }],
  "uncertainty": [{
    "id": "u-conflict-batch",
    "kind": "conflict",
    "description": "The supplied text does not determine whether this is a condition effect.",
    "related_ids": ["conflict-batch"],
    "action": "Inspect both cited passages and any missing covariates."
  }],
  "change_records": [{
    "id": "change-1", "target": "n-result-1",
    "before": "unqualified draft", "after": "condition-scoped wording",
    "reason": "The cited source includes a condition."
  }]
}
```

冲突成员至少两个且无重复；每个成员存在、反链同一 conflict_group，两个方向的成员集合必须完全一致。状态为 `unresolved/scope_resolved/source_disagreement`；unresolved 必须有 related conflict uncertainty。机器只核对这些记录，不断言两个 KP 在科学上确实冲突。

`uncertainty` 每项需 `id/kind/description`，建议始终含 `related_ids/action`。change record 必须有 `id/target/before/after/reason` 五键，before/after 可以为 null，没修改则为空数组。

## 5. output_contract 发现与 result.json

发现顺序：`--contract` 显式路径 > case.output_contract_file 指向文件 > `/input/output_contract.json` > case.output_contract > case.outputContract。

支持三种常见描述：

```json
{"required_fields": ["case_id", "status", "main_output", "sources", "uncertainty", "change_records"]}
```

或 JSON Schema 风格的 `properties`/`type`，或 `fields: [{"name": "...", "type": "..."}]`。简单字段名到 descriptor 的映射也可读取。`required_fields` 是 **result 顶层必须实际保留的字段**；init/finalize 会把原合同快照存在 run_context.json，不把它误当成一个名为 required_fields 的答案。

常用内置值：

| 字段 | 值 |
|---|---|
| main_output | `notes.md` |
| structured_output | `notes.json` |
| validation | `validation.json` |
| paper_card / section_notes / knowledge_points / conflicts / task_results | 对应实际结构 |
| artifacts | 三个交付文件的相对路径对象 |

其他合同字段必须用 contract_values 提供。`check-result` 另查缺字段、case_id、基本字段类型和 main/structured artifact 是否存在且未逃出 output；不会重新判定笔记语义。

## 6. 检查码与退出码（摘要）

- 锚点：`UNKNOWN_ANCHOR`、`INVALID_QUOTE`、`MISSING_QUOTE`、`MISSING_FINE_LOCATOR`、`OUTLINE_ANCHOR_MISMATCH`。
- 覆盖：`SECTION_COVERAGE_MISMATCH`、`EMPTY_SECTION`、`MISSING_CARD_FIELD`、`EMPTY_CARD_FIELD`。
- 重复/冲突：`DUPLICATE_KNOWLEDGE_POINT`、`DUPLICATE_ALIAS`、`DUPLICATE_STATEMENT`、`CONFLICT_MEMBER_MISSING`、`CONFLICT_SET_MISMATCH`、`UNDECLARED_CONFLICT`。
- 边界：`MISSING_SEARCH_SCOPE`、`MISSING_NOT_REPORTED_UNCERTAINTY`、`UNREPORTED_WITH_EVIDENCE`、`MISSING_CONFLICT_UNCERTAINTY`。
- 合同：`MISSING_CONTRACT_FIELD`、`EMPTY_CONTRACT_FIELD`、`CONTRACT_FIELD_TYPE`、`CASE_ID_MISMATCH`、`MISSING_ARTIFACT`。

finalize/check-result exit 0 = 无已编码 error；exit 1 = 有 error；所有子命令 exit 2 = JSON/路径/输入或文件系统错误。warning 不一定是错误，但必须由 Agent 阅读。检查不能覆盖的内容：论文是否读懂、事实是否抄对语义、六字段是否足够、章节是否真正连贯、别名是否同义、未声明冲突、科学结论是否成立。

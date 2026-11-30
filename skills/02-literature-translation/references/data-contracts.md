# 数据与运行合同

以下是 Skill 中间数据约定；**平台实际 `output_contract` 优先并决定最终 result 字段**。不得以这里的示例字段覆盖实际合同。

## 1. `source_map.json`

根对象建议含 `document_id`、`language_pair`、可选 `protected_map` 和必需 `segments`。每个 segment：

| 字段 | 必需 | 说明 |
|---|---|---|
| `id` | 是 | 全篇唯一非空字符串；renderer 和 QA 以它对齐 |
| `source` | 是 | 用于翻译的原文，非空字符串 |
| `source_block_ids` | 跨页必需，其他强烈建议 | 原物理块 ID，保持阅读顺序 |
| `raw_fragments` | 跨页必需 | 至少两个 `{block_id,page,text}` 片段，以回查合并前原文 |
| `page_start`, `page_end` | 可得时必需 | 实际页码整数；不可臆测 |
| `section` | 可选 | 材料中的章节路径 |
| `kind` | 可选 | title/paragraph/figure_caption/table_header/formula 等 |
| `continues_from` | 可选 | 未合并但构成接续的真实 source segment ID |
| `locator` | 可选 | bbox、表坐标、图号、字段路径等原始定位对象 |

数组顺序必须等于翻译输出顺序。若排除物理块，另写 extraction/exclusion 记录；不要通过删除 source segment 来让覆盖率变高。

## 2. `translation.json`

根对象含 `document_id` 与 `segments`；每行：

```json
{
  "id": "s0001",
  "translation": "忠实、可编辑的目标语言文本",
  "translation_basis": [
    "Apply T003 locked term",
    "Restore F001 from protected_map"
  ]
}
```

可加入 `source` 做防错位冗余；QA 会要求它与 source map 完全一致。可加入 `confidence`、`uncertainty` 等任务需要的字段，但不能用高置信替代证据。ID 不得重复，translation 不得空白。无法翻译时保留该 ID 并使用明确占位/空说明及 partial 状态；不要把该 ID 删除以取得 QA 假通过。默认 QA 仍将空白视为 error，这是有意的。

final 文件应是恢复 raw 字面量后的版本。`[[FORMULA:F001]]`、`[[CITATION:C001]]` 等只允许出现在受控中间稿或有特定合同要求的结果中。

## 3. `glossary.json`

```json
{
  "language_pair": "en-zh",
  "version": "local-run-version-or-unreported",
  "terms": [
    {
      "source": "storage modulus",
      "aliases": ["storage moduli"],
      "target": "储能模量",
      "forbidden": ["储存模量"],
      "status": "locked",
      "segment_ids": ["s0002", "s0018"],
      "evidence_segment_ids": ["s0001"],
      "source_reference": "material-defined or actual external URL; otherwise unreported",
      "notes": "Scope and rationale"
    }
  ]
}
```

- `status` 只取 `locked`、`candidate`、`rejected`；缺省按 `locked`，显式写出更安全。
- 有 `segment_ids` 时只在所列 scope 强制；全文锁定可省略。
- `evidence_segment_ids` 是发现/定义依据，不等同于 scope。
- `locked` 项要求每个命中源段出现唯一锁定 target；`candidate` 只产生 INFO；`rejected` 不执行。
- 禁止为通过 QA 将源文实际出现的 target 任意缩短、把全部未知项删除，或自动注入一个无依据译名。

## 4. QA rules

默认 `references/en_zh_markers.json`：

```json
{
  "language_pair": "en-zh",
  "negation": {"source": ["not"], "target": ["不"]},
  "relations": [
    {"name": "exclusive_restriction", "kind": "qualifier", "source": ["only"], "target": ["仅", "只"]},
    {"name": "causal_relation", "kind": "relation", "source": ["because"], "target": ["因为", "由于"]}
  ]
}
```

`kind=qualifier` 产生 `QUALIFIER_MISSING`，`kind=relation` 产生 `RELATION_MISSING`。拉丁 marker 使用词边界和空白容错，非拉丁 marker 使用直接包含。规则仅表达报警候选，不表达逻辑等价。

其他语言对：传入 `--rules /app/work/reviewed_rules.json` 且 glossary `language_pair` 与 rules 一致；若没有可靠 rules，传 `--no-semantic-rules` 并人工核查。不同 pair 时脚本不套默认英语规则，输出 `SEMANTIC_RULES_NOT_RUN` INFO。

## 5. 运行文件布局

建议：

```text
/app/work/
  actual_output_contract.json
  source_map.json
  extraction-log.json
  protected-work.json
  checkpoints/
/app/output/
  bilingual.md
  translation.json
  glossary.json
  qa.json
  qa.md
  result-guard.json
  result.json
```

只有实际 `output_contract` 要求的文件才是必需交付；上面是默认布局。若合同嵌入 case 或 task，提取其**原字段定义**到 `/app/work/actual_output_contract.json` 供 guard 使用，不添加自有必需字段。

`qa.json` 与 `result-guard.json` 为本次运行的真实产物。运行失败时不要保留一个看似新鲜的 pass 文件冒充本次检查；重写报告或在 result 指明失败。

## 6. `result.json`

至少具有：

- `case_id`：逐字等于实际 `/input/case.json` 中的值，不用文档标题替代。
- 实际 output_contract 要求的全部字段：文件名、主结果、其他结构或元数据按原名称和类型。
- `status`：`success`、`partial`、`failed`、`not_determinable`、`refused` 之一。
- `sources`：实际材料名、版本/sha256（可得时）、使用的页/段/块/字段定位；外部资源与原始材料分开，无法核验不写。
- `uncertainty`：具体未决项与定位，含规则未覆盖、未解决 warning/error 或语义复核边界；无残留时可空数组。
- `change_records`：术语、译文、对齐或保护恢复所做的修改；初始翻译无需伪造 before/after，无修改为空数组。

guard 支持 contract 形式：字段名数组、`required_fields`/`required` 数组、字符串或 `{name:...}` 的 `fields` 数组、`fields` 对象、JSON-Schema 风格 `properties`，或直接的字段模板对象。若实际合同不是这些形式，应按原意人工保留字段，不能把 guard 不支持误判为“合同不存在”。

## 7. 状态与文件保存

即使失败也要保存可编辑实际成果（若已有）、来源/已检查输入、失败原因和缺口。`partial` 列出未完成 ID；`failed` 可用合同允许的空主结果，但不能填造示例翻译；`not_determinable` 用于证据不足而不是运行崩溃。

模型、服务、平台版本和运行耗时由实际记录支持；否则 `unknown`/`not_recorded`。synthetic 示例不得进入正式 sources，正式运行也不得沿用 synthetic case_id。

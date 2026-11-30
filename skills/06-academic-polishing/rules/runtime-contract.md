# 运行、结果与异常合同

## 输入

必需入口：`/input/case.json` 与 `/input/task.md`。材料路径以实际输入为准，全部读取后再决定正文范围。`output_contract` 优先取 `case.json` 的同名字段；若实际任务把它放在其他明确位置，应原样复制到 `result.output_contract` 并按其中声明交付。找不到正文与找不到可选补充材料是不同异常，不能统称为“无材料”。

中间抽取、分块映射和阶段结果放 `/app/work`。尽早写入可识别的 `partial`，再逐节完成；最终可编辑成果、修改台账和 `result.json` 放 `/app/output`。

## result.json 最小结构

```json
{
  "case_id": "verbatim-input-id",
  "output_contract": {},
  "status": "partial",
  "primary_output": {"path": "polished.md", "media_type": "text/markdown"},
  "sources": [{"source_id": "src1", "path": "/input/materials/source.md", "locator": "Abstract", "role": "original_text"}],
  "uncertainty": [],
  "material_gaps": [],
  "human_review": [],
  "change_records": {"path": "changes.json", "readable_path": "changes.md", "count": 1},
  "qa": {
    "automated": {"path": "qa-report.json", "status": "pass"},
    "manual": {"readback": "complete", "back_translation": "not_applicable", "notes": ""}
  }
}
```

如果 `output_contract` 是对象，`result` 还要具有其声明的全部字段并满足其格式；可以在顶层先复制全部合同字段，再填实际结果，同时保留 `output_contract` 原对象以便逐项审计。不能用固定示例覆盖真实合同，不能丢失合同里的数组、嵌套对象或未知扩展字段。

`status` 含义：

- `complete`：指定范围全部处理，必需产物齐全，脚本通过，未决项不影响合同完成。
- `partial`：已交付真实可编辑部分，但超长、预算、缺材料、未决冲突或脚本问题使范围未完成。必须写 `completed_scope`、`remaining_scope`（若合同允许可作为扩展字段）及对应原因。
- `failed`：核心正文不可读、没有可交付正文或运行中断；仍写已核验来源、错误和部分台账。

`uncertainty` 是语言或材料含义不确定项；`material_gaps` 是缺失/不可读材料；`human_review` 是需要人决定的冲突。三者不能互相替代，也不能用空数组掩盖已知问题。

## 来源与修改记录

- `source_id` 在结果和台账中稳定唯一；路径使用实际运行路径，定位精确到章节/页码/句段。PDF 抽取记录页码和抽取文件，不能伪造原文没有的行号。
- 每条修改记录指向原始句来源；对数字、公式、引用、图表或关键论断的触碰必须在 `semantic_review.readback` 明确守恒结论。
- `changes.json` 与 `changes.md` 条数与 ID 一一对应；无语言修改的完整稿也必须有非空的 `none` 台账。
- `change_records.count` 等于 JSON 数组长度。`result.qa.automated` 如实复制最终报告状态；失败不能被写成通过。

## 异常处理

| 情况 | 处理 |
|---|---|
| `case_id` 缺失 | 保留为 `null`，记 `material_gaps`；不虚构 ID，通常 `partial/failed` |
| 正文缺失或不可读 | 不生成“润色稿”；保存失败结果和实际错误，`failed` |
| 可选材料缺失 | 对可完成部分工作，标出未核实内容，通常 `partial` |
| 术语表内部冲突 | 不自行选译法；原样保留冲突词并列 `human_review` |
| 文体/受众不明 | 采用保守默认，写 `uncertainty`；不冒充特定期刊适配 |
| 编码混乱 | UTF-8 严格读取失败即报告；不得静默用替换字符覆盖事实 |
| 公式、引用、图表混杂 | 按受保护块处理；分块不能跨 token，运行保护检查 |
| 超长输入 | 依章节/段落/句分块，维护全篇编号与术语状态；未处理部分明确列出 |
| 重复运行 | 无新的具体错误则输出不变；有错误仅做局部编辑并再次回扫 |
| QA 失败 | 修复正文/台账/合同后重跑；保留失败报告，不能把状态写成 `complete` |
| 模型请求/时间预算耗尽 | 保存已完成的可编辑稿和台账，标 `partial` 与剩余范围，不伪造完整结果 |

## 可编辑格式

Markdown、TXT、LaTeX、Office 等按合同交付。本 Skill 的通用默认是 `polished.md`；若合同指定 DOCX、LaTeX 或其他可编辑格式，应同时满足指定文件名和格式，不能只交 JSON。若平台要求 Office/图表产物预览，应实际渲染并检查 PDF/PNG；当前通用纯文本流程不创建虚假的预览。

# writing_plan.json 数据约定

计划只保存从实际材料读到的内容和明确标注的作者判断。完整空模板见 `templates/writing_plan.template.json`，合成示例见 `examples/synthetic/input/writing_plan.json`。

## sources[]

```json
{
  "citation_key": "stable-key",
  "title": "来源原题名",
  "authors": ["原作者1", "原作者2"],
  "year": "2024",
  "venue": "原期刊或会议",
  "doi": "可选；只有来源出现时才填",
  "url": "可选 HTTP(S) URL",
  "source_path": "materials/paper.md",
  "text_path": "PDF 时可选：extracted/paper.pdf.txt，相对 work",
  "locator": "source-key 或 page=2 或 line=10",
  "metadata_excerpt": "包含上述题名、作者、年份、来源及所填 DOI 的连续原文"
}
```

`metadata_excerpt` 必须逐字（空白可折叠）出现在 `source_path` 的实际文本中；PDF 的摘录在 `text_path` 中核对。`locator` 为 HTML/Markdown 锚点、页码或行号。字段没出现就留空并让 QA 报部分完成，不猜 DOI、年份或 venue。`verification.online_verification` 始终为 `not_checked`，本地匹配不是外部数据库认证。

## claims[]

```json
{
  "claim_id": "C-BG1",
  "section": "background | related_work | gap | contributions",
  "claim_type": "literature_fact | author_judgment | own_method | own_result | pending_evidence",
  "statement": "与稿件块中逐字一致的具体论断（不含引文和 HTML 注释）",
  "citation_keys": ["stable-key"],
  "support_note": "为什么摘录支持该论断；文献事实必填",
  "strength_supported": false,
  "evidence": [{
    "citation_key": "stable-key（文献事实必填）",
    "source_path": "materials/paper.md",
    "text_path": "可选",
    "locator": "source-key",
    "excerpt": "支持该具体论断的原文连续摘录"
  }]
}
```

稿件对应块必须有且只有一个 `<!-- claim:C-BG1 -->`，引文键集合与计划一致。一个块不要放多个 claim。本文方法/结果的 evidence 不需要 citation_key，但必须有原文摘录。

## groups[]

```json
{
  "group_id": "G1",
  "group_type": "problem | method | technical_route",
  "title": "组名",
  "comparison_dimensions": ["问题设定", "评价方式"],
  "comparison": "稿件中逐字出现的跨工作比较文字",
  "claim_ids": ["C-RW1", "C-RW2"]
}
```

至少两项论断、两个引文来源。稿件组标题附近添加 `<!-- group:G1 -->`。

## gaps[]

```json
{
  "gap_id": "GAP1",
  "gap_type": "common_limitation | uncovered_scenario | conflict",
  "statement": "稿件空白块中逐字出现的表述",
  "basis_claim_ids": ["C-RW1", "C-RW2"],
  "inference": "从前提到空白的逻辑",
  "response_contribution_ids": ["CON1"],
  "scope_limit": "不能推出的范围"
}
```

空白块添加 `<!-- gap:GAP1 -->`。`conflict` 至少两条已引论断、两个来源。gap statement 若是作者推导，另建 `author_judgment` claim 并显式标记。

## contributions[] 与 anchors[]

```json
{
  "contribution_id": "CON1",
  "claim_id": "C-CON1",
  "contribution_type": "method | experiment | theory | resource | analysis",
  "statement": "稿件贡献块中逐字出现的贡献表述",
  "method_anchor": "materials/own-paper.md#method",
  "evidence_anchors": ["materials/own-paper.md#fig-1"],
  "scope": "材料实际支持的数据、条件和边界"
}
```

自动锚点来自 Markdown 标题、HTML `id`、Figure/Fig./Table/图/表标签和 PDF 页码。复杂 PDF 可在计划 `anchors[]` 注册：

```json
{"anchor":"materials/own.pdf#page=4", "kind":"result", "source_path":"materials/own.pdf", "text_path":"extracted/own.pdf.txt", "locator":"page=4", "excerpt":"该页实际结果原文"}
```

自定义锚点仍须通过摘录与定位核对。锚点存在只证明可定位，贡献语义对应仍由 Agent 和作者核对。

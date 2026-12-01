---
name: reference-citation-manager-v2
description: 当任务要求依据真实稿件和文献材料插入或删除引文、调序并连锁改号、解释性去重、转换文献格式、核验 DOI/Crossref 元数据或审计全文一致性时使用；支持 Markdown/TXT/DOCX 与 BibTeX/RIS/EndNote/CSL JSON。不用于无材料写作、猜造引文或元数据、以词面相似代替语义支持、把查无记录或网络失败认定为伪造，亦不替代作者处理领域争议或保证复杂 Office 文档完全兼容。
---

# 参考文献与引用管理 v2

## 不可省略的两阶段协议

先在 `/app/work` 保存检查，再依据实际材料作决定，最后应用到 `/app/output`。不得把候选生成当作语义判断，不得补造 DOI、页码、引文、证据或在线结果。

1. **仅检查**：运行部署路径中的命令，生成 `/app/work/inspection.json`。

   ```bash
   python3 /skills/weekly-skill/scripts/run_case.py --input /input --work /app/work --output /app/output --inspect-only
   ```

2. **阅读并决定**：Agent 必须阅读 `/input/task.md`、实际稿件、实际文献条目及可用的声明证据文档，同时阅读 inspection 中的 `claims`、`citation_candidates`、`dedup_candidates`、`reference_mapping`、`diagnostics`、`parser_failed` 和 `conversion_loss_ledger`。按 `/skills/weekly-skill/rules/decision-schema.md` 写 `/app/work/decisions.json`；即使决定不做语义修改，也显式写入 `{}`。词面候选和精确引文匹配都不证明文献在语义上支持论断。
3. **应用**：运行：

   ```bash
   python3 /skills/weekly-skill/scripts/run_case.py --input /input --work /app/work --output /app/output
   ```

   仅在任务允许且确需在线核验时追加 `--verify-online`。Apply 要求已有 schema 2.0 inspection，**不会自动重新运行 inspection，也不会重写或覆盖它**；它只重新发现输入、重建清单并核对指纹和决定锚点。稿件、任务、合同、文献库或证据变化，或 inspection 被改动，均须显式重新检查并重新阅读、重建决定，不能沿用旧 ID。
4. **复核**：读取 `/app/output/result.json`、`changes.json`、`verification.json`、`coverage.json`，并检查 result 中的 `uncertainty`，逐项核对必需动作、引用/文献表、格式限制及未决事项。不得用成功措辞掩盖 `partial`、`failed` 或未做事项。

## 六类动作及证据边界

| 动作键 | 执行方式与限制 |
|---|---|
| `citation_insertion` | 以 inspection 的 `claim_id` 定位句子，以稳定 `entry_id` 指定来源；`rationale` 记录 Agent 的语义判断，`evidence.quote` 必须在所指条目字段或声明证据文档中逐字存在。精确匹配只证明文字存在，不证明蕴含、因果或论断为真。无充分材料则不插入并说明阻塞。 |
| `renumbering` | 插入、数字引文删除和 `block_moves` 后，按改后正文（含图注、附录）的首次出现顺序重建数字标签和参考区。旧参考项只按 DOI、arXiv、citation key 或唯一最长规范化题名匹配，绝不按文献库顺序猜测；无法唯一解析的引用会报错。 |
| `dedup` | DOI/arXiv/题名/作者/年份只生成有界 blocking 候选。每对须显式 `merge`、`reject` 或 `defer`；未决定和 defer 均保留并进入不确定性。merge 须指定候选两端中的 keep/remove；字段冲突留痕，禁止链式或竞争合并。会议扩展版与期刊版不得仅因相似而合并。 |
| `format_conversion` | 从 BibTeX、RIS、EndNote tagged 或 CSL JSON 生成同步 BibTeX/RIS 及 GB/T 7714—2015 或受限 APA7 文献表。解析致命错误使结果 failed；影响输出条目的转换损失使结果 partial。不得猜补缺失字段。 |
| `source_verification` | 默认离线，只区分缺 DOI、DOI 语法和“未在线核验”；显式联网仅查询 Crossref，并保存状态、查询 URL、响应摘要及字段比较。404、网络不可用、响应错误和元数据不匹配分别报告，均不得被解释为伪造证明。 |
| `consistency_audit` | 检查断号、悬空/未引数字、未转换作者—年份标记、参考区编号、必备字段、孤立条目、未决候选及未满足必需动作；机械检查不替代语义复核。 |

## 标识、状态与覆盖

- 文献的 `entry_id` 是稳定身份；方括号数字只是本次排版标签，会随删除、调序和首次出现顺序变化。merge 以 remove→keep 别名延续引用；不得把数字标签当跨运行主键。`claim_id`、`block_id`、`candidate_id` 也只属于本次 inspection 快照。
- `success` 表示机械检查及必需动作覆盖通过；`partial` 表示仍有未决/阻塞、非致命核验问题、转换损失或格式/预览限制；`failed` 表示致命解析、关键一致性错误或输入/决定/运行异常。缺 DOI 默认仅提示，只有 `require_doi=true` 或请求在线核验等实际规则触发时才按实现降级。
- `action_coverage` 始终列出六个动作。`output_contract.required_actions` 可显式声明必需动作；未提供时才从任务措辞推断。必需动作最终为 blocked/failed 会进入 `unaddressed_required_actions` 并使结果不能为 success。
- `action_dispositions` 可报告 completed/not_applicable/blocked/failed 及理由，但不能把机械观测到的 blocked/failed 伪报为 completed；冲突保留 `observed_status` 并记为 `decision_conflict`。详见 USAGE 和决定契约。

## APA7 与 DOCX 限制

- APA7 仅提供简单期刊文章的机械性格式化，必须配合 `citation_style=author_date`，文献表按实现规则排序且不加数字标签；拒绝 bracket/superscript 的数字 APA。非 article、缺题名或超过 20 位作者记录 `apa7_format_limitations` 并产生 partial；被转换条目缺作者/年份、无法安全重映射的既有无编号 APA 文献表等输入错误会产生 failed。不得声称覆盖完整 APA7。
- DOCX 对改动段落把新文本分配到既有 `w:t` 节点，无文本节点时才追加 run；不删除既有 run/非文本对象，并检查未改段落序列化是否保持不变。参考标题复用，旧参考项段落重建，附录保留。跨章节非标题移动、参考区移动、跨 XML 容器移动等不安全操作会拒绝。
- DOCX 默认调用本机 LibreOffice/soffice 与 pdftoppm 生成真实 PDF/PNG 预览；可用 `options.office_preview=false` 或合同同名字段显式关闭，`--office-preview` 可显式开启。工具缺失或渲染失败会记录 preview 状态并使结果 partial，不伪造预览。保留节点不等于完整 Office 互操作或视觉一致，复杂域、修订、文本框、脚注/尾注等仍须人工审阅。

## 输出与合同

交付可编辑稿、`references.md`、`library.bib`、`library.ris`、`result.json`、`changes.json`、`verification.json`、`coverage.json`、审计快照和 ZIP；DOCX 另交 `manuscript.md` 与 `docx_audit.json`。`result.json` 保留 `output_contract` 的自定义顶层字段，并保存完整合同快照；与标准运行字段同名时以实际运行值为准。输出路径、失败降级、测试和运行预算见 `USAGE.md`。

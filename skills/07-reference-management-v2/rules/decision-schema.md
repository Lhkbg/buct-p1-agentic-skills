# Agent 决定文件契约

决定文件必须为 `/app/work/decisions.json`，且只能在 `/app/work/inspection.json` 已生成、Agent 已阅读 inspection 和实际来源材料后编写。完整协议使用 `/skills/weekly-skill/scripts/run_case.py`；apply 不会替调用方重新检查或更新决定锚点。

## 1. 顶层结构与示例

顶层只允许 `citation_insertions`、`citation_deletions`、`block_moves`、`dedup_decisions`、`options`、`action_dispositions`。无语义动作时写 `{}`。各动作列表若出现，必须是对象列表；不能用 `null` 代替列表或对象。

```json
{
  "citation_insertions": [
    {
      "claim_id": "C0001",
      "entry_ids": ["published2024"],
      "position": "before_punctuation",
      "rationale": "Agent 阅读实际摘要后，认定其直接支持该句的方法比较结论",
      "evidence": {
        "source_entry": "published2024",
        "locator": "abstract",
        "quote": "来源摘要中实际连续出现的原文"
      }
    }
  ],
  "citation_deletions": [
    {"claim_id": "C0002", "number": 3, "reason": "该引文与当前论断无关，按任务要求删除"}
  ],
  "block_moves": [
    {"block_id": "B0004", "before_block_id": "B0002", "reason": "按任务要求移动该完整标题节"}
  ],
  "dedup_decisions": [
    {
      "candidate_id": "D0001",
      "action": "merge",
      "keep": "published2024",
      "remove": "preprint2023",
      "reason": "实际记录具有相同 arXiv ID，且正式版字段明确对应该预印本"
    },
    {"candidate_id": "D0002", "action": "reject", "reason": "会议扩展版包含不同研究内容，保持独立"},
    {"candidate_id": "D0003", "action": "defer", "reason": "实际全文不足，暂不能确认是否同一作品"}
  ],
  "options": {
    "bibliography_scope": "cited",
    "citation_style": "bracket",
    "reference_format": "gbt7714",
    "require_doi": false,
    "office_preview": true,
    "verification_deadline_seconds": 45
  },
  "action_dispositions": {
    "source_verification": {
      "status": "blocked",
      "reason": "本例离线运行，未声称完成 Crossref 在线核验"
    }
  }
}
```

以上仅是结构示例；ID、quote 和理由必须来自当前案例，不得照抄为真实证据。严格校验失败通常由 runner 写成 `status=failed`，不是“忽略该字段后继续”。

## 2. 通用定位与严格性

- `claim_id`、`block_id`、`candidate_id` 和 entry ID 必须来自本次 inspection；apply 核对输入 manifest/fingerprint 与 inspection 的 decision fingerprint。陈旧、未知或被改写的定位会失败。
- `entry_id` 是稳定条目身份，正文数字只是可变化的显示标签。merge 后 remove ID 可作为别名解析到 keep，但输出只保留 keep。不得按数字或文献库顺序推断身份。
- 顶层、各决定、evidence、options 和 disposition 中的未知字段都会报 `InputError`；显式 `null` 不能绕过类型检查。相同 claim 的多个插入、相同 claim 的多个删除、重复移动、重复候选决定或冲突操作也会失败。
- 当前实现没有 metadata override 字段。不得借 decisions 猜改 DOI、作者、题名、年份、页码或核验状态；需要元数据修正时，应依据实际来源/在线结果形成可审计材料并人工处理。

## 3. `citation_insertions`

每项只允许 `claim_id`、`entry_ids`、`position`、`rationale`、`evidence`。

- `claim_id` 必须定位 inspection 的句子；apply 还核对该句原文和偏移。每个 claim 至多一个插入决定，多来源须合并到同一个非空、无重复的 `entry_ids` 列表。
- `rationale` 是至少 8 个非空白字符的字符串，应说明 Agent 阅读实际材料后的语义支持理由。多个条目共用一个 rationale 时，应清楚说明各自作用；脚本只机械验证下述一个 evidence 来源，不因此证明所有条目的支持关系。
- `position` 为 `before_punctuation`（缺省）或 `after_punctuation`。前者在句末终止标点存在时插到标点前。插入先形成 `[@entry_id]` 中间标记，最终再按所选样式转换。
- `evidence` 必须为对象，只允许 `source_entry`、`locator`、`quote`、`source_document`：
  - `source_entry` 必须是 inspection 条目，且解析 merge 别名后属于本次 `entry_ids`。
  - `locator` 和 `source_entry` 必须是非空字符串；`quote` 必须是非空精确字符串，缺失、空字符串或伪造 quote 均失败。
  - 未给 `source_document` 且 locator 为 `title`、`abstract`、`note`（也接受 `field:title` 等形式）时，在对应 inspection 字段中执行区分大小写的连续子串匹配。
  - 使用实际证据文档时，以相对 `source_document` 或文档形式的 locator 指向 manifest 中已声明/发现的证据；绝对路径、未知或有歧义的文件名会失败。匹配记录文档路径、SHA-256 与字符偏移。
- 返回的 match 仅表示 `exact=true` 的原文定位，`semantic_support` 明示为 `agent_asserted`。**精确 quote 验证不是 entailment、语义支持或真实性证明**；Agent 仍须阅读足够上下文，不能只凭题名或关键词插入。

## 4. `citation_deletions`

每项允许 `claim_id`、`number`、`entry_id`、`reason`，其中 reason 必须非空。

- 删除范围仅限该 claim 起止偏移中的既有数字引文。`number` 必须为正整数；`entry_id` 必须为非空字符串，并通过 inspection 的旧参考号映射及 merge 别名定位。
- 可给 number、entry_id 或二者；二者同时出现时合并命中的删除目标。均省略时，删除该句范围内所有数字引文。一个数字组中未删除的号码会保留并重新格式化。
- 找不到匹配引文、claim 失效或与其他编辑重叠会失败。该机制不用于猜测性删除任意作者—年份文字。

## 5. `block_moves`

每项允许 `block_id`、`reason` 以及恰好一个 `before_block_id` 或 `after_block_id`；目标不能是自身，reason 必须非空。

- 普通块一次移动一个块。标题块移动会携带到下一个同级/更高级标题之前的完整节；after 目标若为标题，会定位到该目标完整节之后。
- 参考区及其所属标题节不可移动，也不能把正文移入生成的参考区。标题节不能相对其内部块移动。
- 非标题块不能移动到标题目标，也不能跨所在章节或章节边界；此类操作应移动完整标题节，或提供明确修订稿。
- DOCX 另要求移动段落和目标属于同一 XML 父容器；跨容器移动和不安全参考区重写会失败。每次移动后重新计算参考区边界，附录标题不得丢失。

## 6. `dedup_decisions`

每项允许 `candidate_id`、`action`、`keep`、`remove`、`reason`；action 只能为 `merge`、`reject`、`defer`，reason 至少 4 个非空白字符。候选只来自有界 blocking，不代表已确认重复。

- **merge**：keep/remove 必须恰好对应该候选的 left/right，且不能相同。实现保留 keep 的冲突字段值，把 remove 独有字段补入 keep；字段值冲突写入 uncertainty，merge change 另存 keep/remove 及候选的 signals/conflicts。不得仅凭作者、年份或低分题名相似合并；预印本/正式版也须有实际同一作品证据。会议扩展版与期刊版默认保持独立。
- **reject**：确认该候选不应合并，两条保持独立；不得提供 keep/remove。它是对候选的明确处理，不等于证明两条毫无关系。
- **defer**：证据不足时明确暂缓，两条保持独立；不得提供 keep/remove。defer 与未决定一样留下不确定性，并使 dedup 覆盖保持 blocked，因此通常为 partial。
- 条目已被 remove 后又作为 keep/remove、同一条目被多次 remove、或先作 keep 后被 remove 等链式/竞争组合会失败。围绕已由另一候选显式 merge 删除的条目所做的 reject/defer 可保留为审计记录，但不会复活该条目。

## 7. `options`

只允许以下键；建议显式写出关键选项以避免依赖推断：

| 键 | 允许值与行为 |
|---|---|
| `bibliography_scope` | `cited`（默认常见行为）或 `all`。all 把未引条目追加到输出；明确格式转换且未限定范围时，实现可默认 all。 |
| `citation_style` | `bracket`、`superscript`、`author_date`。author_date 只能与 APA7 配合；APA7 必须 author_date，数字 APA 会失败。 |
| `reference_format` | `gbt7714` 或 `apa7`。未指定时可从合同/任务识别 APA7，否则默认 gbt7714。APA7 仅限简单期刊文章的机械输出。 |
| `require_doi` | 布尔值；也可由 output_contract 同名字段提供。true 时缺 DOI 进入 source_verification 不确定性并产生 partial；false 不把缺 DOI 当伪造。 |
| `office_preview` | 布尔值。CLI `--office-preview` 的开启效果优先于 options，options 优先于合同。未指定时 DOCX 默认 true，文本稿不执行 Office 预览。 |
| `verification_deadline_seconds` | 1–120 的数字，默认 45；是所有可选 Crossref 请求共享的单调时钟预算，不是每条各自获得完整时长。 |

若 options 未指定 citation style，APA7 默认 author_date，其他格式默认 bracket，合同可请求 superscript。`require_doi` 和 scope 的合同值也会按实现读取，但最终值必须符合上述枚举/布尔约束。

## 8. `action_dispositions`

动作键只能为 `citation_insertion`、`renumbering`、`dedup`、`format_conversion`、`source_verification`、`consistency_audit`。每项只允许：

```json
{
  "status": "completed | not_applicable | blocked | failed",
  "reason": "非空、具体、与机械产物一致的理由"
}
```

实际 JSON 中 status 只能选其中一个字符串，不能写入上述竖线表达式。Disposition 是覆盖说明，不是执行指令：

- 实现先计算机械观测，再保存 `observed_status`。声明 completed 但观测为 blocked/failed 时，最终为 failed，`disposition_source=decision_conflict`。
- 声明 not_applicable 但实际已有插入或去重决定时，同样记 decision_conflict/failed。
- 其他提供的 disposition 会给出最终报告状态和理由，同时保留机械观测；显式 blocked/failed 会使覆盖不完整、结果不能 success（若无其他 failed 条件则为 partial）。不能用措辞把未执行工作变成已完成。

## 9. 应用后必须核对

读取 `changes.json`、`verification.json`、`coverage.json` 和 `result.json`：核对插入/删除/移动/去重决定的 change records，并核对 options/dispositions 在产物与 coverage 中的实际效果；检查 `unresolved_decision`、未决/defer 候选、转换损失、来源状态及 `unaddressed_required_actions`。`evidence_quotes_validated` 只统计通过精确匹配的插入决定数，不是语义支持评分。最终报告必须保留真实 status 和 uncertainty。

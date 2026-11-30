# 人工/Agent 决定文件契约

决定文件默认位于 `/app/work/decisions.json`。脚本只执行可定位、可解释的明确决定；未知字段会记录为未应用，而不会静默忽略。

```json
{
  "citation_insertions": [
    {
      "claim_id": "C0001",
      "entry_ids": ["smith2024"],
      "position": "before_punctuation",
      "rationale": "该文献摘要直接支持此句的方法比较结论",
      "evidence": {"source_entry": "smith2024", "locator": "abstract", "quote": "原文短引"}
    }
  ],
  "citation_deletions": [
    {"claim_id": "C0002", "number": 3, "reason": "该引文不支持此句"}
  ],
  "block_moves": [
    {"block_id": "B0004", "before_block_id": "B0002", "reason": "按任务要求调换两节"}
  ],
  "dedup_decisions": [
    {"candidate_id": "D0001", "action": "merge", "keep": "published2024", "remove": "preprint2023", "reason": "arXiv ID 相同且正式条目的 journal-ref 指向该版本"},
    {"candidate_id": "D0002", "action": "reject", "reason": "题名与研究问题不同，不能因作者相同而合并"}
  ],
  "options": {"bibliography_scope": "cited", "citation_style": "bracket", "reference_format": "gbt7714", "require_doi": false}
}
```

## 约束

- `claim_id`、`block_id`、`candidate_id` 和 `entry_ids` 必须来自本次 inspection；快照不一致时脚本拒绝应用。
- 插入的 `rationale` 至少 8 个字符，且必须有 `evidence.source_entry`（属于插入条目）和 `evidence.locator`；merge/reject 的 `reason` 至少 4 个字符。证据引文只记录实际读到的文字，不要求也不允许编造页码。
- `position` 支持 `before_punctuation`（默认）和 `after_punctuation`。删除可指定 `number` 或 `entry_id`；不指定条目则删除该句全部已有数字引文，必须写明原因。
- block_moves 每次仅移动一个块；`before_block_id` 与 `after_block_id` 二选一。参考文献区不可移动。
- dedup 的 keep/remove 必须与候选两端一致。未决定候选保持独立并进入 uncertainty；禁止仅凭作者、年份或低分题名相似自动 merge。
- options：`bibliography_scope=cited|all`；`citation_style=bracket|superscript`；`reference_format=gbt7714|apa7`；`require_doi` 只在任务明确要求每条有 DOI 时开启。
- 元数据纠错不得靠决定文件凭空覆盖。先用在线核验或材料中的原始记录形成证据，再修改库快照的副本，并在 changes 中记录来源；当前脚本不执行无来源的 metadata override。

---
name: reference-citation-manager
description: 从真实稿件与 BibTeX、RIS、EndNote 或 CSL JSON 文献库完成论断级引用定位、连锁编号同步、可解释去重、格式转换、来源核验和全文一致性检查；适用于插入/删除/调序引文、预印本与正式版归并、GB/T 7714 或 APA 输出及缺失 DOI 的审计。不适用于无来源地补写论文结论、凭空生成参考文献、仅凭题名相似度自动认定语义支持、把会议扩展版与期刊版强制合并，或替代作者处理需要领域判断的争议论断。
---

# 参考文献与引用管理

## 原则

先读取 `/input/case.json`、`/input/task.md`、`output_contract` 和实际材料，再动作。不得按文件名猜内容，不得补造 DOI、页码、来源、语义支持或在线核验结果。确定性脚本负责解析、候选生成、机械改写和审计；论断是否由文献支持、预印本/会议版/期刊版是否应合并，必须由 Agent 阅读材料后在决定文件中说明理由，无法判断就保留并标记。

每次运行都保留原稿和原库快照、条目/句子定位、匹配依据、决定与修改台账。坏文件、缺失字段、歧义、网络不可用分别记录，不把“未核验”写成“真实”。

## 标准调用

在 `/app/work` 工作，最终产物放 `/app/output`：

```bash
python3 /skills/weekly-skill/scripts/run_case.py --input /input --work /app/work --output /app/output --inspect-only
```

1. 阅读 `task.md`、稿件、`/app/work/inspection.json` 中的 claims、citation_candidates、dedup_candidates 和 diagnostics。按 `rules/decision-schema.md` 写 `/app/work/decisions.json`。引用插入必须给出 claim_id、文献 ID、原文证据定位与支持理由；不支持整段末尾“兜底”引用。调序用 block_moves，删除用 citation_deletions，去重逐对 merge/reject/defer。
2. 若要求联网且允许联网，可在应用时加 `--verify-online`。离线或失败时保留 `not_checked`/`error`，绝不生成看似真实的元数据。
3. 应用并检查：

```bash
python3 /skills/weekly-skill/scripts/run_case.py --input /input --work /app/work --output /app/output
```

4. 阅读 `/app/output/result.json`、`changes.json`、`verification.json`。核对全部章节、图表注、附录、正文标记与文末列表；有未决候选、找不到的 claim/entry、缺 DOI 且合同强制要求、核验冲突或孤立项时，按实际情况报告 partial/failed 和 uncertainty。不要用措辞掩盖未做事项。

## 六类动作

- **定位插入**：从句子清单选择真正需要来源的论断；优先放在该句标点前。多引须逐条说明支持关系，多句一引须明确覆盖范围。没有语义证据就只给候选，不插入。
- **连锁同步**：脚本按修改后全文首次出现顺序重排编号，统一正文、图表注、附录和文末列表，并检查断号、悬空标记和孤立条目。移动正文块可触发全局改号。
- **可解释去重**：DOI、arXiv ID、题名、作者、年份、版本关系仅生成候选；逐对人工 merge/reject/defer。正式版与预印本可在有明确同一作品证据时合并；会议与期刊扩展版默认不合并。
- **格式转换**：保留原库快照，在 BibTeX/RIS/EndNote/CSL JSON 间解析，输出 GB/T 7714—2015 或 APA 7 文献表及同步 BibTeX/RIS。缺字段留空并报告，不猜值。
- **真实性核验**：先做 DOI 语法与字段一致性检查；可选 Crossref 在线查询并保存状态、URL 和返回字段。语法合法不等于真实存在，在线不可达不等于伪造。
- **全文一致性**：输出孤立引用、未引用条目、重复 DOI、缺失元数据、未应用决定和人工确认项。脚本不替代语义判断。

## 输出

至少交付可编辑稿 `manuscript.md` 或保留为 `manuscript.docx`、同步 `references.md`、`library.bib`、`library.ris`、`result.json`、`changes.json`、`verification.json` 和 `audit/` 快照。`result.json` 保留 case_id、原 output_contract 的全部字段及快照，并含 status、artifacts、sources、uncertainty、change_records。详细接口和失败处理见 `USAGE.md`。

# 任务要求—实现—证据映射

本表对应当前 v2 实现，不构成官方隐藏答案。所有语义结论均以实际材料和 Agent 决定为依据；所有机械结论均应能回溯到 inspection、changes、verification、coverage 或 uncertainty。

## 1. 六类动作

| 动作键 / 任务要求 | 当前实现 | 可复核证据 | 明确边界与降级 |
|---|---|---|---|
| `citation_insertion`：论断级定位与插入 | inspect 生成 B 块、C 句及词面候选；Agent 阅读实际来源后提交 claim_id、稳定 entry IDs、rationale 和 evidence；apply 在指定句子的指定位置插入 | inspection 的 claim 原文/偏移；decision；changes 的前后文；evidence.match 的字段或文档路径、偏移、哈希 | 词面重合不是语义支持；quote 必须逐字存在，但**精确 quote 匹配不是 entailment**。无有效插入决定时，必需插入动作观测为 blocked，不能伪报 completed |
| `renumbering`：插入、删除、调序后的连锁同步 | 旧参考项按 DOI→arXiv→citation key→唯一最长规范化题名映射；转成稳定 entry ID 后，按改后正文（含图注、附录）首次出现顺序重建数字和参考区 | inspection.reference_mapping / reference_number_map；changes 的 entry_number_map、old_to_new_number_map；一致性诊断 | 绝不按文献库顺序匹配未知参考项。数字标签不是稳定身份；merge 别名指向 keep。未解析正文引用、歧义或危险移动会报错 |
| `dedup`：可解释去重 | DOI、arXiv、规范化题名、作者/姓氏、年份和题目前缀建立 blocking，仅比较同块候选；逐对显式 merge/reject/defer | candidate 的 signals/conflicts/blocking_keys；决定理由；merge 字段冲突、别名及输出条目 | 候选不等于重复。reject 保持独立；defer/未决定保留并列 uncertainty，结果 partial。merge 不覆盖 keep 的冲突值；链式/竞争 merge 拒绝。会议扩展版不得自动并入期刊版 |
| `format_conversion`：BibTeX/RIS/EndNote/CSL JSON 与格式化 | 标准库解析、规范化字段，输出 GB/T 7714—2015 或受限 APA7，以及同步 BibTeX/RIS；scope 控制 cited/all | 原库快照；inspection.diagnostics、parser_failed、conversion_loss_ledger；library.bib/.ris、references.md | 致命解析为 failed；影响输出条目的未知/未转换字段等转换损失为 `conversion_loss_affects_output`，结果 partial。未影响输出的损失仍留总台账。不猜补字段 |
| `source_verification`：DOI 与注册元数据 | 默认离线语法检查；仅 `--verify-online` 查询 Crossref，使用共享截止时间并比较 DOI、题名、作者、年份、刊名、卷期页 | verification.json 的 status、query_url、时间、响应 SHA-256、checks/comparisons；result.sources | missing、invalid、离线未查、404、网络不可用、响应错误、deadline、mismatch 分开报告。任何查无/失败状态都不是伪造证明 |
| `consistency_audit`：全文一致性 | 检查数字断号/悬空/未引、APA 残留与编号、title/author/year 缺失、参考映射、未决候选和必需动作覆盖 | result.uncertainty、verification.json、coverage.json、changes.json | 关键编号/引用诊断为 failed；机械完整不等于语义正确。未引库条目和非强制缺 DOI 可仅为提示 |

## 2. 两阶段与快照证据

| 协议点 | 实现保证 | 复核方式 |
|---|---|---|
| 先 inspect-only | `/skills/weekly-skill/scripts/run_case.py --inspect-only` 生成 `/app/work/inspection.json`，包含输入 manifest/fingerprint、决定 fingerprint、claims、entries、候选和诊断 | 检查 schema_version=2.0、input_manifest、parser_failed、conversion_loss_ledger；Agent 另读实际稿件和来源 |
| 再写 decisions | `/app/work/decisions.json` 只接受决定契约中的字段；未知字段、null 误用、无效 quote 和冲突决定均失败 | 对照 `/skills/weekly-skill/rules/decision-schema.md` 与 audit/decisions.json |
| 最后 apply | apply 缺少已存 inspection 即失败；不会自动生成或覆盖 inspection，只重建当前 manifest 并核对指纹/锚点 | 改动 case/task/contract/manuscript/library/evidence 后应显式重新 inspect 并重建 decisions；不得沿用旧 ID |
| 可审计输出 | 原稿、原库、case/task 和可用证据存入 audit/snapshots；inspection/decisions 复制到 audit | result.sources、changes.json、coverage.json、verification.json、ZIP 内文件互相对照 |

## 3. 来源状态映射

| 条件 | `verification.json` 状态 | 结果解释 |
|---|---|---|
| 未提供 DOI | `missing_doi` | 默认 `missing_doi_nonfatal`；require_doi=true 或请求在线核验等规则可使 partial。缺 DOI 不是伪造证据 |
| DOI 语法不合法 | `invalid_doi_syntax` | 记录 source_verification，partial；不是在线查无 |
| 语法合法且未请求联网 | `syntax_valid_not_online_verified` | 仅语法结论；若 source_verification 为必需动作，离线覆盖为 blocked，结果不能 success |
| 在线共享预算耗尽 | `not_checked_deadline`；初始未查状态为 `not_checked` | 明确保留未检查，不推断真实性 |
| Crossref HTTP 404 | `not_in_crossref` | 只表示该次 Crossref 未收录/未找到，不证明来源不存在或伪造 |
| 网络/超时/非 404 HTTP | `online_unavailable` | 在线核验不可用，区别于 404 和 mismatch |
| 空/坏 JSON/无可用 message 或元数据 | `verification_error` | 响应或处理错误，不证明伪造 |
| 可用返回但字段不同 | `metadata_mismatch` | comparisons 标出字段；需人工核查，不自动覆盖本地值 |
| 可用返回且实现比较均通过 | `verified_online` | 仅本次 Crossref 元数据匹配，不证明论文内容或语义支持 |

## 4. 必需动作覆盖与 disposition

- 必需动作优先取 `output_contract.required_actions`；该字段必须是六个动作键组成的不重复列表。未提供时才按 task.md 的中英文模式推断。
- `coverage.json` 和 `result.action_coverage` 覆盖全部六类动作，记录 required、observed_status、最终 status、reason 和 disposition_source。最终 blocked/failed 的必需动作进入 `unaddressed_required_actions`，结果至少 partial。
- 机械观测优先于自述：没有插入却把 `citation_insertion` 声明为 completed，或离线未核验却把 `source_verification` 声明为 completed，均形成 `decision_conflict`，最终 failed 状态项并使结果 partial。
- `action_dispositions` 只支持 completed/not_applicable/blocked/failed 和非空 reason；显式 blocked/failed 不会被隐藏。not_applicable 与实际已执行插入/去重冲突时也记 decision_conflict。observed_status 始终保留，便于区分 Agent 报告与机械事实。

## 5. APA7、DOCX 与解析边界

- **APA7**：仅机械支持简单 journal article；使用 author_date，参考表不编号，拒绝 bracket/superscript 数字 APA。非 article、缺 title、超过 20 位作者记录格式限制并 partial；输出条目缺 author/year、既有无编号参考表无法安全重映射等会 failed。不得声称完整 APA7 或任意文献类型支持。
- **DOCX 文本**：只给变化段落分配既有 `w:t` 内容；无文本节点时追加 run。保留既有 run/非文本节点，检查未改段落序列化，并写 docx_audit.json。复杂对象改动产生 partial；保留节点不证明完整 Office 互操作。
- **DOCX 移动**：标题移动携带完整节；非标题跨节、参考区源/目标、跨 XML 父容器移动等被拒绝。参考标题复用，旧参考项在原参考边界内替换；新建参考区位于 `sectPr` 前，附录节点保留。
- **DOCX 预览**：默认开启本机 LibreOffice/soffice→PDF→pdftoppm→PNG；options/合同可显式 false，CLI 可显式开启。unavailable/failed 会记录 `audit/preview/preview.json` 并 partial，绝不伪造预览；成功预览也不替代人工 Office 审阅。
- **parser**：结构损坏、截断等 fatal 记录置 `parser_failed=true`，最终 failed；未知 RIS/EndNote/CSL 字段、缺 RIS title 等 conversion loss 不静默丢弃，若影响输出条目则 partial。仅有部分可解析条目不代表剩余损坏可被忽略。

## 6. 输出合同与最终状态

`output_contract` 对象先提供 result 的自定义顶层字段，再由标准运行字段填充；同名冲突以标准运行值为准，原对象完整保存在 `result.output_contract`。非对象值规范化为 `{"value": 原值}`。失败路径也尽可能保留该结构和输入快照。

- `success`：无致命 parser/关键一致性错误，无未处理必需动作或规定的 partial 项。
- `partial`：包括未决/defer、映射未决、必需动作未覆盖、核验问题、输出转换损失、APA/DOCX 限制和预览失败等；产物可继续使用，但限制不可省略。
- `failed`：致命 parser、关键一致性错误或输入/决定/运行异常。异常失败结果通常 artifacts 为空且无成功 ZIP；apply 已生成产物后判 failed 时，包内结果同样必须保持 failed，不能复用旧 success。

预算属于运行和打包约束，不是答案来源：包最多 50 文件、单文件 500 KiB、总计 2 MiB，禁止 symlink/cache；宿主 900 秒任务预算用于安排 inspect、阅读、决定、apply 与复核，并非实现内置的全局计时器或官方隐藏答案。

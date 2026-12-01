# 使用说明

## 1. 环境、输入与边界

- Python 3.10+；解析、改写、审计和打包仅使用标准库。默认不联网；只有显式 `--verify-online` 才访问 Crossref Works API。
- 稿件为 UTF-8 Markdown/TXT，或包含可解析 `word/document.xml` 的 DOCX。文献库为 BibTeX (`.bib`)、RIS (`.ris`)、EndNote tagged (`.enw`) 或 CSL JSON (`.json`)；可多库合并，但 citation key 不得重复。
- 典型输入：

  ```text
  /input/
    case.json
    task.md
    materials/
      manuscript.md          # 或 manuscript.txt / manuscript.docx
      library.bib            # 或 .ris / .enw / CSL .json
  ```

- `case.json` 应是对象并提供稳定 `case_id`，可用 `manuscript`、`library`、`materials`、`evidence` 等字段指向实际文件；无显式路径时扫描 `materials/`。稿件必须恰好一个，文献库至少一个。额外声明的文本证据必须可读，证据定位只接受无歧义的相对路径或文件名。
- 语义支持和版本同一性由 Agent 阅读实际材料后判断。脚本生成词面候选、验证证据原文并执行明确决定，不证明语义蕴含，不猜造元数据，也不把未核验或查无记录解释为伪造。

## 2. 强制两阶段运行

### 2.1 部署路径

以下路径是 Skill 部署后的准确调用方式：

```bash
python3 /skills/weekly-skill/scripts/run_case.py --input /input --work /app/work --output /app/output --inspect-only
```

第一阶段只保存 `/app/work/inspection.json` 并报告检查摘要。随后 Agent 必须阅读实际稿件、文献和声明证据，以及 inspection 中的定位、候选和诊断；依照 `/skills/weekly-skill/rules/decision-schema.md` 写 `/app/work/decisions.json`。没有语义修改时也应显式写 `{}`，不得跳过阅读。

```bash
python3 /skills/weekly-skill/scripts/run_case.py --input /input --work /app/work --output /app/output
# 仅在任务允许且要求在线 Crossref 核验时：
python3 /skills/weekly-skill/scripts/run_case.py --input /input --work /app/work --output /app/output --verify-online
```

Apply 不会静默重新检查或生成新 inspection。它要求现有 `/app/work/inspection.json` 为 schema 2.0，重算当前输入清单并核对 `input_fingerprint`、完整 manifest 和 `decision_fingerprint`。输入或定位锚点变化会失败；此时应另起明确的 inspect 阶段，重新阅读材料并重建 decisions，而不是让 apply 接受旧 ID。

也可直接调用 `/skills/weekly-skill/scripts/refman.py inspect|apply`，参数相同；`apply` 必须提供 `--output`。标准协议仍要求先写显式 decisions。`run_case.py` 在 apply 最终为 failed 时返回 1；异常会转为 best-effort failed result 并返回 2，成功或 partial apply 返回 0。

### 2.2 最小决定示例

以下 ID 必须替换为本次 inspection 的实际值；quote 必须逐字来自所指来源：

```json
{
  "citation_insertions": [
    {
      "claim_id": "C0001",
      "entry_ids": ["smith2024"],
      "position": "before_punctuation",
      "rationale": "Agent 阅读摘要后认为该研究直接支持此句所述方法比较",
      "evidence": {
        "source_entry": "smith2024",
        "locator": "abstract",
        "quote": "实际摘要中连续出现的一小段原文"
      }
    }
  ],
  "dedup_decisions": [
    {"candidate_id": "D0001", "action": "defer", "reason": "全文不足，暂不判断是否同一作品"}
  ],
  "options": {
    "bibliography_scope": "cited",
    "citation_style": "bracket",
    "reference_format": "gbt7714",
    "require_doi": false
  }
}
```

完整字段、删除/移动/merge/reject、`action_dispositions` 和严格校验见 `rules/decision-schema.md`。

## 3. 六类动作的实现规则

1. **论断级插入（`citation_insertion`）**：`claims` 给出块内句子和偏移。`citation_candidates` 仅是题名/摘要词面重合，`semantic_support` 初始为 unverified。每个 claim 只接受一个插入决定，多文献放入同一 `entry_ids`；rationale 说明语义关系，唯一 evidence 对象对其中一个插入来源做精确定位。脚本验证 quote 是条目 `title`/`abstract`/`note` 字段或声明证据文档中的连续原文，并记录偏移/哈希；这不等于支持、蕴含或事实真实性判断。
2. **删除、调序与连锁改号（`renumbering`）**：删除只处理 claim 内的数字引文；移动按块或完整标题节执行。旧参考区先映射到稳定 entry ID，再按改后全文首次出现顺序生成新数字和参考表。无匹配或歧义不会按库顺序补配，未解析正文引用会失败。
3. **可解释去重（`dedup`）**：DOI、arXiv、题名、第一作者/姓氏、年份及题目前缀形成确定性 blocking，只比较同块候选而非所有条目两两比较。候选包含 signals/conflicts；merge/reject/defer 都需理由。reject 保持独立，defer 和未决定均保留为不确定性，merge 保留 keep 并补入 remove 独有字段、记录字段冲突。链式/竞争 merge 会失败。
4. **格式与库转换（`format_conversion`）**：输出 GB/T 7714—2015 或受限 APA7 文献表以及 BibTeX/RIS。`bibliography_scope=cited|all` 控制输出范围，建议显式设置；默认通常为 cited，但在未限定范围的明确格式转换任务中可自动采用 all，以免丢弃未引条目。未被输出的条目会报告 `uncited_library_entry`。
5. **来源核验（`source_verification`）**：离线仍进行 DOI 清理和语法检查；在线时才查询 Crossref 并比较 DOI、题名、作者、年份、刊名、卷期页。保存 query URL、UTC 时间、原始响应 SHA-256 和逐项 comparisons，不保存伪造的“已验证”结论。
6. **全文一致性（`consistency_audit`）**：检查正文与参考区编号、悬空/未引数字、APA 残留标记、title/author/year 缺字段、未决候选及映射问题。语义覆盖仍需 Agent 或领域人员复核。

稳定 `entry_id` 与数字标签必须分开：entry ID 用于决定、合并别名和审计，数字只表示当前稿件中的显示顺序；APA7 不建立数字映射。claim/block/candidate ID 则绑定当前 inspection，输入变化后不得复用。

## 4. 核验状态、结果状态与必需动作

### 4.1 `verification.json` 的来源状态

| 状态 | 含义 | 不能推出的结论 |
|---|---|---|
| `missing_doi` | 条目未提供 DOI | 不证明文献不存在或伪造；默认仅 `missing_doi_nonfatal` 提示，`require_doi=true` 时使结果 partial |
| `invalid_doi_syntax` | DOI 不符合实现的语法正则 | 不是在线查无记录，也不是伪造证明；会进入不确定性并使结果 partial |
| `syntax_valid_not_online_verified` | DOI 语法合法，但本次未请求在线核验 | 不证明 DOI 已注册或元数据匹配 |
| `not_checked` / `not_checked_deadline` | 尚未检查，或本次共享在线截止时间已耗尽 | 不证明来源有问题 |
| `not_in_crossref` | 显式在线请求收到 Crossref HTTP 404 | 只表示该次 Crossref 查询未找到；不证明来源不存在或伪造 |
| `online_unavailable` | 网络、超时、非 404 HTTP 等使在线核验不可用 | 不等于 404，也不等于元数据不匹配 |
| `verification_error` | 空响应、无效 JSON、缺少可用 message/元数据等响应或处理错误 | 不证明来源不存在或伪造 |
| `metadata_mismatch` | 返回了可用 Crossref 元数据，但至少一个比较字段不一致 | 需人工核查本地与注册记录，不能自动猜改或据此判伪造 |
| `verified_online` | 本次 Crossref 响应可用，且实现执行的字段比较均通过 | 只说明本次注册元数据核验，不证明论文论断为真或语义支持成立 |

显式请求在线核验后，missing/invalid、404、不可用、响应错误、截止时间耗尽和 mismatch 等均进入相应不确定性，并按覆盖/状态规则降级。各条目可使用 `options.verification_deadline_seconds` 设置 1–120 秒的**整次核验共享截止时间**，默认 45 秒；单次请求最多 8 秒且不超过剩余时间，响应读取上限为 4 MiB。

### 4.2 `result.status`

- `success`：没有致命解析或关键一致性错误，没有未处理的必需动作、显式 blocked/failed disposition 或实现规定的 partial 项。非强制缺 DOI、未引库条目，以及 year/note/eprint/archiveprefix 的合并字段冲突可保留提示而不单独阻止 success。
- `partial`：常见原因包括未决定/defer 去重、参考项映射未决、必需动作未覆盖、影响输出的转换损失、请求的核验未通过/不可用、APA7 格式限制、复杂 DOCX 段落改动，以及预览 unavailable/failed。partial 仍可提供产物，但必须如实列出 uncertainty。
- `failed`：致命 parser 状态，或 `dangling_or_uncited_number`、`noncontiguous_references`、`unresolved_author_date_citation`、`numbered_apa_reference` 等关键诊断；无效 UTF-8/ZIP/XML、无效 decisions、陈旧 ID、危险移动等异常也由 runner 尽可能写成 failed result。异常进入 `failure_result` 时 artifacts 为空并移除旧 ZIP；若 apply 已生成产物后才因 parser/关键诊断判 failed，ZIP 可包含这些产物和 failed result，但绝不构成成功结果，也不得沿用旧 success 状态。

`--inspect-only` 的检查摘要可因 diagnostics 显示 partial；这不等于 apply 已成功。Apply 的最终状态必须以新生成的 `result.json` 为准。

### 4.3 `action_coverage` 与 `action_dispositions`

六个动作键固定为 `citation_insertion`、`renumbering`、`dedup`、`format_conversion`、`source_verification`、`consistency_audit`。若 `output_contract.required_actions` 存在，它必须是这些动作的不重复列表，并直接决定 required；否则实现用任务文本的中英文规则推断。为避免措辞漏判，重要任务应显式声明 required_actions。

`coverage.json` 与 `result.action_coverage` 保存每个动作的 required、机械观测 `observed_status`、最终 status、理由和 `disposition_source`。必需动作最终为 blocked/failed 会进入 `unaddressed_required_actions` 并产生 partial。典型例子：

- 要求插入但没有有效插入决定：观测为 blocked；即使 disposition 自称 completed，也会以 `decision_conflict` 记为 failed，不能得到 success。
- 要求来源核验却离线运行：观测为 blocked；显式联网但任一条目未得到 verified_online 时观测为 failed。
- 没有去重候选：dedup 为 not_applicable；候选全部 merge/reject 才为 completed，defer 或漏决为 blocked。

Disposition 仅允许 completed/not_applicable/blocked/failed 和非空 reason。它可显式报告阻塞或失败，也可在一致时说明完成情况；不得覆盖机械事实。completed 与机械 blocked/failed 冲突、或 not_applicable 与已执行插入/去重冲突时，最终记 failed 并保留观测值。

## 5. APA7 的明确范围

APA7 只对简单 `article`（期刊文章）提供机械格式化，不是完整 CSL/APA 引擎：

```json
{"options": {"reference_format": "apa7", "citation_style": "author_date"}}
```

- 使用作者—年份文内标签，文献表按实现规则排序且不编号；同组年份后缀由实现生成。不得选择 bracket 或 superscript，数字 APA 请求会失败。
- 输出条目为非 article、缺 title 或作者超过 20 人时，会记录 `apa7_format_limitations` 并产生 partial；没有把超过 20 位作者自动处理成完整 APA 省略格式。
- 输出条目缺 author/year 会拒绝安全标注并失败。既有参考区若有内容但不是可映射的数字项，既有无编号 APA 列表不会被猜测性重排，而是失败；应提供数字/`[@key]` 锚点或人工修订稿。
- 题名、刊名、卷期页等格式化只是当前字段模板；复杂作者角色、非期刊类型和完整 APA 排版须人工处理，不得宣称全面合规。

## 6. DOCX 保真、移动和真实预览

- 对文本发生变化的既有段落，实现用 diff 将新字符串分配到原有 `w:t` 文本节点，保留 run 和非文本节点；没有文本节点时才追加 run。分配无法保证一致会报错。复杂对象段落会记录 `docx_complex_paragraph_edit` 并产生 partial。
- 未改段落进行序列化不变检查，结果写入 `docx_audit.json`；未改标题中的格式、超链接、书签、绘图及相关包部件可原样保留。参考标题复用，旧参考项段落替换；新建参考区置于 body 的 `sectPr` 前，后续附录不被当作参考项删除。
- 标题块移动会携带完整标题节；非标题块不得跨章节或跨标题边界移动，参考区不可作为源或目标。DOCX 还要求所有移动段落与目标位于同一 XML 父容器，跨容器参考区或移动会失败。应使用明确修订稿处理这些情形。
- **DOCX 默认开启真实预览**：依次查找 LibreOffice/soffice 和 pdftoppm，LibreOffice 转 PDF，再由 pdftoppm 以 120 DPI 生成 PNG。预览记录为 `audit/preview/preview.json`，成功时包含 PDF、PNG 和页数。LibreOffice 与 pdftoppm 各阶段有 45 秒子进程超时。
- 可通过 decisions 的 `options.office_preview=false` 或 `case.json` 的 `output_contract.office_preview=false` 显式关闭；CLI `--office-preview` 强制开启。CLI 开启优先于 options，options 优先于合同，均未提供时仅 DOCX 默认开启。工具缺失为 unavailable，执行为 failed；两者都会产生 partial，不能伪造截图。
- 节点保留和预览成功都不证明所有 Office 版本完整互操作，也不证明域代码、修订、文本框、脚注/尾注或视觉阅读顺序完全正确；仍须人工打开并审阅。

## 7. 输出文件与合同保留

正常 apply 的输出包括：

```text
/app/output/
  manuscript.md | manuscript.txt | manuscript.docx
  manuscript.md                 # DOCX 输入时另有此文本 rendition
  references.md
  library.bib
  library.ris
  result.json                   # 状态、合同、来源、产物、计数、覆盖和 uncertainty
  changes.json                  # {"case_id": ..., "changes": [...]}
  verification.json             # online_requested、deadline_seconds、reports
  coverage.json                 # 与 result.action_coverage 对应的覆盖台账
  docx_audit.json               # 仅 DOCX
  reference-management-bundle.zip
  audit/
    inspection.json
    decisions.json              # work 中存在时复制
    snapshots/                  # 原稿、原库及可用的 case/task/证据副本
    preview/                    # 请求 DOCX 预览时；含 preview.json 及真实产物
```

`result.artifacts` 列出核心产物及 ZIP 的相对路径；ZIP 只打包本次 managed 文件且不包含自身。`result.counts` 包括输入/输出条目、claims、插入、删除、移动、merge 和验证过的证据引文数量。`conversion_loss_ledger` 保留解析损失记录，`sources` 同时记录输入清单与输出条目的核验状态。

`output_contract` 应为对象。其自定义字段先复制到 result 顶层，再写入 case_id、status、phase、skill_version、artifacts、sources、uncertainty、change_records、action_coverage、counts 等标准字段；同名字段以本次标准运行值为准，完整合同对象仍保存在 `result.output_contract`。非对象合同会规范化为 `{"value": 原值}`。失败路径也尽可能沿用此保留策略：异常进入 `failure_result` 时 artifacts 和 change_records 为空并记录错误；apply 已生成产物后才判定 failed 时，则保留本次实际 artifacts/change_records 和 failed 状态。

## 8. 离线合成示例、回归与自查

以下命令均从包含 `submission/` 的 v2 目录执行，使用相对包路径，不依赖个人目录：

```bash
python3 submission/scripts/test_synthetic.py
python3 submission/scripts/test_synthetic.py --include-failures
python3 submission/scripts/test_regressions.py
python3 submission/scripts/check_skill.py --root submission
```

- `test_synthetic.py` 在临时目录执行两阶段正常流程和 DOCX 往返；`--include-failures` 另测强制缺 DOI、悬空引文、坏 UTF-8 和未决定去重的预期行为。
- `test_regressions.py` 是独立离线 unittest 套件，覆盖陈旧快照、无库顺序猜配、证据 quote、action coverage、parser loss/fatal、APA7、模拟 Crossref、DOCX 节点/预览、确定性打包和有界去重等回归。网络场景使用 mock，不需要真实在线结果。
- `examples/synthetic/input/decisions.json` 是决定文件示例；`examples/synthetic/output/result.json` 是合成结构示例。测试临时生成的输出和该静态示例都不是官方评测结果、正式案例或隐藏答案，也不构成 DOI 在线真实性证明；静态示例不替代对当前版本新鲜运行结果的检查。

## 9. 运行与打包预算

- 包检查的实际硬限制为：最多 **50 个文件**，单文件最多 **500 KiB**（512,000 字节），总计最多 **2 MiB**（2,097,152 字节）。禁止 symlink、VCS/cache 目录、非普通文件、非 UTF-8 内容、常见密钥文件和个人工作区绝对路径；`scripts/check_skill.py` 同时检查必需文件、Python/JSON 语法、frontmatter 和 GitHub 占位。
- 对宿主给出的 **900 秒总任务预算**，应将其作为编排指导：优先完成 inspect、实际材料阅读和有效 decisions，再为 apply、可选联网/DOCX 预览、全文审计及失败重跑预留时间。900 秒不是 `refman.py` 内置的全局 watchdog；调用方负责总时限。在线核验另有默认 45 秒共享截止时间，DOCX 每个渲染阶段另有 45 秒超时，不能用它们替代总预算管理。
- 不依据所谓官方隐藏答案作决定；只依据输入合同、实际材料、显式决定和可复核输出报告结果。

# 使用说明

## 1. 环境与依赖

- Python 3.10+，仅标准库；解析、改写、检查和打包均离线可运行。
- 稿件：UTF-8 Markdown/TXT，或含标准 `word/document.xml` 的 DOCX。
- 文献库：BibTeX (`.bib`)、RIS (`.ris`)、EndNote tagged (`.enw`) 或 CSL JSON (`.json`)。可多库合并，但 citation key 不得重复。
- 在线元数据核验是显式可选项，使用 Crossref Works API；默认不联网。网络不可达、DOI 不存在、DOI 未提供是不同状态。
- 不需要安装或复制任何调研项目代码；本项目未捆绑第三方源码或 CSL 样式文件。

## 2. 输入布局

```text
/input/
  case.json
  task.md
  materials/
    manuscript.md          # 或 manuscript.txt / manuscript.docx
    library.bib            # 或 .ris / .enw / CSL .json
```

`case.json` 必须有稳定 `case_id`，可用 `manuscript`、`library` 或 `materials` 指向实际文件。没有显式路径时扫描 `materials/`。稿件必须恰好一个，文献库至少一个。`output_contract` 可以是任意对象；其全部字段会保留在 result 顶层及 `output_contract` 快照中。同名字段的实际运行值以标准字段为准。

## 3. 两阶段运行（推荐）

```bash
python3 scripts/run_case.py --input /input --work /app/work --output /app/output --inspect-only
# Agent 阅读实际稿件、文献和 /app/work/inspection.json，
# 按 rules/decision-schema.md 创建 /app/work/decisions.json。
python3 scripts/run_case.py --input /input --work /app/work --output /app/output
```

第二阶段会重新读取输入并核对快照指纹；输入变化会拒绝使用旧定位。若任务允许并要求联网：

```bash
python3 scripts/run_case.py --input /input --work /app/work --output /app/output --verify-online
```

也可直接调用 `scripts/refman.py inspect|apply`，参数相同；apply 必须有 `--output`。无 decisions 也能执行机械同步，但不会自动插入语义引用或合并候选。

## 4. 决定文件与六类任务

1. 在 inspection 的 `claims` 中找到精确句子，不从段落主题猜引文。`citation_insertions` 使用 claim_id、entry_ids、rationale 和 evidence。`citation_candidates` 只有词面重合，不能作为支持证明。
2. `citation_deletions` 删除指定句中的数字或 entry；`block_moves` 移动指定块。脚本按改后首次出现顺序同步正文、图注、附录和参考表。
3. `dedup_decisions` 对 inspection 的每个候选作 merge/reject/defer。exact DOI/arXiv 仍保留决定理由；同名作者、相似题目或会议/期刊关系不足以自动合并。
4. options 选择 `gbt7714` 或 `apa7`，同时输出 BibTeX 与 RIS。输出库默认只含被引项，`bibliography_scope=all` 可保留未引项。
5. 核验结果在 `verification.json`：`syntax_valid_not_online_verified` 不是真实性确认；`online_unavailable` 不是伪造证明；`metadata_mismatch` 需要人工处理。
6. `result.json` 和 `changes.json` 提供完整审计；必须查看 uncertainty 中的未决项、孤立项和格式限制。

## 5. 输出

```text
/app/output/
  manuscript.md|manuscript.txt|manuscript.docx
  manuscript.md             # DOCX 输入时另给的纯文本可编辑 rendition
  references.md
  library.bib
  library.ris
  result.json
  changes.json
  verification.json
  reference-management-bundle.zip
  audit/
    inspection.json
    decisions.json          # 提供时
    snapshots/              # 原稿与原库逐字节副本
```

`result.json` 固定包含 case_id、status、artifacts、sources、uncertainty、change_records、counts 和 output_contract。ZIP 在 result 完成后打包且不含自身。所有路径均相对输出目录，便于继续编辑和复核。

## 6. 合成示例

`examples/synthetic/input/` 是人工构造的流程示例，不是正式案例或官方答案。其 DOI 不用于联网真实性声明。运行：

```bash
python3 scripts/test_synthetic.py
python3 scripts/test_synthetic.py --include-failures
```

测试脚本将输入复制到系统临时目录，先 inspection，再把示例 `decisions.json` 复制到 work 后 apply。示例输出 `examples/synthetic/output/result.json` 已标注 synthetic，仅用于说明合同结构。

## 7. 失败与限制

- UTF-8 解码失败、DOCX ZIP/XML 损坏、BibTeX 括号未闭合、重复 key、未知 claim/entry/candidate、孤立数字引文会返回非零并尽可能写 failed result；不会用空表冒充成功。
- 缺 DOI 默认是非致命提示；只有合同或 options 设置 `require_doi=true` 才使结果 partial。无 DOI 的真实文献不应被推断为伪造。
- DOCX 以段落文本改写，保留包内其他部件和段落属性；修订、域代码、文本框、脚注/尾注、复杂 run 格式并非完整支持，需人工渲染复核。本 Skill 不声称生成 Office 渲染预览。
- 参考区识别依赖 References/Bibliography/参考文献/文献目录标题；复杂 LaTeX、作者—年份与脚注编号不是本版本的机械改写目标。
- BibTeX 宏、复杂 LaTeX 字符、RIS 私有扩展、CNKI 非标准导出需要保留原文并人工转换。脚本不会为“补齐”而猜元数据。
- 语义支持和版本同一性不能由确定性脚本证明；未读全文时必须降低结论强度并保留 uncertainty。

## 8. 自查与维护

```bash
python3 scripts/check_skill.py --root .
```

检查 UTF-8、frontmatter 仅 name/description、文件数/大小、symlink/cache/secret、个人绝对路径、Python/JSON 语法、合成标识和 GITHUB_URL 占位。维护改动后必须重跑正常与失败测试，并在提交目录外的 review 报告记录真实命令和局限。

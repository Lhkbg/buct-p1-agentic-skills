# 真实验证记录

验证时间：2026-11-30 06:59:08 UTC。范围仅为本提交脚本和**显式 synthetic** 输入/受控故障注入；没有运行组织方三个固定案例、官方 DeepSeek Harness、白板或基础 Agent 对照，也不声称官方测试通过或产生基准增益。

完整原始输出保存在同目录 `test-results.txt`，测试代码为 `tests/test_translation_workflow.py`。所有测试现场临时写入系统临时目录并清理，没有把故障文件混入提交示例。

## 1. Skill 官方结构检查器

实际执行：

```bash
python3 /tmp/brain-skills/skill-creator/scripts/check_skill.py submission --name literature-translation
```

真实输出：

```text
OK: 22 files, 89200 bytes
```

这里 `submission` 是实际交付的绝对 submission 目录，命令展示使用短路径。检查器退出码为 0。另用静态审计确认 SKILL.md frontmatter 只有 `name`、`description`，所有交付文件可按 UTF-8 读取。

## 2. synthetic 正常路径

对 `submission/examples/synthetic/` 的五个构造段，依次真实运行 `translation_qa.py`、`render_bilingual.py`、`result_guard.py`。

观察和持久化结果：

| 步骤 | 真实结果 | 证据 |
|---|---|---|
| QA | exit 0；`QA pass: 0 errors, 0 warnings, 0 info` | `submission/examples/synthetic/qa.example.json`：5 source、5 translation、5 aligned、5 locked terms |
| 双语渲染 | exit 0，生成可编辑 Markdown | `bilingual.example.md` 含五组 Source/Translation、跨页 s003 的块证据、术语账及 raw 公式/引用，无残留保护 token |
| 合同检查 | exit 0；`Result guard pass: 0 errors` | `result-guard.example.json` 为 pass，`result.example.json` 保留 `synthetic-en-zh-001` 与全部示例合同字段 |

这些是接口和规则级结果。synthetic 引文、页码、公式不构成真实科学证据。

## 3. Mutation/失败路径实测

实际命令：

```bash
python3 review/tests/test_translation_workflow.py
```

结果：**Ran 17 tests，OK，退出码 0，本次耗时 4.637 秒**。测试内每个 QA/CLI 的预期退出码均被断言；总测试通过不是把失败路径误当成功，而是证明脚本正确拒绝了注入错误。

| 测试 | 注入/场景 | 被断言的实际行为 |
|---|---|---|
| 01 | 未修改的 synthetic 数据 | QA exit 0、pass、0 error/warning，5 段对齐 |
| 02 | `水凝胶→水凝凝胶`、`储能模量→储存模量` | QA exit 1，检出 `TERMINOLOGY_MISSING` 与 `TERMINOLOGY_FORBIDDEN` |
| 03 | `12.5%→15.2%` | QA exit 1，检出 `NUMBER_MISMATCH` |
| 04 | 删除 `$G' = G_0(1 + \omega^2)$ | QA exit 1，检出 `FORMULA_MISMATCH` |
| 05 | 删除 `[1]` | QA exit 1，检出 `CITATION_MISMATCH` |
| 06 | 删除跨页段 s003 的 translation row | QA exit 1，检出 `MISSING_SEGMENT` |
| 07 | 重复 s005 translation row | QA exit 1，检出 `DUPLICATE_TRANSLATION_ID` |
| 08 | 将 s003 的长译文复制到不同源段 s002 | QA exit 1，检出 `DUPLICATE_TRANSLATION`，证明不是只查重复 ID |
| 09 | 删除 `25 °C` 的单位 | QA exit 1，检出 `UNIT_MISMATCH` |
| 10 | `无染料→有染料` | QA exit 1，检出 `NEGATION_MISSING` |
| 11 | `可能降低→会降低` | QA exit 1，检出 `QUALIFIER_MISSING` |
| 12 | `尽管→并且` | QA exit 1，检出 `RELATION_MISSING` |
| 13 | 受控 protected source/work translation 中丢失两个 token | QA exit 1，检出 `PROTECTED_TOKEN_MISMATCH` 与 `FORMULA_MISMATCH` |
| 14 | JSON 写成 `{not-json` | QA exit 2、报告 `input_error`/`INPUT_ERROR`，没有沿用正常报告 |
| 15 | renderer 分别收到缺段、重复 ID | 两种均 exit 2，目标 Markdown 未生成 |
| 16 | result 缺 `main_output`、伪造 case_id、QA fail 却写 success | guard exit 1，同时检出 `MISSING_CONTRACT_FIELD`、`CASE_ID_MISMATCH`、`STATUS_QA_CONFLICT` |
| 17 | 正常 renderer + guard | renderer exit 0、五组 Source；guard exit 0/pass |

关键必验项覆盖结论：

- **术语漂移：**测试 02 实际检出。
- **数字、公式、引用丢失/改变：**测试 03、04、05 分别实际检出。
- **漏段：**测试 06 实际检出。
- **重复：**测试 07（重复 ID）与 08（相同译文错配不同源段）均实际检出。
- **其他：**单位、否定、限定、关系、保护 token、坏输入和结果合同失败路径均实际执行。

## 4. 资源与安全边界审计

最终目录审计共 **26 个文件**（包括本报告），最大文件为 `submission/scripts/translation_qa.py`，22,873 bytes；总量远低于 2 MiB。静态审计无下列问题：

- 文件数未超过 50，合计未超过 2 MiB，单文件未超过 500 KiB。
- 无 symlink、`__pycache__`、`.pyc`、`.pytest_cache` 或 VCS 元数据。
- 三个 Python 文件均通过 `ast.parse`，全部资源可按 UTF-8 解码。
- 没有检测到 macOS/Linux 常见个人用户目录形式的绝对路径；交付中的 `/input`、`/app` 是官方运行契约路径。
- check_skill 的敏感文件名检查无报错；未写入 token、密钥或个人凭据。
- `submission/GITHUB_URL.txt` 第一行精确为 `PENDING_USER_PUBLIC_GITHUB_URL`，第二行为 `SKILL.md`。

## 5. 未验证与限制（不得扩写为成功）

- 未运行官方固定论文、真实 PDF/OCR、正式模型翻译和三次重复对照，因此没有真实性/流畅性提升百分比、时间节省或官方评分。
- QA normal pass 仅覆盖已配置规则。测试 10–12 证明 lexical alarm 能触发，不证明否定作用域、因果方向或指代一定正确；SKILL.md 明令再做语义复核。
- mutation 测试使用英语→中文；其他语言对的 markers 未实测。无兼容 rules 时必须禁用该组自动检查并人工复核。
- 图片公式、特殊引用、未列单位、源 PDF 本身缺页或 source map 错页仍可能需要人工；不能由这些 synthetic 结果推断全部真实排版均可处理。
- 公开 GitHub URL 仍为 PENDING，用户尚未提供，不得伪造公开仓库或宣称附加分。

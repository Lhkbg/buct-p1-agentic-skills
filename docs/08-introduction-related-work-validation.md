# 验证报告（自构造 synthetic，非官方测试）

验证日期：2026-11-30（UTC）；运行环境：Python 3.12.4。以下均为本地实际执行结果，不是组织方固定三案例、白板、基础 Agent 对照或官方测评。

## 1. 资源与结构检查

在本题目录执行：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 submission/scripts/check_skill.py --root submission
```

实际退出码：**0**。实际输出：

```json
{"status": "pass", "files": 34, "bytes": 123405, "limits": {"files": 50, "file_bytes": 512000, "total_bytes": 2097152}}
```

另行遍历测得 submission 最大单文件 **28,483 bytes**；symlink 0，cache 0。检查器覆盖 UTF-8、Python/JSON 语法、仅 name/description 的 frontmatter、触发/邻近非触发描述、密钥模式、个人/工作区绝对路径、文件数与大小、合成标识和 GitHub 占位。该检查器是本提交脚本，不是官方检查器。

## 2. 正常与失败测试

执行：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 submission/scripts/test_synthetic.py
```

实际退出码：**0**；顶层结果 `status=pass`、`synthetic=true`、`official_test=false`。所有临时目录均建在 `/tmp` 并自动清理。

| 测试 | 实际观察 | 关键断言/错误码 |
|---|---|---|
| normal | `success` | 2 个合成来源、7 条 claim；合同自定义字段与完整快照保留；所有要求的产物存在；重复运行 result 与主稿逐字节一致 |
| no_source_citation | `partial` | 检出 `citation_source_missing`，同时如实报告计划/稿件键集合的 `claim_citation_mismatch` |
| contribution_without_figure_or_result | `partial` | 检出 `contribution_without_result_anchor` |
| gap_without_evidence | `partial` | 检出 `gap_without_evidence` |
| metadata_mismatch | `partial` | 检出 `metadata_mismatch` |
| required_section_missing | `partial` | 检出 `required_section_missing` |
| vague_and_strength_markers | `partial` | 同时检出 `vague_background` 与 `overstrength_claim` |
| missing_plan_and_draft | `partial` | 输出明确 `[待补证据]` 骨架，保留合同，不生成新来源 |
| malformed_case | `failed` | runner 非零退出，result 含 `input_or_runtime_error` |

正常样例的主稿、references、证据矩阵、分组、空白链、贡献对照、QA、修改记录和 result 已实际生成到 `submission/examples/synthetic/output/`，全部保持合成标识。

## 3. 独立 QA 入口

另在 `/tmp` 用同一合成输入先运行 runner，再单独执行：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 submission/scripts/qa.py \
  --input submission/examples/synthetic/input \
  --work /tmp/introrel-standalone-work \
  --output /tmp/introrel-standalone-output
```

runner 退出码 **0**，standalone QA 退出码 **0**；后者实际输出 `{"phase": "qa", "status": "success", "errors": 0, "warnings": 0}`。这验证了渲染后可重读产物并独立核对，而非仅调用渲染器内部自检。

## 4. 开发中发现并修复的问题

- 挂载工作区的路径别名导致 `resolve()` 后的包含关系误判；改为先做相对路径、绝对路径和 `..` 的词法约束，不再对挂载别名作错误拒绝。随后正常样例通过。
- 显式 `method` 锚点曾因附近“图1”文本被误分类为 figure；改为按显式 id 本身分类。随后贡献锚点检查通过。
- 缺草稿最初只出现在 result.uncertainty，未进入独立 QA 错误集合；已补 `draft_missing` 并重跑全套测试。

这些记录是开发调试事实，不应被解释为相对其他方案的质量增益。

## 5. 局限与未覆盖

- 未获得/运行组织方三个固定科研案例，未做基础 Agent 与 Skill Agent 对照，未测耗时、改写轮次、资源成本或科研写作质量增益；不作任何官方测试或增益声明。
- 当前 synthetic 覆盖 Markdown 文本；未在测试中覆盖真实 PDF 提取、扫描 OCR、复杂 LaTeX、DOCX 修订、脚注和多语言混排。PDF 代码路径支持 `pdftotext`/平台提取文本，但仍需实际案例验证。
- 摘录与定位匹配只证明本地文本来源一致，不证明语义蕴含；claim 类型、分组合理性、空白逻辑和 `strength_supported` 仍需 Agent/作者阅读判断。
- 本地元数据匹配不是 Crossref/Semantic Scholar 在线真实性认证；URL/DOI 未提供或不匹配会保留不确定性，不猜测。
- 空泛/强度正则可能误报合法技术语境；复杂章节结构和所有未锚定事实句不能被穷举检查。
- 三个 GitHub 项目未在本环境完整运行，调研中的优劣为本题适配分析，不是基准结论。

## 6. 阻塞与发布状态

- `submission/GITHUB_URL.txt` 按要求保持 `PENDING_USER_PUBLIC_GITHUB_URL`；没有可用用户公开仓库 URL，且本任务明确禁止公开仓库，因此未创建或发布仓库。
- 未执行赛事提交，未修改其他题目录。除上述正式固定案例与真实 PDF 未覆盖外，本地交付和 synthetic 验证无未解决阻塞。

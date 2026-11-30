# 真实验证报告

日期：2026-11-30 UTC。所有测试均为本包自带的 **synthetic** 最小工程；`official_test=false`。未访问组织方三个固定案例、白板或官方 harness，未运行基础 Agent 对照，不声称官方通过、评分或相对增益。

## 环境与可用性实测

实际执行 `command -v` 和版本查询：

| 工具 | 结果 |
|---|---|
| `pdflatex` | 可用；pdfTeX 3.141592653-2.6-1.40.25，TeX Live 2023/Debian |
| `xelatex` / `lualatex` | 可执行文件存在；本轮合成项目未用它们编译 |
| `bibtex` | 可用；BibTeX 0.99d，TeX Live 2023/Debian |
| `biber` | 可用；biber 2.19；本轮没有 biber 工程项目实测 |
| `latexmk` | 可用；4.83（2024-01-31），记录环境但主循环直接调用引擎 |
| `kpsewhich` / `pdftoppm` / `pdftotext` | 可用；正常工程使用 pdftoppm 生成真实 PNG |
| `tectonic` | 缺失；未声称运行或支持已实测 |
| Python | 3.12.4；脚本只用标准库 |

完整版本、平台和依赖哈希见 `logs/normal-build-report.json`。

## 执行命令

在 `submission/` 下运行：

```bash
python scripts/test_synthetic.py --artifacts /tmp/latex-skill-validation-artifacts
python scripts/check_skill.py
```

测试只写 `/tmp`；再将选定文本日志和测试摘要复制到包外 `review/`。真实 PDF/PNG 在临时目录生成、验签和检查，测试结束由临时目录机制清理；Skill 和 review 不混入二进制或缓存。

最终测试摘要：`test-results.json`，**10/10 pass**。资源检查输出：`check-skill-result.json`。

## 正常工程端到端

`examples/synthetic/input/project/main.tex` 明确指定 pdfLaTeX，含子文件、编号公式、表格、两个交叉引用和 BibTeX。

- 结果：`status=success`、`converged=true`、3 个 TeX pass、1 次 BibTeX、QA errors=0。
- 第 1 轮出现首轮未定义 ref/citation 和 rerun；第 2 轮仍有 citation；第 3 轮 `diagnostic_counts={}`。这验证了多轮而不是把首轮 warning 误判为最终失败。
- 本轮新 PDF 以 `%PDF-` 验签，SHA-256：`a990425b3f47b11557e4245ec406f2f3197e84cd914a5c6293edc12669707073`。
- 由该 PDF 实际渲染首页 PNG，SHA-256：`49e789d13bd74d352227d091fc85e8755c197b2269642a493fcb09a2454e0dad`。
- 已读取并目视检查 PNG：公式 `E=mc²` 编号 (1)，正文 Equation (1)、Table 1、引用 [1] 均解析；表格值 1.25/2.50 保持，未见溢出。
- 证据：`logs/normal-pass-03.tex.log`、`logs/normal-bibtex.console.log`、`logs/normal-build-report.json`。

## 复现、快照和合同

- 两个隔离 work/output 目录、相同输入和 `SOURCE_DATE_EPOCH=946684800`：最终 PDF 字节完全一致，SHA-256 同为上述值。
- 原引擎 PDF SHA-256 为 `440fb5d18b38bd7d527522297a5cdb6c55b7257da7b6928bf3e2de0f34c2b397`。开发实测发现 pdfTeX trailer `/ID` 随绝对工作路径变化；fixed-epoch 模式只将两个 ID 改为“ID 置零后 PDF 的 SHA-256 前 128 位”，保留 `pdf_engine_sha256` 和 `pdf_normalization`。未改写页面内容。
- `--resume` 测试添加一个注释和 change note，保留编辑并生成 run_002；自动 diff 恰好记录 `project/main.tex` 一项，来源备注配对成功。
- `case_id=synthetic-latex-build-qa-001` 和 output_contract 的全部 7 个原字段均保留；三个 required_artifacts 均验真。
- 原始输入清单、source_snapshot、当前 source 和 changes 输出均由端到端运行实际生成。

## 故障注入、定位与最小修复

| 测试 | 修复前真实结果 | 定位与级联控制 | 临时副本中的最小修复 | 修复后真实结果 |
|---|---|---|---|---|
| 缺宏包 | `failed`，无 PDF | `missing_package`，main.tex:2；unique-source inference；root_cause=true。引擎下一 token 行为第 3 行，保留 `engine_line=3`；fatal 为 cascade candidate | 删除唯一且未使用的 `\usepackage{definitely_missing_latex_qa_package}` 行 | success，2 pass，真实 PDF |
| 未定义引用/Bib | `partial`，有 PDF | main.tex:9 `undefined_reference`、main.tex:10 `undefined_citation`；静态 QA 也报两个缺失 key | `eq:missing→eq:present`，`missing2026→fixture2026`，各一次 | success，3 pass，静态/日志 QA 无错误 |
| 语法错误 | `failed`，无 PDF | `syntax_error`，main.tex:7；唯一 `\frac` 推断并明确标 confidence；后续 fatal 为 cascade | `y = \frac{1}{2 .` → `y = \frac{1}{2} .` | success，2 pass，真实 PDF |
| 溢出 | 真实日志 `Overfull \hbox (392.15211pt too wide)`，lines 5–6；QA error | 引擎直接行号 | 测试横线 `1.2\paperwidth→0.5\paperwidth`，不是缩放表格 | success，overfull 数量 1→0 |
| 缺 `\input` 文件 | `failed`，无 PDF | `missing_file`，main.tex:5；唯一 source reference inference | 本项只测诊断，不伪造 absent-file | 检出目标达成 |
| 模板必填项 | 静态要求额外 `date` | `template_required_field`，field=date | 不填假日期 | 检出目标达成 |

对应 before/after build report 与真实 `.tex.log` 均在 `logs/`。测试脚本还断言致命故障只有一个 primary，后续 fatal 被标为 cascade candidate。

## 缺编译器诚实失败

另用空 `PATH` **模拟**缺编译器（不是声称当前环境没有 pdflatex）：`build.py` 返回 1，报告 `status=failed`、`tool_error.category=missing_compiler`、`pdf=null`，并明确“不生成或声称 PDF”。证据：`logs/missing-compiler-build-report.json`。

## 资源检查

`check_skill.py` 实测 pass：26 个 UTF-8 文件，总计 120244 bytes；限制为 50 文件、单文件 512000 bytes、总计 2097152 bytes。检查含 YAML 仅 name/description、触发/邻近非触发、Python AST、JSON、合成标记、GITHUB placeholder、symlink/cache/secret/个人绝对路径。

## 已知局限与阻塞项

1. 未运行官方固定案例或官方 DeepSeek Harness，无法据此声称相对基础 Agent 的质量/效率增益。
2. 实测集中在 pdfLaTeX + article + BibTeX；xeCJK/ctex、复杂期刊模板、Biber、长表、多层 import、动态生成 label/cite 和非 UTF-8 工程仍需相应实测。
3. 文件栈与宏展开不是完整 TeX 语法分析器；唯一源码命令推断可能不适用于宏生成或多处同名命令，此时保留不确定性。
4. 静态数字 token 变化只是提醒，不能证明科学数值对错；公式含义、编号意图、列宽可读性仍需 Agent/人工对照材料与完整 PDF。
5. PNG 默认仅首页，不能据此声称所有页面已视觉检查；PDF 是完整产物。
6. trailer ID 规范化仅匹配一对 32 位十六进制 ID，且只在显式 fixed-epoch 模式启用；其他引擎/加密或线性化 PDF 不保证字节一致。
7. `GITHUB_URL.txt` 按任务要求保持 `PENDING_USER_PUBLIC_GITHUB_URL`；未创建公开仓库、未提交或发布任何内容。
8. 当前沙箱 `/input` 实际存在，但内容是另一合成任务 `synthetic-methods-001`（中文“方法与实验”，材料无 `.tex`），不是本题 LaTeX 输入。依据 SKILL 的邻近非触发边界，没有将其误当作 LaTeX 工程，也没有写入 `/app/output`；本题端到端实测使用自己的明确标记 synthetic 工程。

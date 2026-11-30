# LaTeX Build QA 使用说明

## 能力与限制

这是一个面向 Agent 的通用 LaTeX 工程构建与 QA Skill：识别根文件/模板/引擎，执行有上限的 TeX + BibTeX/Biber 构建，分类定位日志，检查引用、Bib、溢出、缺文件和模板空项，保留原快照/diff，并交付可编辑源码和真实预览。它**不会**自动重写科学内容，也不能仅凭静态规则证明公式符号、数值和版式语义正确；这些必须由 Agent 对照材料和实际 PDF 检查。

实现仅使用 Python 标准库，无第三方 Python 包，无网络安装，不执行项目 Makefile 或 shell escape。构建需要 `pdflatex`、`xelatex` 或 `lualatex`；含 Bib 时需要 `bibtex` 或 `biber`。`pdftoppm` 和 `pdfinfo` 可选。缺工具会诚实报告，不生成假 PDF/PNG。

## 快速开始

在官方运行环境中：

```bash
python /skills/weekly-skill/scripts/run_case.py \
  --input /input --work /app/work --output /app/output
```

立即查看：

```text
/app/output/result.json
/app/output/discovery.json
/app/output/qa_report.json
/app/output/logs/run_001/build-report.json
```

若主文件不唯一或题面指定入口：

```bash
python /skills/weekly-skill/scripts/run_case.py \
  --input /input --work /app/work --output /app/output \
  --root manuscript/main.tex --engine xelatex
```

路径必须相对于 `/input` 的材料副本。初始运行后，在 `/app/work/source` 做最小编辑，并添加 `/app/work/change-notes.json`（格式见 `rules/runtime-contract.md`）。随后：

```bash
python /skills/weekly-skill/scripts/run_case.py \
  --input /input --work /app/work --output /app/output --resume
```

不要再次运行不带 `--resume` 的初始化到同一目录；脚本会拒绝，防止覆盖修改。每轮输出新的 `logs/run_NNN`，并同步当前源码到 `/app/output/source`。

## 固定 epoch 与复现

```bash
python /skills/weekly-skill/scripts/run_case.py \
  --input /input --work /app/work --output /app/output \
  --source-date-epoch 946684800
```

此后 resume 也传相同值。记录包含实际引擎/Bib/Python 版本、逐轮 argv/cwd/返回码、aux 状态、`.fls` 依赖和宏包/字体哈希。pdfTeX 的 trailer ID 可能随工作绝对路径变化；显式 fixed-epoch 模式只规范化这一 ID，同时保留引擎原哈希、规范化方法和最终哈希。默认模式不做此处理，也不声称跨路径字节一致。

手工复建以 `build-report.json.rebuild.engine_command_template` 为准，在根文件目录执行；含 Bib 时按 `bibliography_runs` 的实际工具执行，再重复 TeX 至稳定。完整依赖环境需与报告一致。

## 独立工具

发现工程（分析成功不代表编译成功）：

```bash
python scripts/discover.py --input examples/synthetic/input \
  --source examples/synthetic/input --output /tmp/discovery.json
```

单独构建（所有测试/临时产物必须在 `/tmp`）：

```bash
python scripts/build.py \
  --source examples/synthetic/input/project --root main.tex \
  --work /tmp/latex-work --logs /tmp/latex-logs --engine pdflatex \
  --source-date-epoch 946684800
```

解析已有真实日志：

```bash
python scripts/parse_log.py --log /tmp/latex-logs/pass-01.tex.log \
  --source examples/synthetic/input/project --root main.tex \
  --output /tmp/parsed.json
```

只运行 QA：

```bash
python scripts/qa.py --input examples/synthetic/input \
  --source examples/synthetic/input/project --root main.tex \
  --build-report /tmp/latex-logs/build-report.json --output /tmp/qa.json
```

从已有真实 PDF 渲染：

```bash
python scripts/render.py --pdf /tmp/latex-logs/main.pdf \
  --output /tmp/latex-render --stem main
```

## 最小合成示例

`examples/synthetic/input/` 是明确标记的合成输入，不是官方案例。正常根文件为 `project/main.tex`，含一个编号公式、两个交叉引用、一个数值表和一个合成 Bib 条目。`broken/` 下三个独立故障工程分别覆盖缺宏包、未定义引用/文献和语法错误。

端到端示例：

```bash
python scripts/run_case.py --input examples/synthetic/input \
  --work /tmp/synthetic-work --output /tmp/synthetic-output \
  --source-date-epoch 946684800
```

预期接口形状见 `examples/synthetic/output/result.json`；该文件仅为**示意输出**，不包含预生成正式答案，也不证明任何官方测试。真实测试报告和日志在提交包外的 `review/`。

运行全部正常/失败/修复/复现测试：

```bash
python scripts/test_synthetic.py --artifacts /tmp/latex-skill-test-artifacts
python scripts/check_skill.py
```

测试使用真实可用 TeX；另通过清空 PATH 模拟缺编译器，必须返回 failed 且无 PDF。测试不会把 PDF 或缓存写回 Skill 包。

## 状态与故障处理

- `success`：真实构建收敛，QA 和合同无错误。可选 PNG 不可用时仍可成功，但限制中明确只有 PDF。
- `partial`：已有可编辑源码/可能有真实 PDF，但引用未解析、溢出、Bib 失败、达到轮次上限或合同产物缺失。
- `failed`：缺编译器、根文件无法确定、主构建 fatal 或输入异常。输入异常也尽量保留 result.json。
- 缺包/字体：记录实际缺失名称与位置，按模板和发行版处理；不要从不可信来源下载或擅自替换科学符号。
- 引用首轮未解析：先运行 Bib 和后续 TeX；若状态稳定仍未解析，停止并修 key，不空转。
- 溢出：查看日志行区间和实际预览，调整内容/列宽，而非全局缩放。
- 编码：分析器对非 UTF-8 输入采用替换字符仅用于诊断，不重写原文件；此类工程需人工确认编码。

完整规则见 `rules/checklist.md`、`rules/error-taxonomy.md` 和 `rules/runtime-contract.md`。第三方调研、许可证边界和真实测试局限见包外 `review/`。

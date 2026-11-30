---
name: latex-build-qa
description: 适用于需要识别 TeX 工程或指定模板、实际编译、按文件行号诊断根因、最小修复公式/表格/引用/Bib、迁移模板并交付可编辑源码和真实 PDF/PNG 与可重复构建证据的科研写作任务；不适用于仅润色纯文本、不读取实际材料的论文生成、无 TeX 工程的通用写作、伪造缺失编译结果或替代科学事实审查。
---

# LaTeX Build QA

## 触发与边界

当任务包含 `.tex`/`.cls`/`.sty`/`.bib`、指定期刊或学位模板、编译错误、公式/表格/交叉引用修复或可重复 PDF 交付时启用。若只是 Markdown 润色、文献观点综述或没有 LaTeX 产物的写作，走邻近写作流程，不运行编译器。实际材料永远是事实依据；文件名、领域标签和示例不是数据。

## 必守流程

1. 完整读取 `/input/case.json`、`/input/task.md`、`output_contract` 和实际工程。不得假设主文件、模板、编译器或文献内容。保存合同全部字段。
2. 初始化并立即留下诚实结果：
   ```bash
   python /skills/weekly-skill/scripts/run_case.py --input /input --work /app/work --output /app/output
   ```
   主文件或引擎明确但自动识别有歧义时，用 `--root 相对/main.tex --engine xelatex`。返回码：0 成功，3 有部分产物/未解决 QA，1 构建失败，2 输入或运行异常。非零也先读结果，不得删除证据。
3. 读 `/app/output/discovery.json`、最新 `logs/run_*/build-report.json` 和 `qa_report.json`。先修唯一 `root_cause=true` 的最早致命错误；`cascade_candidate=true` 的后续错误不得单独指导修改。未解析引用、溢出、缺文件和模板空项是独立 QA，不得以“有 PDF”代替通过。
4. 只在 `/app/work/source` 修改。对照原稿和材料，采用能保持原意的最小编辑；不要批量重排、全文字体替换、删除内容来消除错误或缩放表格来掩盖溢出。每个语义/数值/引用修改在 `/app/work/change-notes.json` 添加 `path`、`reason`、`source`（可用 `line`、`before`、`after`）。来源必须指向实际材料位置；材料不足就保留并标记，不补造。
5. 按 `rules/checklist.md` 和 `rules/error-taxonomy.md` 检查公式符号与编号、表格数值和列宽、引用/Bib、模板必填项。脚本只能发现部分问题，Agent 必须对照源材料与预览做语义检查。
6. 增量重建，不重新复制输入覆盖修改：
   ```bash
   python /skills/weekly-skill/scripts/run_case.py --input /input --work /app/work --output /app/output --resume
   ```
   每轮读取新日志，直至收敛或明确阻塞。需要固定时间戳时，两轮都加相同的 `--source-date-epoch 946684800`；此模式只规范化 PDF trailer ID，正文和时间戳仍由真实 TeX 生成。
7. 最终确认 `/app/output/result.json` 的 `case_id`、原合同字段、`status`、`sources`、`uncertainty`、`change_records` 均存在且属实。交付 `source/` 全部可编辑工程、`source_snapshot/`、最新日志、QA、diff；只有签名验证通过的新 PDF 才复制到 `preview/`，`pdftoppm` 成功时才声明 PNG。缺编译器、宏包、字体或渲染器时分别报告 `failed`/`partial` 和限制，绝不伪造预览。

## 修改纪律

- 缺宏包：先确认包是否使用、是否随模板提供及发行版依赖；不得为通过编译而删除实际使用的功能。
- 未定义命令/语法：查看首个根因的源码上下文和括号/环境，避免级联误修。
- 公式：保持符号、上下标、编号和 `\label`/`\eqref` 一致；不把编号公式随意改为无编号。
- 表格：逐值对照材料；用列说明、对齐和宽度修复溢出，禁止靠缩小隐藏错误。
- 引用/Bib：键必须能回溯到提供的 `.bib`/材料；不虚构文献。多轮状态不变而引用仍未解析时停止重复编译并报告。
- 模板：保留模板类和必需结构，不覆盖官方文件；空项或冲突需人工确认。

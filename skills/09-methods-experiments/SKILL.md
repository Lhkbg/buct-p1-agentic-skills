---
name: grounded-methods-experiments
description: 从实际代码、配置、日志、数据说明和实验记录提取并逐项对齐方法与实验章节，生成带来源的证据索引、参数表、训练/验证/测试设置、数据划分、基线公平性、复现命令、具体失效限制和作者追问；适用于补写或核查方法与实验章节、整理可复现清单、定位条件冲突。不适用于无材料编造参数或结果、仅做语言润色、写引言/文献综述、替作者裁决冲突、把日志数值当测试集结果，或宣称脚本已实际复现外部实验。
---

# 有来源的方法与实验章节

## 两阶段调用

先读取 `/input/case.json`、`/input/task.md`、完整 `output_contract` 和实际材料。在 `/app/work` 工作，最终产物放 `/app/output`。不得按文件名或领域标签猜内容。

```bash
python3 /skills/weekly-skill/scripts/run_case.py --input /input --work /app/work --output /app/output --inspect-only
```

读取原文件和 `/app/work/inspection.json`。PDF 可先用脚本调用 `pdftotext`；失败时用平台 PDF 工具，在 `text_path` 指向的提取文本中保留换页符，并用 `page=N` 定位。随后按 `rules/extraction-protocol.md`、`rules/evidence-schema.md` 和空模板创建：

- `/app/work/methods_plan.json`：步骤、参数、分阶段设置、数据及划分、基线与指标、复现、限制、冲突/缺口；所有来源事实带 `source_path + locator + excerpt`。
- `/app/work/manuscript.md`：可编辑正文，每个结构化事实块保留对应 HTML 锚点；训练、验证、测试分别成节。未知值写 `[待作者确认]`，不得为通顺补默认值。

再渲染并独立核对：

```bash
python3 /skills/weekly-skill/scripts/run_case.py --input /input --work /app/work --output /app/output
```

`render.py` 只转写 Agent 已写内容；`qa.py` 在写作后单独验证证据摘录/定位、参数和步骤来源、正文锚点与值、阶段归属、种子/版本/划分、基线同预算和统计、未标缺口及合同。阅读 `qa_report.json` 后修改计划或正文并重跑，不得修改检查器隐藏问题。

## 写作硬约束

1. 每一步写清输入、操作、输出和判断条件；判断分支也来自材料，未知就追问。
2. 参数表含名称、值、单位（无单位显式为 `null`）、作用对象、阶段和来源；正文参数值必须与计划一致。
3. 训练/验证/测试分别记录硬件、软件版本、种子和重复次数；不得把训练日志的指标写成测试结果。
4. 数据集写版本、规模、预处理步骤及三类子集的数量、比例、随机方式、种子和用途。
5. 基线写版本、预算及是否同预算；本文与基线使用同一指标集合，写明统计量、重复次数和种子集合。
6. 复现清单含代码版本、环境、数据获取和实际命令；命令有来源不等于已执行。限制必须指向具体失效场景、后果和适用范围。
7. 冲突保留观察值，不择一掩饰；所有缺口和冲突进入 `author_questions.md` 并在正文显式标记。

输出 `methods.md`（或合同指定文件名）、`methods_plan.json`、`parameter_table.md`、`evidence_index.md`、`reproducibility.md`、`author_questions.md`、`qa_report.json`、`change_records.json` 和 `result.json`。`result.json` 保留 `case_id`、原 `output_contract` 全字段及快照、`status`、`sources`、`uncertainty`、`change_records`。有 QA 错误或开放追问时为 `partial`，输入无法解析为 `failed`；只有无错误且无开放追问才为 `success`。脚本核对不替代语义审查或真实实验复跑。

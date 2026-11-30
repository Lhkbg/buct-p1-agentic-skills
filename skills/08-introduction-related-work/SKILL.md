---
name: grounded-introduction-related-work
description: 基于给定论文、文献与图表结果起草可编辑的引言和相关工作，按问题或方法路线比较文献，用已引限制、未覆盖场景或冲突推导研究空白，并逐条对齐贡献、方法锚点与实验证据；适用于写引言、整理相关工作、补论断级引用、核对贡献和生成证据矩阵。不适用于无来源地扩写文献综述、凭空补参考文献或 DOI、仅凭相似题名判定支持关系、把作者判断伪装成文献事实，或替代作者裁决材料未回答的科学争议。
---

# 有来源的引言与相关工作

## 先读后写

读取 `/input/case.json`、`/input/task.md`、完整 `output_contract` 与实际材料。不得依据文件名或领域标签猜内容。PDF 要读取实际页面；脚本可用 `pdftotext`，不可用时使用平台 PDF 工具，并在证据中同时记录原 PDF 相对路径、提取文本相对路径和页码。

在 `/app/work` 工作，最终产物放 `/app/output`：

```bash
python3 /skills/weekly-skill/scripts/run_case.py --input /input --work /app/work --output /app/output --inspect-only
```

阅读原文件及 `/app/work/inspection.json`，再按 `rules/evidence-schema.md` 创建：

- `/app/work/writing_plan.json`：来源元数据、逐条论断及原文摘录、分组比较、空白推导链和贡献锚点。
- `/app/work/manuscript.md`：可直接编辑的研究背景、相关工作、研究空白和贡献。引用落在具体论断所在块；每块一个 `claim` 锚点。作者判断写 `[作者判断]`，缺证据写 `[待补证据]`。

随后渲染并独立核对：

```bash
python3 /skills/weekly-skill/scripts/run_case.py --input /input --work /app/work --output /app/output
```

## 写作约束

1. **背景具体化**：从来源支持的问题设定、技术约束和评价条件切入，不写“近年来受到广泛关注”等空转铺垫。
2. **分组后比较**：按问题、方法或技术路线分组，在问题设定、假设、数据、评价和适用条件等共同维度比较；不得逐篇摘要拼接。
3. **空白有前提**：每条空白绑定已引 `basis_claim_ids`，类型只能是共同限制、未覆盖场景或冲突；写清推导、对应贡献与边界。没有依据就标 `[待补证据]` 并部分完成。
4. **贡献可定位**：每条贡献绑定本文方法锚点和实际图、表或结果锚点，数值与适用范围不得超出材料。脚本验证锚点和摘录存在，不代替语义判断。
5. **事实分层**：`literature_fact` 必须有逐来源摘录和引文；`own_method`/`own_result` 必须回到本文材料；`author_judgment` 与 `pending_evidence` 必须显式标记。不得把摘录存在声称为机器已证明语义蕴含。
6. **写作与核对分离**：先交稿，再运行 `qa.py` 检查引文键、论断锚点、证据覆盖、元数据、空白前提、贡献对照、空泛/强度措辞和合同。根据报告修改草稿或计划后重跑，不能修改检查器来隐藏问题。

## 输出与异常

输出 `manuscript.md`、`references.md`、`evidence_matrix.md`、`related_work_groups.md`、`gap_chains.md`、`contribution_alignment.md`、`qa_report.json`、`change_records.json` 和 `result.json`。`result.json` 保留 `case_id`、原 `output_contract` 全部字段及快照、`status`、`sources`、`uncertainty` 和 `change_records`。

无计划或无草稿时仍输出明确的待补骨架，状态为 `partial`；引文无来源、空白无依据、元数据不匹配、贡献无图表/结果对应或关键章节缺失也为 `partial`，不得编造引用补洞。输入 JSON/UTF-8 无法解析等阻断性错误为 `failed`。本地来源匹配不表示在线真实性核验；细节见 `USAGE.md`。

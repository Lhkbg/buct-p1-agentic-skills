# 运行与输出合同

- 固定输入为 `/input/case.json`、`/input/task.md` 和实际材料；固定工作区 `/app/work`，最终产物 `/app/output`。
- `case_id` 非空；`output_contract` 为对象。合同原字段复制到 result 顶层，同时原样保存在 `output_contract` 快照。`case_id/status/sources/...` 等标准运行字段以实际值为准，快照仍保留任何同名原字段。
- `deliverable_filename` 可指定 `.md/.txt/.tex` 主稿文件名；`required_sections` 可附加合同章节；`required_artifacts` 可列出必须产物；`citation_style` 的确定性检查支持 `pandoc/markdown` 与 `latex/cite`。
- 无网络、无文献、PDF 提取失败或证据不完整均不得触发编造。能够留下可编辑骨架时状态 `partial`；输入合同或文本无法读取时状态 `failed`。
- `sources` 保存元数据和本地核对状态；`uncertainty` 保存错误、警告和人工确认项；`change_records` 保存输入/草稿/计划摘要、产物摘要和 QA 记录。
- 主稿是纯文本可编辑产物，不要求 Office/PDF 渲染；本题没有请求 Office/slide/diagram 成品，因此不生成虚假预览。
- 脚本默认离线，不调用 Crossref、Semantic Scholar 或生成模型。Agent 的语义阅读与计划编写发生在渲染前；QA 是独立确定性后处理。
- 重复运行使用相同输入和 work 文件时产物内容确定；standalone QA 会在 change_records 追加一次核对记录。

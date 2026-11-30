# 题面要求—实现—证据映射

| 题面动作 | 实现规则 | 可复核证据 | 明确边界 |
|---|---|---|---|
| 论断级引用插入定位 | 将稿件切成 B 块和 C 句；Agent 依据实际文献内容填写 insertion；脚本只在指定句末插入 | inspection 的 claim 原文、decision 的 rationale/evidence、changes 的前后文 | 关键词候选不代表语义支持；无决定不自动插入 |
| 插入/删除/调序同步 | 删除旧参考区，按修改后正文（含图表注、附录）首次出现顺序建立 old/key→new 映射，再统一替换 | changes 中 number_map、每个 citation 变更；verification 的 dangling/noncontiguous 检查 | Markdown/TXT 与 DOCX 段落；复杂域代码、文本框和脚注需人工确认 |
| 可解释去重 | DOI/arXiv 规范化、题名相似度、作者重叠、年份/类型冲突形成候选；只执行显式 merge/reject/defer | candidate 的 signals/conflicts、决定理由、merge 的别名映射 | 同作者不同文献、会议/期刊扩展版不误并；未决不合并 |
| BibTeX/RIS 等转换 | 无第三方依赖解析 BibTeX、RIS、EndNote tagged、CSL JSON；字段标准化后输出 BibTeX/RIS 与 GB/T 或 APA | 原库快照、解析诊断、同步 library 与 references | 不猜缺失卷期页；宏、复杂 LaTeX、CNKI 私有变体可能需预处理 |
| 来源真实性与元数据核验 | DOI 仅作语法检查；可选 Crossref 查询并比对题名/年份/作者，保存 URL、状态和 mismatch | verification.json 的每条状态；不可达为 not_checked/error | 语法合法不证明真实；网络失败不证明伪造；不缓存或伪造响应 |
| 全文一致性 | 检查缺条目、孤立条目、重复 DOI、缺 DOI、断号、未应用决定、参考区同步 | result.uncertainty、verification.diagnostics、changes.json | 语义对应仍需 Agent/领域人员逐句确认 |

## 输出合同保留策略

结果以原 `output_contract` 的对象字段为基础，再填入本 Skill 的标准字段，同时在 `output_contract` 中保存完整原对象。若合同含 `status`、`sources` 等同名键，标准运行时值优先，原值仍可从 `output_contract` 回溯。artifacts 使用实际存在的相对路径；失败时也写 result.json，并区分输入错误、材料不足与未决判断。

## 状态

- `success`：机械完整性检查通过，所有要求的决定已应用；允许存在不影响合同的非强制 DOI 提示。
- `partial`：仍有未决定去重、定位失败、强制 DOI 缺失、元数据冲突或部分格式限制。
- `failed`：输入/文件损坏导致无法形成可信稿件；仍保留错误、快照和合同字段。

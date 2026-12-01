# GitHub 成熟项目调研与 v2 方法取舍

调研日期：2026-12-01。调研对象是公开仓库说明、README 摘要及 GitHub issue/discussion 摘要；本记录不声称完成了这些项目的全量源码审计。v2 仅借鉴可复核的设计思想，未复制或捆绑第三方源代码、CSL 样式文件或测试答案。

## 1. 项目与方法映射

| 项目 | 公开材料中可确认的方法或问题 | 对 v2 的具体影响 |
|---|---|---|
| JabRef | 重复检测讨论将 DOI、arXiv 等标识符规范化与比较作为入口；另有 issue 直接讨论重复解析的 $O(n^2)$ 成本和 DOI 的 URL/LaTeX 形式变体。 [JabRef #6707](https://github.com/JabRef/jabref/issues/6707) [JabRef #16579](https://github.com/JabRef/jabref/issues/16579) | 采用 DOI/arXiv 规范化、题名/作者/年份 blocking 和信号—冲突台账；候选只进入显式 merge/reject/defer，不把相似度当同一性证明。千条合成回归检查避免对全部条目做两两题名比较。 |
| Zotero Better BibTeX | 文档和讨论区分自动生成的 citation key 与 pinned key；固定后的 key 是持续引用身份，而非当前显示顺序。 [Citation Keys](https://github.com/retorquere/zotero-better-bibtex/wiki/Citation-Keys/7a1ece3bfa33c9f44f3756dfc9cb899b2fe3de77) | 将稳定 `entry_id` 与可变数字标签分开；决定、合并别名和审计使用 entry ID，正文编号在每次修改后按首次出现顺序重建。 |
| Manubot | `manubot cite` 以 citation key 为输入生成 CSL JSON 书目元数据。 [Manubot README](https://github.com/manubot/manubot/blob/main/README.md) | 采用“稳定标识符→规范化记录→渲染”的流水线；DOI 清理与在线元数据比较解耦，本地记录不会被注册返回值静默覆盖。 |
| Citation.js | 仓库说明列出 BibTeX、RIS、CSL JSON 等格式间的转换能力。 [Citation.js](https://github.com/citation-js/citation-js) | 使用统一内部条目结构隔离输入解析与输出渲染；针对受限运行环境采用独立的标准库解析器，并用损失台账显式记录未转换字段。 |
| python-bibtexparser | 官方仓库明确区分 v1/v2，文档列出 middleware layers，体现解析后处理与结构化条目模型的分层。 [python-bibtexparser](https://github.com/sciunto-org/python-bibtexparser) [v2 文档](https://bibtexparser.readthedocs.io/) | 将结构损坏、字段损失和语义判断分开；有效前缀之后出现截断记录时仍标记 fatal，不能因已有条目可解析就返回 success。 |
| `l0o0/translators_CN` | 仓库包含 CNKI RefWorks/CNKI Refer 翻译器；相关 issue 说明 CNKI 的 EndNote（Refer）导出比 RefWorks 更接近可清洗的标准格式。 [translators_CN](https://github.com/l0o0/translators_cn) [CNKI #245](https://github.com/l0o0/translators_CN/issues/245) | v2 支持 EndNote tagged 输入并保留未知字段损失；不宣称已经实现完整 CNKI Refer/RefWorks 适配。中文网页抓取和站点私有字段仍属于后续适配边界。 |
| CSL styles | 官方仓库存放 Citation Style Language 样式，说明格式规范应作为可维护规则而非散落字符串处理。 [CSL styles](https://github.com/citation-style-language/styles) | 采用集中格式映射和明确目标样式选项；为控制包体与依赖，未捆绑 CSL 样式库，因此 APA7 仅承诺简单期刊文章的受限模板，而非完整 citeproc。 |
| SciFact | 数据和代码围绕科学 claim、含证据的 abstract 以及 rationale/支持标签组织验证任务。 [SciFact](https://github.com/allenai/scifact) | 将 claim 定位、证据原文和 Agent 的语义理由分别保存；精确 quote 匹配仅证明文字存在，不被当作 entailment。词面检索结果始终标记 `semantic_support=unverified`。 |

## 2. 未直接引入完整项目的原因

本题 Skill 资源最多 50 个 UTF-8 文本文件、总计 2 MiB，正式运行路径固定为 `/skills/weekly-skill`，且需要离线可复现。直接嵌入完整文献管理桌面程序、Node 依赖树或 CSL 样式全集不符合这些约束。因此，v2 选择独立实现最小确定性内核，把成熟项目用于校正身份模型、候选生成、解析诊断、格式边界和证据分层，而不是在包内复制其实现。

这一取舍也形成明确限制：当前不是通用文献管理软件，不支持完整 APA/CSL 规则、CNKI 站点抓取、复杂 Word 域的语义重建或全自动语义引用判断。上述事项必须通过 `partial`/`failed`、不确定性和人工复核要求显式呈现。

## 3. 从调研到实现的验收对应

- 身份稳定性：`entry_id`、merge 别名与 `old_to_new_number_map` 分离。
- 去重可解释性：候选含 `blocking_keys`、`signals`、`conflicts`，最终决定逐对留痕。
- 解析可信性：`parser_failed` 与 `conversion_loss_ledger` 分离；损坏尾部和未知字段不会被静默忽略。
- 来源可信性：缺 DOI、语法错误、离线未查、Crossref 404、网络失败、响应错误和 metadata mismatch 使用不同状态。
- 证据可信性：quote 必须有真实字段或声明文档的精确偏移；语义支持仍由 Agent 理由承担。
- 可编辑性：DOCX 仅给变化段落分配既有文本节点，保留非文本节点，并执行真实 LibreOffice→PDF→PNG 预览；节点保留不替代人工 Office 审阅。

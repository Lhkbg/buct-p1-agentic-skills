# GitHub 同类项目调研与采用记录

调研日期：2026-11-30（UTC）。对象覆盖长文科学/知识写作、按异同组织相关工作、引用与证据对齐。信息来自 GitHub 仓库元数据、指定提交的 README 和 LICENSE；OpenScholar 另阅读了该提交的 `src/open_scholar.py` 与 `src/instructions.py`。下列“优劣”均是相对本题需求的任务适配分析，不是运行基准或质量排名。本环境没有完整运行三个第三方系统。

## 1. stanford-oval/storm（STORM / Co-STORM）

- 仓库：https://github.com/stanford-oval/storm
- 调研提交：[`fb951af7744dab086e34962e9bc6fe878e145f83`](https://github.com/stanford-oval/storm/commit/fb951af7744dab086e34962e9bc6fe878e145f83)
- License：MIT；[该提交的 LICENSE](https://github.com/stanford-oval/storm/blob/fb951af7744dab086e34962e9bc6fe878e145f83/LICENSE)。
- 一手材料要点：README 将流程分为 pre-writing（收集参考资料、生成大纲）与 writing（按大纲和参考资料生成带引文长文），使用多视角提问和模拟对话扩展研究；README 同时明确其产出并非无需编辑的 publication-ready article。Co-STORM 以层级 mind map 组织信息。
- 优点：先研究/大纲、后成稿的边界清晰；模块化流水线适合 Agent 调用；大纲和动态概念结构有助于避免直接拼接检索结果。
- 对本题的不足：主要面向 Wikipedia 风格知识文章，而非论文引言；没有本题所需的文献元数据—本地原文一致性检查、已引前提到空白的推导链、贡献—方法—图表/结果强制对照。通用检索与多模型配置也超出离线最小 Skill 的必要依赖。
- 采用与优化：采用“材料检查/大纲先于成稿”的阶段分离；把通用大纲细化为 `related_work_groups.md` 的共同维度比较，把后置润色改为独立 `qa.py`，并把“有引文”加强为“具体 claim + 引文键 + 原文摘录 + 定位”。没有复制其实现或提示词。

## 2. AkariAsai/OpenScholar

- 仓库：https://github.com/AkariAsai/OpenScholar
- 调研提交：[`0e9b8fb912273d3dae39e593da86e4f6d3bf8de1`](https://github.com/AkariAsai/OpenScholar/commit/0e9b8fb912273d3dae39e593da86e4f6d3bf8de1)
- License：Apache-2.0；[该提交的 LICENSE](https://github.com/AkariAsai/OpenScholar/blob/0e9b8fb912273d3dae39e593da86e4f6d3bf8de1/LICENSE)。
- 一手材料要点：README 描述检索科学论文后基于来源生成回答，提供检索/重排、self-feedback 与 post-hoc attribution。`src/instructions.py` 要求按相似点和差异组织答案、只给直接支持论断的来源，并把引文放到相关句；`src/open_scholar.py` 将反馈编辑与事后引文归属实现为不同阶段。
- 优点：直接面向科学文献综合；明确鼓励按异同而不是逐篇罗列；反馈/归因与生成阶段分开，适合发现漏引和修订。
- 对本题的不足：完整系统依赖模型、检索器、外部 API 或大规模索引；事后插入数字引文本身不能保证元数据与原文摘录一致，也不覆盖论文贡献与自有图表/结果的对应。其反馈循环仍需要模型语义判断，不能由确定性脚本替代。
- 采用与优化：采用“只引直接支持具体句子的来源”“按相似/差异组织”“生成后独立反馈归因”。优化为稳定 citation key（不是会随上下文变化的局部编号）、每来源 `metadata_excerpt`、每论断 `support_note` 和逐来源 excerpt/locator；QA 失败时 partial，不自动补造文献。没有复制其代码、模型、数据或提示文本。

## 3. Future-House/paper-qa（PaperQA2）

- 仓库：https://github.com/Future-House/paper-qa
- 调研提交：[`c692d0dfeac4a0296599f7fe21a253a58b7ac12a`](https://github.com/Future-House/paper-qa/commit/c692d0dfeac4a0296599f7fe21a253a58b7ac12a)
- License：Apache-2.0；[该提交的 LICENSE](https://github.com/Future-House/paper-qa/blob/c692d0dfeac4a0296599f7fe21a253a58b7ac12a/LICENSE)。
- 一手材料要点：README 描述对科学 PDF/文本等进行 RAG，示例回答使用 `Qian2011Neural pages 1-2` 这样的页级来源定位；算法分为 Paper Search、Gather Evidence、Generate Answer，并汇总多个提供者的文献元数据。
- 优点：强调全文证据收集与页级定位；检索、证据摘要和答案生成界限明确；元数据感知适合科学文献而非普通网页问答。
- 对本题的不足：核心是证据问答/摘要，不直接交付四部分引言与相关工作；完整使用涉及 LLM、嵌入、索引和可选外部元数据服务。页码引用不自动构成研究空白推导，也不保证贡献与论文图表一致。
- 采用与优化：采用“证据收集先于回答”和页级定位；证据对象统一保存 `source_path/text_path/locator/excerpt`，PDF 明确区分原文件与提取文本。为满足可离线复核，本题不调用其元数据服务，而要求元数据摘录在实际本地来源中逐字段匹配；新增空白链与贡献锚点 QA。没有复制其源码、样式、数据或示例文献内容。

## 综合取舍与许可证合规

| 调研启发 | 本 Skill 的独立实现 | 目的 |
|---|---|---|
| 先研究/大纲后写作 | `run_case.py --inspect-only` + Agent work 计划/草稿 | 防止未读材料直接成稿 |
| 按相似/差异组织 | `groups[]`、共同比较维度、组锚点 | 避免逐篇摘要拼接 |
| 具体论断直接引用 | `claims[]`、稳定引文键、逐来源支持说明 | 把引文绑定到论断 |
| 页级/段落级回溯 | 原文 excerpt、locator、PDF text_path/page | 让事实可复核 |
| 生成后反馈/归因 | 独立 `qa.py`、错误驱动修改 | 写作与核对分离 |

- 本提交没有复制、修改或再分发上述项目的代码、模型、数据、图片、提示词或大段文档；仅记录公开架构思想并独立实现，因此未在 submission 捆绑第三方 LICENSE 文件或源码。
- MIT/Apache-2.0 的许可文本与版权信息已通过上述固定提交链接记录。若未来将“学习思想”改为复制代码或文档，必须重新执行相应许可证的版权/许可保留、NOTICE 与修改标记义务；当前交付不声称这样做。
- 三个项目的功能描述只用于设计取舍，不被写入合成论文的参考文献，也不构成对它们性能、官方认证或本题增益的声明。
- 未创建公开仓库、未提交赛事、未把 `GITHUB_URL.txt` 占位替换为虚构地址。

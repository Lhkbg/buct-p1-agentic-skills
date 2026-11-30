# GitHub 同类项目调研（实现前）

调研日期：2026-11-30。调研围绕三条主线：科研文献的证据回答、带来源的层次化知识整理、可检索知识提取。实际检索并阅读了下列仓库的 README、许可证和文档；没有凭项目名称推断能力或许可证。

## 访问与合规边界

- 通过 `web_search(location=global)` 找到项目与许可证入口；通过 `curl` 将 GitHub Raw/jsDelivr 上的实际文本临时下载到 `/tmp/buct-p1-03-research/` 阅读。`web_fetch` 对这批 GitHub/API URL 均返回提取失败，故不把失败页面当证据。
- 对 PaperQA2 与 STORM 实际执行 `git ls-remote <仓库URL> HEAD` 并记录返回哈希。GraphRAG 第一次超时，第二次为 HTTP 503（exit 128），所以 commit 明确写“未能核验”，不杜撰。
- 本交付**没有复制上游代码、提示词、模板或数据**，仅借鉴公开文档中的抽象设计。Apache-2.0/MIT 的许可证文本已实际读取；未复制实质代码片段，因此没有捆绑第三方源码或许可证文本。归因另见 `submission/NOTICE.md`。
- 以下是设计调研，不是对本 Skill 的官方背书，也不构成运行这些项目后的性能对照。

## 1. Future-House/paper-qa（PaperQA2）

- 项目：https://github.com/Future-House/paper-qa
- 实际阅读：
  - README：https://github.com/Future-House/paper-qa/blob/main/README.md
  - LICENSE：https://github.com/Future-House/paper-qa/blob/main/LICENSE
  - 证据缺失的实际 issue：https://github.com/Future-House/paper-qa/issues/868
- HEAD commit：`c692d0dfeac4a0296599f7fe21a253a58b7ac12a`（`git ls-remote` 实测）。
- 许可证：**Apache License 2.0**。读取了该 commit 的 LICENSE，首页为 Apache License Version 2.0；README 的徽章与 CITATION.cff 检索结果也一致。
- 优点：README 明确面向科学论文 RAG，提供 grounded responses 和文内引用；其算法分为检索、证据收集、回答，证据阶段对文档 chunk 做与问题相关的摘要。新版文档还提到页码和图表等多模态读取。这说明“先取证，再作答”比一次性通篇摘要更符合可核验阅读。
- 局限：relevance summary 仍是模型生成层，不等同原始证据；检索相关性不等于引用蕴含答案。实际 issue 中有文档存在却找不到 evidence 的反馈。因此仅有引用标记或通过检索不能证明关键笔记正确，也不能从该项目自述推断本 Skill 的效果。
- 采用：保留“证据单元 → 关键笔记 → 答案”的显式分层；锚点 registry 存原文，笔记只引用 `anchor_id + quote`，脚本核验短引确实属于该锚点原文。
- 不采用/改进：不捆绑 embedding、在线元数据、商业模型 API 或完整 RAG；不让相关性摘要替代原文；把页/段/图表位置、断言类型和强度作为独立字段，无法判断时显式记录。

## 2. stanford-oval/storm

- 项目：https://github.com/stanford-oval/storm
- 实际阅读：
  - README：https://github.com/stanford-oval/storm/blob/main/README.md
  - LICENSE：https://github.com/stanford-oval/storm/blob/main/LICENSE
  - 引用异常 issue：https://github.com/stanford-oval/storm/issues/168
- HEAD commit：`fb951af7744dab086e34962e9bc6fe878e145f83`（`git ls-remote` 实测）。
- 许可证：**MIT License**，LICENSE 标明 Copyright (c) 2024 Stanford Open Virtual Assistant Lab。
- 优点：README 将生成分为 pre-writing（收集资料、建立 outline）与 writing（依据 outline 和 references 写作），并把知识整理、层次大纲、引用和 human-in-the-loop 模块化。分层中间产物比只留最终文章更便于编辑和接管。
- 局限：README 自己明确说结果不是 publication-ready、通常仍需大量编辑；issue #168 报告部分引用链接无效。它面向互联网研究和 Wikipedia-like 新文章，其自动大纲不保证服从一篇论文自己的章节和论证顺序。
- 采用：先保存可编辑的证据/结构中间层，再渲染笔记；提供人工可处理的 uncertainty、partial 和 change records，而非只交付一篇顺滑摘要。
- 不采用/改进：不让 Agent 重新发明通用大纲；`evidence.outline` 来自实际论文标题与顺序，脚本检查章节集合和顺序一致。引用不是 URL 列表，而是原文短引加 source/section/paragraph/page/figure_table 定位。

## 3. microsoft/graphrag

- 项目：https://github.com/microsoft/graphrag
- 实际阅读：
  - README：https://github.com/microsoft/graphrag/blob/main/README.md
  - LICENSE：https://github.com/microsoft/graphrag/blob/main/LICENSE
  - Indexing Dataflow：https://github.com/microsoft/graphrag/blob/main/docs/index/default_dataflow.md
- HEAD commit：**未能核验**。一次 45 秒超时，随后 CONNECT 503；这里读取的是 main 文档，不声称固定版本。
- 许可证：**MIT License**，实际 LICENSE 标明 Copyright (c) Microsoft Corporation。
- 优点：dataflow 文档定义 Document、TextUnit、Entity、Relationship、Covariate/Claim 等中间对象；TextUnit 给提取知识提供原文 provenance。默认流程保留实体/关系描述，claim 可有状态和时间界。它把知识提取与最终摘要分开，适合可检索、可继续加工的笔记。
- 局限：README 警告索引成本与 prompt tuning，且项目处于维护模式。文档写明相同 title/type 的实体会合并并把描述汇总；这适合图压缩，但若机械照搬到科学断言，可能抹掉样品、剂量、条件和相冲突表述。claim extraction 默认关闭且需要 prompt tuning，也不能自动保证科学语义正确。
- 采用：知识点拥有稳定 ID、规范名、aliases、tags、独立 statement 与来源 TextUnit 类似物（本题的 anchors）；确定性别名/原文规范化用于发现候选重复。
- 不采用/改进：**不按同名自动合并科学结论**。不同条件的陈述保留各自证据与强度；语义归并由 Agent 裁决。显式 `conflict_group + conflicts` 要求双方 ID 都存在且各自回链，未解决冲突进入 uncertainty，而不是由摘要器抹平。

## 综合取舍与本题独立点

三者分别贡献了证据先行、层次化可编辑中间层、结构化知识与 provenance。但它们都不能替代本题所需的论文章节对齐与证据类型约束。本实现的独立组合是：

1. 实际论文 outline 驱动章节覆盖与顺序检查；
2. 论文卡固定六字段，`*_not_reported*` 也占位并记录检索范围；
3. `source_fact / author_interpretation / reader_inference / not_reported` 四类知识以及独立断言强度；
4. 每条关键笔记展开成精确锚点和短引，确定性脚本只验合同、锚点、覆盖、重复和冲突记录，不冒充语义判定；
5. 同一语义归并流程保留条件性/未解决冲突，并同时输出 Markdown 和 JSON 供检索、编辑和复核。

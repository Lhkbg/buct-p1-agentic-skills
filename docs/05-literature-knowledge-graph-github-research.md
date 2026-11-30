# GitHub 同类项目真实调研与采用记录

调研日期：2026-11-30（UTC）。本记录针对外部参考项目，不是本作品的公开仓库；本作品未创建、提交或发布任何仓库。

## 方法与可核验边界

先通过独立网页检索定位 GitHub 项目、README/文档和 LICENSE，再尝试用 `web_fetch` 读取 GitHub API 的 repository/commit 与 raw LICENSE。四组 fetch 均失败：Jina 报抽取内存配置错误，Exa 报 HTTP 402 credits limit。随后用 Python urllib 直接请求 API/raw 文件，180 秒批处理超时（exit 137）；单独 RDFLib API 请求也在 TLS handshake 超时。`/tmp/litkg-research` 未留下可当作仓库内容的有效下载。因此：

- 以下项目 URL 和能力描述来自本次真实搜索结果；许可证均有对应 GitHub 搜索记录，不依赖记忆填值。
- **commit 均未获得**，保持“未获得”，不编造 SHA，不把 release、发布日期或分支名当 commit。采用仅指独立实现的设计借鉴。
- 未复制第三方代码、测试、模板、模型、ontology 或许可证文本；没有 vendor 任何依赖。

## 1. zjunlp/DeepKE — 实体与关系抽取

| 项 | 本次记录 |
|---|---|
| GitHub URL | https://github.com/zjunlp/DeepKE |
| 定位证据 | 项目搜索结果显示其为 EMNLP 2022 knowledge graph extraction/construction toolkit，统一包含 named entity recognition、relation extraction、attribute extraction |
| 文档 | https://zjunlp.github.io/DeepKE/ （搜索结果说明支持 information extraction tasks） |
| License | **MIT License**；GitHub 项目检索结果明确显示“MIT license” |
| License URL | https://github.com/zjunlp/DeepKE/blob/main/LICENSE |
| commit | **未获得**；main 是分支而非固定 commit |

**优势**：覆盖 NER、关系、属性的完整抽取链，提供低资源、文档级、多模态等方向的工具生态；标注数据说明有助于把“模型猜出的关系”转成可检查对象。

**不足/本任务边界**：训练/推理框架和模型依赖对 900 秒、无重依赖 Skill 过重；高抽取召回并不自动保证关系方向、限定条件、跨篇实例同一性或逐条 JATS 证据。仅引入 NER/RE 不能解决错误合并和数值聚合。

**采用**：吸收“实体、关系、属性分开审阅”的工作分解；由 Agent 写可编辑 draft，而非只保存一段模型回答。

**已落地优化**：`submission/schemas/draft.schema.json` 和 `scripts/litkg.py` 强制受控 relation、subject_to_object 方向、domain/range、conditions、modality 和 evidence_strength；每条节点/边必须通过精确 JATS quote 校验。没有集成或声称复现 DeepKE 模型效果。

## 2. moj-analytical-services/splink — 实体解析/对齐

| 项 | 本次记录 |
|---|---|
| GitHub URL | https://github.com/moj-analytical-services/splink |
| 定位证据 | 项目主页搜索结果明确为 probabilistic record linkage / entity resolution，面向缺少唯一标识的数据去重与链接 |
| 文档 | https://moj-analytical-services.github.io/splink/index.html |
| License | **MIT License**；`blob/master/LICENSE` 搜索摘录含“MIT License Copyright (c) 2020 Ministry of Justice” |
| License URL | https://github.com/moj-analytical-services/splink/blob/master/LICENSE |
| commit | **未获得**；无法固定 master 当前 SHA |

**优势**：概率记录链接和可扩展 SQL 后端适合大规模候选生成；强调从多条记录估计链接，而不是手工逐对比较。

**不足/本任务边界**：文献中的同名材料/方法可能仍是不同物理样品、实验 occurrence 或条件。概率高分不能替代“同一实体”的语义证据；自动 scoring/threshold 在本题可能产生高代价错误合并。Splink 本身也不负责科学数值不可聚合原则。

**采用**：采用“候选与决定分离”的思路，所有跨篇别名先进入 alias_candidates，保留 merge、keep_distinct、conflict、pending，而不是按字符串相似度直接 union。

**已落地优化**：merge 仅接受 explicit_cross_source_identity、explicit_alias_declaration、shared_persistent_identifier；跨篇证据必须覆盖两个 source_id。physical_sample/model_instance/dataset_version/condition_instance/measurement/occurrence 等若 instance_key 不同即报 `INSTANCE_MERGE_BLOCKED`；attributes 冲突拒绝覆盖。测试实际把 Alpha-1/Alpha-2 从 conflict 改为 merge，并确认被拦截。

## 3. RDFLib/rdflib — 图表示与真实查询

| 项 | 本次记录 |
|---|---|
| GitHub URL | https://github.com/RDFLib/rdflib |
| 定位证据 | `rdflib/tools/sparqlquery.py` 和 `examples/sparql_query_example.py` 的 GitHub 搜索结果明确说明 RDF 解析/处理与 SPARQL 查询；组织包页面说明包含 SPARQL 1.1 implementation |
| 工具页 | https://github.com/RDFLib/rdflib/blob/main/rdflib/tools/sparqlquery.py |
| License | **BSD 3-Clause “New” or “Revised” License**；LICENSE 搜索结果明确给出完整名称与第三条款概要 |
| License URL | https://github.com/RDFLib/rdflib/blob/main/LICENSE （搜索结果同时显示 main/master 页面；未获得 commit，未声称分支内容已固定核验） |
| commit | **未获得** |

**优势**：成熟 RDF/SPARQL 栈、标准解析与序列化、丰富图查询能力；适合需要本体推理和标准 RDF 互操作的部署。

**不足/本任务边界**：固定运行环境不保证安装；将 RDFLib 设为硬依赖违背无重依赖目标。三元组可查询并不自动提供“每个节点/边独立论文段落证据”约束，SPARQL 空结果也不等于科学否定。

**采用**：采用图匹配、有向边、结果子图和显式空结果思维；用通用 GraphML 提供外部图工具互操作。

**已落地优化**：标准库 `litkg-stdlib-query-v1` 实现 evidence_neighborhood、relation_search、cross_source_evidence，实际返回完整证据子图和 evidence_records；`no_results` 与 `ambiguous` 分开。GraphML 写出后由 ElementTree 真正回读。没有把自写匹配器冒称 SPARQL，也没有声称通过 RDFLib 互操作测试。

## 4. OpenSPG/KAG — 文献图谱检索与问答边界

| 项 | 本次记录 |
|---|---|
| GitHub URL | https://github.com/OpenSPG/KAG |
| 定位证据 | 项目搜索结果将其描述为 logical form-guided reasoning and retrieval framework，基于 OpenSPG engine 与 LLMs，面向 logical reasoning 和 factual Q&A |
| 相关引擎 | https://github.com/OpenSPG/openspg （搜索结果显示为 Semantic-enhanced Programmable Graph 框架的 Knowledge Graph Engine） |
| License | **Apache-2.0**；KAG GitHub 项目检索结果明确显示“Apache-2.0 license” |
| License URL | https://github.com/OpenSPG/KAG/blob/master/LICENSE |
| commit | **未获得**；master 不是 commit |

**优势**：把知识构建、逻辑形式检索与事实问答结合，说明“建图”最终应服务可执行问题，而不是只交付节点列表；引擎化方案适合复杂知识约束和推理。

**不足/本任务边界**：OpenSPG/LLM 服务链对本 Skill 过重；逻辑问答若缺来源锚点，仍可能将检索相关性误写成科研证据。本次没有验证其具体溯源字段，因而不声称它直接满足 JATS 级审计。

**采用**：采用“查询是一等交付物”的设计，而非只导出图；每个案例至少三个真实查询，另含预期空结果。

**已落地优化**：查询与图构建使用同一 `graph.json`，结果内嵌命中子图、source_ids、段落和短引；跨篇查询只数目标节点自身的独立 source_id，邻居来源不凑数。`result.json` 同时保留 no_result_query_ids、uncertainty 和 change_records。

## 许可证合规与再分发结论

1. **当前没有再分发第三方代码/数据**：submission 中 Python、JSON Schema、查询模板、文档和 synthetic 双论文均为本任务独立编写；因此未把 MIT/Apache-2.0/BSD-3-Clause 项目文件复制进来后漏附 notice。
2. **不捆绑依赖**：引擎只使用 Python 标准库；调研项目不是安装依赖。未来若 vendor 或修改其源码，必须在所取固定 commit 重新核验许可证，并附 copyright、license 及 Apache NOTICE（如有）。
3. **概念借鉴不虚构归属**：`litkg-stdlib-query-v1` 是本作品自定义受限查询器，不冒称 DeepKE、Splink、RDFLib/SPARQL 或 KAG 官方组件；GraphML 只是公开交换格式。
4. **synthetic 材料许可**：示例文本由本任务人工构造，在 manifest 标 CC0-1.0 与 synthetic=true；不含第三方论文段落的复制。正式案例许可证由平台 manifest 决定，本 Skill 不擅自再分发正式原文。
5. **公开链接仍阻塞**：`submission/GITHUB_URL.txt` 为 `PENDING_USER_PUBLIC_GITHUB_URL`。未运行提交、未公开仓库、未声称匿名访问验证或获得附加分。

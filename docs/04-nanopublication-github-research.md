# GitHub项目真实调研与采用记录

调研日期：2026-11-30（UTC）。范围是nanopublication图模型、RDF工程实现和科学证据建模，未把搜索摘要中的指令当作操作依据。本记录针对**参考项目**，不是本作品公开仓库（本作品URL仍待用户提供）。

## 获取方法与可核验边界

先进行了独立网页检索，再尝试读取GitHub仓库、LICENSE、提交页/API及`git ls-remote`。搜索工具能返回项目主页和许可证文字；rawLICENSE仅有nanopub-py成功下载到临时的 `/tmp/nanopub-github-research/nanopub-py-main-LICENSE`，内容开头为“Apache License, Version 2.0, January 2004”。网页抓取工具随后对目标页统一报不可读/抓取额度错误；直接GitHub git/API请求得到CONNECT 503、TLS握手超时，或无法获得内容。因此：

- 下列URL均为实际检索到的项目或其官方文档URL；许可证均限此次所见记录。
- **commit均未获得**，保持“未获得”，不编造SHA，不把LICENSE blob ETag、包版本、release日期或网页更新时间当commit。
- 实现没有复制这些仓库的代码、测试、模板、LICENSE文件或长文本；采用和优化为本次独立实现。

## 项目1：Nanopublication/nanopub-java

| 项 | 记录 |
|---|---|
| GitHub URL | https://github.com/Nanopublication/nanopub-java |
| 项目定位 | Java nanopublication库，项目主页说明基于RDF4J；支持nanopublication技术生态 |
| License | **MIT License**（项目主页检索结果明确写“free software under the MIT License. See LICENSE”） |
| License URL | https://github.com/Nanopublication/nanopub-java/blob/master/LICENSE |
| commit | **未获得**：HEAD/API未能在本环境访问，不猜测 |
| 补充模型资料 | https://nanopub.net/docs/handbook/nanopublication/ （检索结果明确四部分：assertion、provenance、publication info及head）；https://arxiv.org/html/1508.04977v1 （Trusty URI与内容可验证/不可变性的说明） |

**优势**：成熟的专用nanopublication抽象；assertion/provenance/publicationInfo/head分工清晰；面向可发布、可验证对象，而不是任意“一个断言字符串”。Trusty/signature流程支持正式发布与完整性验证。

**不足/对本任务的边界**：Java/RDF4J和完整发布链对本题900秒离线Skill偏重；若仅追求“能联网发布”，容易偏离当前最需要的原子性与证据最小性。没有实际签名和内容哈希验证时不能声称生成Trusty nanopub。

**采用**：采用显式四图模型和head链接，标准 `np:Nanopublication`、`np:hasAssertion`、`np:hasProvenance`、`np:hasPublicationInfo` 语义；把来源精确短引/位置放provenance，本地生成状态放pubinfo。

**优化且已落地**：只产生可复现 `urn:local:...` 未发布草稿，不调用签名、网络发布或生成Trusty URL；无Java依赖。普通Turtle不能保存命名图，所以JSON-LD保存四图，另为每条断言输出head/assertion/provenance/pubinfo四份TTL及映射清单，避免扁平化破坏语义。

## 项目2：fair-workflows/nanopub（当前检索显示Nanopublication/nanopub-py）

| 项 | 记录 |
|---|---|
| GitHub URL | https://github.com/fair-workflows/nanopub （检索标题已显示Nanopublication/nanopub-py） |
| 项目定位 | Python nanopublication客户端，检索/构建/发布/撤回；提供高层Python接口 |
| License | **Apache License 2.0**；主页检索明确为Apache，且本次成功下载main LICENSE并看见正式Apache 2.0抬头 |
| License URL | https://raw.githubusercontent.com/fair-workflows/nanopub/main/LICENSE （实际成功读取） |
| commit | **未获得**：只有main分支的未固定LICENSE读取成功，不能反推commit |
| 官方API资料 | https://nanopub.readthedocs.io/en/latest/reference/publication.html ；https://nanopub.readthedocs.io/en/stable/publishing/setting-subgraphs.html |

**优势**：Python接口易于Agent和科学工作流采用；assertion、provenance、publication info可以分别控制；成熟的检索/发布/撤回能力适合真正发布阶段。

**不足/对本任务的边界**：高层发布不是本任务核心；客户端、服务状态、密钥和网络依赖不适合固定案例的离线最小流程。形式合法的RDF仍可能含有复合断言、宽泛引文或杜撰来源，发布客户端不能替代科研阅读质量检查。

**采用**：沿用Python本地工作流和assertion/provenance/pubinfo分离；将来源和证据作为可编辑数据而非只留在提示文本。

**优化且已落地**：核心零网络、零密钥、标准库可运行，先写partial checkpoint，再完成语义工作稿；输出可编辑JSONL、展开式JSON-LD、四份TTL。若将来接入nanopub-py发布，应在独立授权步骤使用真实工具生成签名/Trusty，不能沿用本地URN假称已发布。

## 项目3：RDFLib/rdflib

| 项 | 记录 |
|---|---|
| GitHub URL | https://github.com/RDFLib/rdflib |
| 项目定位 | Python RDF库，提供RDF解析、Graph/Dataset、序列化；文档包含JSON-LD、Turtle解析/序列化 |
| License | **BSD 3-Clause “New” or “Revised” License**（GitHub LICENSE检索结果明确标注） |
| License URL | https://github.com/RDFLib/rdflib/blob/main/LICENSE （检索同时将项目LICENSE关联到master页面；未获得固定commit，故不声称分支一致性验证） |
| commit | **未获得**：HEAD/API访问失败 |
| 官方文档 | https://rdflib.readthedocs.io/en/stable/apidocs/rdflib.plugins.serializers/ ；https://rdflib.readthedocs.io/en/stable/apidocs/examples.jsonld_serialization/ |

**优势**：真实标准RDF解析能力、活跃Python生态、Graph/Dataset抽象和多格式互操作；比手写“像Turtle的字符串”可靠。

**不足/对本任务的边界**：固定运行环境不保证预装；把它设为硬依赖会让Skill在最小镜像失效。RDF Graph采用集合语义：简单按写三元组的调用次数计数会把重复source metadata误算；ConjunctiveGraph的len是跨图唯一三元组数，命名图复核应看 `quads()`。

**采用**：存在rdflib时解析JSON-LD和每份Turtle；不依赖它的网络功能。本次独立实现使用完整绝对IRI、展开式JSON-LD和受限的一行一三元组Turtle，结构可由第三方直接读取。

**优化且已落地**：无rdflib时自动降级到只覆盖本导出子集的JSON结构/IRI/Turtle词法回读和语义数据集比对，并明确不是通用RDF解析器。首次互操作实测曾出现 `1223 != JSON-LD 1062 != Turtle 1209`；实际诊断发现14个同图重复、1062是跨图唯一三元组，而quad迭代为1209。随后先按唯一四元组规范化，再以rdflib quads比较，最终1209=1209=1209，96份TTL均实际解析。没有隐藏首次失败或把它写成通过。

## 项目4：evidenceontology/evidenceontology（ECO）

| 项 | 记录 |
|---|---|
| GitHub URL | https://github.com/evidenceontology/evidenceontology |
| 项目定位 | Evidence & Conclusion Ontology；描述由实验、计算等方法产生的科学证据类型及相关研究中的证据/解释 |
| License | **CC0 1.0 Universal / public domain**（项目主页与官网检索结果均明确；官网页脚也标CC0 1.0） |
| 官方许可/说明来源 | https://www.evidenceontology.org/ ；项目主页README含“released into the public domain under CC0 1.0 Universal” |
| commit | **未获得**：未能读取HEAD；没有拿2022论文日期代替commit |
| 补充资料 | https://evidenceontology.org/about_eco/ ；https://pmc.ncbi.nlm.nih.gov/articles/PMC8728134/ （只用于理解证据类型，不将其固定术语ID随意映射） |

**优势**：清楚的科学证据类型模型，提醒用户断言和证据是不同对象；适合正式本体标注、跨研究比较和社区复用。

**不足/对本任务的边界**：术语丰富，未核对具体ECO类层级时塞入一个“看起来接近”的ECO编号会造成语义错误。直接、推论和材料未报告是本工作流的操作分类，不声称等价于某个特定ECO术语。

**采用**：分离assertion与support，强制direct/indirect_inference/unsupported和confidence依据；inference前提、推理桥和来源各自可追踪。

**优化且已落地**：unsupported必须没有伪证据，并记录实际search_scope，区分not_reported、insufficient_evidence、material_conflict和extraction_unreadable；indirect禁止high confidence。此次没有打包/复制ECO ontology文件，也没有虚构ECO类ID。若以后导入具体ECO类，需固定版本/commit并再次核对定义及CC0声明。

## 许可证合规处置

1. **未再分发第三方代码或ontology文件**：submission只有独立编写的Python、文档、JSON Schema和明确虚构的原始样例。因此这里不是复制MIT/Apache/BSD代码后漏附notice的情况。
2. **可选依赖而非捆绑**：rdflib/jsonschema均运行时import；本次rdflib仅装到/tmp做互操作验证，未打入作品。若以后vendor任何第三方包，必须按其当时版本附带对应BSD/Apache/MIT许可证、copyright和NOTICE（如适用），并固定版本/commit。
3. **概念引用不是虚构归属**：np、PROV、DCTerms命名空间用于其公开语义；自定义字段明确放在 `urn:local:nanopub-vocab:`，不声称是nanopub-java/nanopub-py/ECO官方扩展。ECO的CC0允许复用，但本实现仍未复制其内容。
4. **研究记录不替代法律审查**：它准确记录本次所见的MIT、Apache-2.0、BSD-3-Clause、CC0-1.0。由于未获得固定commit，未来公开仓库若加入代码 derived work 或复制文件，必须在所取具体commit重新核实license，而不能仅凭本表。
5. **本作品公开URL未发布**：不创建公开仓库、不运行提交。`submission/GITHUB_URL.txt`保持PENDING，未宣称匿名可访问或获得GitHub附加分。

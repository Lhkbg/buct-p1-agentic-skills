# 字段字典与受控规则

版本：`1.0.0`。语义工作稿权威形状为 `schemas/draft.schema.json`；本文件解释其科学含义。所有字符串为UTF-8；`quote_start/quote_end`为锚点文本内Python Unicode字符索引，零基、end-exclusive，不是PDF字节偏移。

## 1. `draft.json`根字段

| 字段 | 类型/必填 | 定义和约束 |
|---|---|---|
| `schema_version` | string/是 | 当前固定 `1.0.0` |
| `case_id` | string/是 | 与case.json完全一致，不可另造案例标识 |
| `requested_status` | enum/是 | `success`（任务阅读已完成，可含显式不确定性）、`partial`（只有部分完成或校验失败）、`unable_to_determine`（材料不足以回答核心问题）、`refused`（边界/安全原因不答，必须有原因）；校验错误会阻止success |
| `task_response.answer` | string/是 | 对task的直接回答，与断言一致；不能只写“见RDF” |
| `task_response.scope_notes` | string[]/是 | 实际阅读范围、排除项和材料限制，无则空数组 |
| `contract_values` | object/是 | `output_contract`中非保留字段的同名值；未定义key报错。缺失信息用显式not_reported说明，不捏造 |
| `assertions` | assertion[]/是 | 至少一条原子断言或显式unsupported候选项；原合同assertions字段自动映射此处 |
| `uncertainty` | uncertainty[]/是 | 未支持、未报告、冲突、提取损失和其他边界；与断言双向链接 |
| `change_records` | change[]/是 | 有意义的语义拆分、证据重绑、冲突保留和修正记录；定稿器另加可复现export记录 |

结果 `sources/artifacts/validation/run_context`由脚本生成，工作稿不可覆盖。保留字段为：`case_id`、`status`、`assertions`、`sources`、`uncertainty`、`change_records`、`artifacts`、`validation`。如果原合同含这些名字，自动由对应真实值满足，而不是接受contract_values覆盖。

## 2. 原子断言 `assertions[]`

| 字段 | 类型 | 定义 |
|---|---|---|
| `assertion_id` | ID | 1–128个ASCII字母/数字/`.`/`_`/`-`，首字符字母或数字，全局唯一；用于本地URI和文件名 |
| `statement` | string | 一个可独立判定真假的完整陈述；unsupported则可陈述“材料未报告该关系”的边界 |
| `subject` | string | 关系起点。干预→终点时干预为主体；A>B时A为主体；part_of时“部分”为主体 |
| `predicate` | enum | 下表受控关系；方向不得颠倒，不以方便统计为由换向 |
| `object` | string | 单一关系终点/比较对象/测量值；多个独立终点须拆分 |
| `relation_label` | string/null | 非other固定null；other时必填能表达原文方向的机器友好标签 |
| `conditions` | string[] | 种群、剂量、温度、模型、时间点、实验体系、字段范围等必要条件。每条断言中的条件都需证据覆盖 |
| `negated` | boolean | 是否保留否定。没观察到高于检测限不等于证明“绝对不存在” |
| `qualifiers` | string[] | 效应量、统计限定、调整变量、hedged/expected等不能丢弃的限定；纯限定不可误变causal |
| `causal` | boolean | 明确因果机制标志。只有causes/prevents/inhibits/activates允许true；这些谓词必须true |
| `support_type` | enum | `direct`：证据直接陈述该原子关系；`indirect_inference`：直接短引提供前提，关系由读者推导；`unsupported`：材料不足/未报告/冲突/不可读/超范围 |
| `evidence` | evidence[] | direct/inference至少一项；unsupported必须空，不能用无关引文制造支持 |
| `inference_rationale` | string | 只有indirect可非空；区分材料前提和读者推理桥，不扩大因果/外推范围 |
| `unassessed_reason` | enum/null | 证据支持时为null；unsupported为 `not_reported`、`insufficient_evidence`、`conflicting_material`、`extraction_unreadable`、`out_of_scope` |
| `evidence_sufficiency` | string | 解释证据并集为何覆盖全部facet且足够；unsupported说明为何任何引文都不足以支持候选关系 |
| `confidence.level` | enum | `high/moderate/low/unassessed`。indirect不得high；unsupported必须unassessed。这里首先是材料支持强度，不等于真实世界真伪概率 |
| `confidence.basis` | string | 针对支撑方式、样本/条件、推理或缺失的依据；不能仅写“模型认为可信” |
| `uncertainty_ids` | ID[] | 所关联uncertainty ID；对方assertion_ids必须包含本条。unsupported必须具备相应记录 |

### 关系词表

| 分组 | predicate | 方向提示 |
|---|---|---|
| 变化/效果 | `increases, decreases, improves, reduces, outperforms` | 前者作用于/优于后者；不自动标因果，causes另有明确机制含义 |
| 明确因果 | `causes, prevents, inhibits, activates` | 原因/干预→结果/靶点；必须causal=true |
| 关联/否定关联 | `associated_with, correlated_with, no_association_with` | 主体→关联终点；保留观察性限定。no_association_with必须negated=true |
| 比较 | `greater_than, less_than, equal_to, not_different_from, similar_to` | A与B不得颠倒；不显著差异不能随意写成equal_to |
| 结构/测量 | `located_in, part_of, has_property, measured_value` | 实体→位置，部分→整体，实体→属性，测量对象→结果/误差 |
| 生物关系 | `binds_to, expressed_in` | 配体/肽→受体，标志物/基因→组织/细胞；不得反向 |
| 扩展 | `other` | 仅词表不适用时；relation_label明确方向和否定，仍须单一可判定 |

### 原子性人工闸门

1. 删除其他任何断言后，本条还能独立判断吗？若不能，补条件或重写，而不是藏inference。
2. 是否含两个独立关系/终点？若是，拆开并分别绑证据。
3. 条件、n值、剂量、时间、统计调整、否定、hedge是否仍和原文一致？
4. 关联是否被误写成因果？是否把作者解释写成实验直接观察？
5. 主体与客体位置是否与原文作用方向一致？

## 3. 证据 `evidence[]`

| 字段 | 类型 | 定义 |
|---|---|---|
| `source_id` | ID | run_context内已登记实际材料；不得引用未提供网页或想象文献 |
| `anchor_id` | ID | 该source中由文本初始化/ingest登记的段落锚点；不能手造 |
| `quote` | string | 锚点text中准确、连续的短引；保留原语言、标点、负号和上下文的科学限定，不清洗拼接 |
| `quote_start`, `quote_end` | integer | quote必须严格等于anchor.text[start:end]；开始≥0、结束>开始、结束≤锚点长度 |
| `page` | integer≥1 | 与锚点页相符。文本默认1页，显式换页符增加页号；PDF页码如有印刷页差异应在scope_notes说明 |
| `paragraph` | integer≥1 | 与锚点页内段序号相符；不能用“全文搜索得到”替代位置 |
| `covers` | enum[] | `subject,predicate,object,conditions,qualifiers,negation,causal,premises`；direct必须覆盖主谓客及保留facet，indirect覆盖主客与premises而非假装原文已说推论 |
| `minimal_rationale` | string | 为何保留的短语必要、为何未附无关句；多段时说明本段承担哪个前提/facet |
| `position.section/figure/table/field/formula` | string/可选 | 原文实际章节、图、表、字段或公式位置；没有不写，position本身可以是 `{}`，不虚构 |

直接证据可以跨多个最小片段，但其并集须充分；“越短”不能删掉条件或否定。脚本检查精确字符与facet声明，语义最小充分仍须阅读者判断。重复同一span报错，长引文只给review warning，不自动证明最小性。

## 4. 不确定性 `uncertainty[]`

| 字段 | 定义 |
|---|---|
| `uncertainty_id` | 唯一安全ID |
| `type` | `unsupported`、`not_reported`、`material_conflict`、`extraction_loss`、`low_confidence`、`other` |
| `assertion_ids` | 受影响断言ID数组；和断言uncertainty_ids双向一致 |
| `search_scope` | 实际搜索过的材料、章节、页、表、字段；not_reported/unsupported必填，不能写“全网没有” |
| `description` | 具体缺失、冲突或无法判断原因及人工接管点 |
| `resolution` | `open`或`resolved`。resolved仍需description交代怎样解决，不能删除历史不确定性来美化结果 |

未报告不等于阴性、零效应或反证。材料冲突应保留各方短引/来源并开放冲突，不用选择“更可信”一方静默覆盖另一方。

## 5. 变更 `change_records[]`

- `change_id`：唯一ID。
- `action`：如 `split_atomic_assertions`、`rebind_evidence`、`separate_inference`、`retain_conflict`、`retain_unsupported`。
- `target`：受影响断言、来源或输出。
- `detail`：做了什么、为何这样做，不能伪造人工审阅或官方反馈。

## 6. 自动生成的来源 `result.sources[]`

| 字段 | 含义 |
|---|---|
| `source_id` | 按初始化材料确定性排序生成src-001等 |
| `material_path` | 相对于/input的实际路径 |
| `sha256`, `bytes` | 原始材料字节和内容完整性；定稿重查，变化报错 |
| `text_sha256` | 实际文本/Agent提取文本的UTF-8哈希（若有） |
| `extraction_status` | `text`、`empty`、`needs_agent_extraction`、`invalid_utf8_needs_agent_extraction`、`agent_extracted_text`，如实区分 |
| `metadata.title/authors/year/version` | 仅来自材料的转录；缺失均标not_reported |
| `metadata.identifiers[]` | 仅真实出现的 `{type,value,basis}`；空数组表示未报告，不生成DOI URL |
| `anchors[]` | result仅保留成功RDF断言实际使用的锚点；包含页段、原文全段字符范围、text及其哈希，便于独立回查 |

run_context另保存原合同字段、task/case哈希和全部登记锚点，但result不输出个人或宿主绝对路径。

## 7. RDF和状态映射

- 每条有效断言根：`urn:local:nanopub:<case>:<assertion>`。head使用标准np关系连接四个命名图；本地概念/词表不声称已发布。
- assertion图包含实际定向三元组及rdf:Statement重述；provenance图用PROV连接证据、锚点、材料和推断理由；pubinfo明确 `local-unpublished-no-signature-no-trusty-uri`。
- 每条有效断言输出4份TTL及JSON-LD四图；无效断言留在result/JSONL、进入finding，但不进入RDF。`validation.exported_assertion_ids`列出实际导出范围。
- `validation.passed`只表示Schema、引用、字符锚点、合同及已编码规则通过；不是科学正确性认证、官方Harness结果或基准分数。
- 同一输入case、材料、draft和可选依赖运行产物确定；不写虚构当前时间。RDF图按集合语义去重，quad_count按唯一命名图四元组而不是简单生成调用次数。

# 使用与方法说明

## 1. 范围与依赖

这是一个“Agent 负责语义阅读、确定性程序负责锚点/守卫/图导出/查询”的最小文献知识图谱 Skill。它适合有独立论文标识和 JATS 段落 ID 的文本，不自动完成 PDF OCR，不联网补全书目信息，不做跨实验统计聚合。

- Python 3.10+；仅标准库，无 pip、网络、数据库、Java、API key 或重型依赖。
- `scripts/litkg.py` 是实际引擎；`schemas/draft.schema.json` 是可复用 JSON Schema（内置守卫不依赖 jsonschema 包）。
- 输入科学内容由 Agent 逐条转录到 draft；程序不会把字符串相似度当实体同一性。
- 本提交示例全部 synthetic；正式三个固定案例由平台提供，本作品不含其答案。

## 2. 输入约定

正式入口：

```text
/input/case.json                 case_id、第一篇根元数据、output_contract
/input/task.md                   实际任务边界
/input/corpus-manifest.json      每篇 source_id、文件、DOI/作者、哈希、许可证
/input/material.json             两篇段落的汇总索引，不是新论文
/input/primary-material.json     第一篇原文/JATS段落
/input/secondary-material.json   第二篇独立原文/JATS段落
```

材料可位于 `/input` 子目录；manifest 的 `material_file` 相对 manifest 所在目录解析。也接受对应 `.xml/.jats`，只抽取带 `id` 的 `<p>`。每段 JSON 形如：

```json
{"paragraph_id":"paper.p01","section":"Results","text":"原文线性化文本"}
```

初始化优先读取 manifest 指定的逐篇原文，避免把 `material.json` 的格式副本重复登记为证据。两个来源都必须有不同 `source_id`。根 DOI/title/authors 只在第一篇对应字段缺失时用于第一篇，绝不传播给第二篇。声明哈希与实际字节不符会失败。

如果实际案例不是这种修订接口，不要假装存在 JATS 锚点；应按实际材料说明不可完成部分并保持 partial，而不是编造段落 ID 或 PDF 页码。

## 3. 一次完整调用

下面路径是 Harbor 正式运行约定；本地使用时替换为自己的 `/tmp` 路径。

```bash
SKILL=/skills/weekly-skill
python "$SKILL/scripts/litkg.py" init \
  --input /input --work /app/work --output /app/output

# Agent 阅读真实原文后创建：
#   /app/work/draft.json
#   /app/work/queries.json

python "$SKILL/scripts/litkg.py" build \
  --work /app/work --output /app/output \
  --draft /app/work/draft.json --queries /app/work/queries.json
python "$SKILL/scripts/litkg.py" check-result --result /app/output/result.json
```

`init` 的 partial 结果不是完成答案。`build` 会校验后才原子写 JSON，并生成、重新 XML 解析 GraphML。若提供 queries，会在同一实际图上运行并写结果；合同要求的最少查询数未达到时 status 保持 partial。

## 4. 工作稿字段

### 节点

| 字段 | 含义 |
|---|---|
| `node_key` | 稳定、唯一、可读的语义键；建议 `source:type:local-key`，更新时不要因显示名变化而改键 |
| `canonical_name` / `aliases` | 原文名称与有依据的别名；同名不触发自动合并 |
| `entity_type` | researcher、material、material_sample、method、task、metric、conclusion、model、model_instance、dataset、dataset_version、condition、measurement、other |
| `identity_scope` | concept 或 physical_sample/model_instance/dataset_version/condition_instance/measurement/occurrence/person/other |
| `instance_key` | 实例作用域必填；是“同一实例”的判别信息，不是显示名 |
| `attributes` | 该来源实际报告的属性；measurement 的 value 必须为标量并带真实单位（如有） |
| `evidence` | 每节点至少一条独立 source_id、paragraph_id、quote、JATS_paragraph |

### 边

| 字段 | 含义 |
|---|---|
| `edge_key` | 稳定唯一键；不同实验测量/条件不要用同一个键覆盖 |
| `subject_key → object_key` | 显式方向；程序同时检查该关系的 domain/range |
| `relation_type` | prepared_using、under_condition、uses_task、has_measurement、measures、outperforms、compares、supports、contradicts、derived_from、part_of、reports |
| `conditions` | 本关系的温度、剂量、时间、任务、版本等限定字符串数组 |
| `evidence_strength` | direct：直接明确；direct_limited：直接但范围有限；indirect_inference：需 inference_rationale；conflicting：源内/跨篇冲突保留 |
| `modality` | asserted、hedged、speculative、negated |
| `evidence` | 足以覆盖主语、关系方向、宾语及留下条件的逐字短引；可多段，但不能拼成伪原文 |

### 别名候选

- `decision=merge`：需要明确跨篇同一性、显式别名或持久标识符依据、具体 rationale、survivor_key 和证据。不同 instance_key 或不同非空 attributes 会被拦截。
- `keep_distinct`：证据不足或只是同名；两边都保留。
- `conflict`：材料明确显示不同对象或关系冲突；记录冲突，不强迫一致。
- `pending`：不能判断；进入 uncertainty，绝不默认合并。

## 5. 查询接口与实例

查询文件是数组或 `{"queries":[...]}`。引擎为 `litkg-stdlib-query-v1`，支持 `queries/templates.json` 的三类真实遍历。目标优先使用稳定 node_id/node_key；普通同名目标可能返回 `ambiguous`，这是防错误合并的保护。

```json
{
  "queries": [
    {"query_id":"q1","query_type":"evidence_neighborhood","parameters":{"target":"SOURCE:task:KEY","depth":1}},
    {"query_id":"q2","query_type":"relation_search","parameters":{"relation_type":"outperforms","subject":"A","object":"B","condition_contains":"200 °C"}},
    {"query_id":"q3","query_type":"cross_source_evidence","parameters":{"target":"SHARED_TASK","min_sources":2}},
    {"query_id":"q4","query_type":"relation_search","parameters":{"relation_type":"contradicts","subject":"A"}}
  ]
}
```

`success` 返回 `subgraph`、每条 node/edge 原始 evidence、便于审计的 `evidence_records` 和 source_ids。`no_results` 是已执行但无匹配，附原因，不代表科学否定；`ambiguous` 需用稳定 ID 消歧。跨篇查询只数目标节点自身的独立论文证据，邻域里另一篇论文的节点不会替目标“凑够”跨篇证据。

单独执行：

```bash
python "$SKILL/scripts/litkg.py" query --graph /app/output/graph.json \
  --requests /app/work/queries.json --output /app/output/query-results.json
```

## 6. 增量更新

1. 保留旧 `graph.json` 到 work 下的独立文件。
2. 用包含旧论文和新增论文的新 input 初始化新 work；新增论文必须有新 source_id 和原文哈希。
3. 新 draft 中保留旧 node_key/edge_key，新增对象给新 key；别名仍走候选审核。
4. 运行 `build --previous /app/work/previous-graph.json ...`。
5. 比较旧新 key→ID 映射，检查 `change_records` 中 added/updated/removed/merged/conflict/kept_distinct/pending。

稳定 ID 是旧图 ID 优先、否则对 kind 与语义 key 做 SHA-256 截断生成；不是数组序号。删除和合并会留下记录。不同测量永不因显示名相近而聚合。

## 7. 输出与状态

| 文件 | 内容 |
|---|---|
| `graph.json` | 可编辑完整图、证据、别名决策、不确定性和变化记录 |
| `graph.graphml` | 有向 GraphML；节点/边保留 evidence_json 等字段，可被通用图工具编辑 |
| `query-results.json` | 实际查询状态、证据子图、原文短引 |
| `result.json` | case_id、原 output_contract 全字段/required_fields、status、answer、逐篇 sources、uncertainty、change_records、queries、本地校验说明 |

`success` 仅表示本地结构、证据锚点、合同和查询数量检查通过，不表示官方评审或科学真值认证；`partial` 表示合同/语义尚不完整；`error` 保留失败原因；无法判断和拒答须按任务事实说明。exit 0 为本地检查通过，exit 1 为语义/证据校验失败，exit 2 为文件/JSON/用法/查询参数错误。

## 8. 明确 synthetic 双论文最小示例

示例输入和两篇 draft 位于 `examples/synthetic/`。所有论文、DOI 字样、作者、样品、YieldBench 和 42/51 数值均为人工虚构，专用于接口测试，不是真实科研数据。

```bash
EX=/skills/weekly-skill/examples/synthetic
python /skills/weekly-skill/scripts/litkg.py init \
  --input "$EX/input" --work /tmp/litkg-demo-work --output /tmp/litkg-demo-output
python /skills/weekly-skill/scripts/litkg.py build \
  --work /tmp/litkg-demo-work --output /tmp/litkg-demo-output \
  --draft "$EX/work/draft-v1.json" --queries "$EX/work/queries.json"
```

本次开发实测 v1 得到 10 节点、11 条边、5 个实际查询：YieldBench 证据邻域成功，Alpha-1→Beta-1 定向 outperforms 成功，contradicts 查询无结果，YieldBench 跨篇证据成功，Alpha-1 跨篇证据无结果。合并后的 YieldBench 同时保留 syn-primary 与 syn-secondary 的 JATS 证据；Alpha-1/Alpha-2、两个 sol-gel occurrence、200/300 °C 和 42/51 测量保持不同。

增量示例：

```bash
python /skills/weekly-skill/scripts/litkg.py build \
  --work /tmp/litkg-demo-work --output /tmp/litkg-demo-output-v2 \
  --draft "$EX/work/draft-v2.json" \
  --previous /tmp/litkg-demo-output/graph.json --queries "$EX/work/queries.json"
```

v2 只从第二篇已有段落新增 Gamma-2 及两条关系；开发实测旧 10 个节点 ID 与 11 条边 ID 全部不变。这里的数字仅是 synthetic 自测，不是正式案例成绩。

## 9. 维护与许可证边界

本实现独立编写，未捆绑调研项目代码或本体。参考项目、commit 可得性和 MIT/Apache/BSD 许可证核验见外部 `review/github-research.md`。若以后复制第三方代码、模型、词表或本体，必须固定版本/commit，并随对应许可证与 NOTICE（如适用）重新审查；不能因概念借鉴省略许可义务。

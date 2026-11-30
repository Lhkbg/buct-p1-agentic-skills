---
name: grounded-literature-knowledge-graph
description: 从两篇或多篇真实科研论文的JATS段落构建可编辑、可查询、可增量更新的证据知识图谱；抽取真实实体与受控有向关系，为每个实质节点/边绑定独立source_id、paragraph_id和逐字短引，审慎处理跨篇别名、冲突与实验条件，并实际执行证据子图/关系/无结果查询。适用于文献知识图谱、科研实体关系抽取、跨篇实体对齐、证据溯源与图谱问答。邻近非触发：单篇摘要或全文翻译且无需图谱、仅书目检索、通用RDF/GraphML格式转换、无原文证据的常识知识补全、非科研实体链接、只需PDF/OCR版式处理、论文数值 meta 分析或跨实验聚合。
---

# Evidence-bound literature knowledge graph

## 先读输入并建立诚实检查点

正式运行时 Skill 位于 `/skills/weekly-skill`。先完整读 `/input/case.json`、`/input/task.md`、`corpus-manifest.json`、`material.json`、各篇原始材料以及实际 `output_contract`。实际输入和原论文是唯一科学事实依据；不得按文件名、领域标签或常识补造实体、DOI、作者、数值或关系。

修订输入至少有两篇**独立论文**。`primary-material.json` 与 `secondary-material.json` 各自保留原文；`material.json` 只是汇总索引，不是第三篇，也不把同篇不同格式算成跨篇证据。根 `case.json` 的 DOI/title/authors **只属于第一篇**，第二篇元数据只能来自自己的材料或 manifest 条目。逐篇保留 `source_id` 和来源哈希。

```bash
SKILL=/skills/weekly-skill
python "$SKILL/scripts/litkg.py" init \
  --input /input --work /app/work --output /app/output
```

初始化立即写 `status=partial` 的 `/app/output/result.json`、独立 `sources.json` 和精确 `anchors.json`。它只登记文本，不做语义抽取；必须继续阅读。已有 `run_context.json` 时 init 拒绝覆盖。缺两篇独立来源、哈希不符、段落缺失或 JSON/XML 不可读时，保留可诊断错误并人工接管，不伪造成功。

## 语义阅读与最小工作稿

由 Agent 根据真实材料编辑 `/app/work/draft.json`；结构见 `schemas/draft.schema.json`，完整虚构示例见 `examples/synthetic/work/draft-v1.json`。脚本不会调用模型或把共现自动变成关系。

1. 实体必须真实出现在原文。使用受控 `entity_type`，并用 `identity_scope` 区分抽象概念与 `physical_sample/model_instance/dataset_version/condition_instance/measurement/occurrence`；实例必须有判别性的 `instance_key`。
2. 每个实质节点和每条边均附非空 `evidence`：`source_id + paragraph_id + quote + locator_type=JATS_paragraph`。短引必须是该来源该 JATS 段落中逐字连续子串，并能覆盖名称、方向、条件、否定/限定；位置称“JATS 段落”，不得写成 PDF 页码。本包没有 PDF 页码、图像像素、补充附件或底层实验数据，不推断其中数值。
3. 正文行内公式/上下标可能已线性化；需核对组织方提供的 publisher XML。文本不可读、缺失和源内冲突进入 `uncertainty`，不能猜成事实。
4. `node_key/edge_key` 是跨更新稳定的语义键；一经使用不要因改名而更换。ID 由脚本确定生成，旧图存在时沿用旧 ID。

## 受控关系、条件和证据强度

只使用 schema 中关系：`prepared_using`、`under_condition`、`uses_task`、`has_measurement`、`measures`、`outperforms`、`compares`、`supports`、`contradicts`、`derived_from`、`part_of`、`reports`。所有边都是 `subject_to_object`，并检查 domain/range：

- A 优于 B 才是 `outperforms(A,B)`；不得反向推得 B 优于 A，也不把共现、综述转述或推测标成直接实验关系。
- 剂量、温度、时间点、队列、任务、版本等限定写入该边 `conditions`，必要时另有 `under_condition` 条件节点。不同条件或不同终点的关系拆开，不聚合。
- `evidence_strength=direct/direct_limited` 只用于原文明确支持；`indirect_inference` 必须写 `inference_rationale`，短引只覆盖前提，不伪装成原文结论；`conflicting` 保留冲突来源。`modality` 区分 asserted/hedged/speculative/negated。
- 每个测量值是独立、单来源、单值的 `measurement` 节点。禁止求平均、拼接或生成“跨篇综合值”；相同样品名也不授权合并不同实验数值。
- 未报告不是阴性结果，显式无比较不是 `contradicts`。查询无结果只说明当前图和检索范围，不证明科学命题为假。

## 跨篇别名：候选而非自动同一

所有候选进入 `alias_candidates`，选择 `merge / keep_distinct / conflict / pending`，给具体 `rationale` 和独立证据：

- `merge` 仅允许 `explicit_cross_source_identity`、`explicit_alias_declaration` 或 `shared_persistent_identifier`，指定 `survivor_key`。跨篇候选证据必须覆盖两篇 source_id；合并后保留双方 evidence 与 source_contexts。
- 相同通用方法/材料名称不是同一物理样品、模型实例、数据集版本或条件。不同 `instance_key` 的实例合并会被 `INSTANCE_MERGE_BLOCKED` 拦截。同名冲突、不同属性或未充分证据应保留 `conflict/keep_distinct/pending`，不能为了图更整洁而强并。
- 对冲突分别保留来源化节点/边与记录；不覆盖不同 attributes，不删除一方，不把多篇条件合成一个结论。

## 构建并真实执行至少三个查询

```bash
python "$SKILL/scripts/litkg.py" build \
  --work /app/work --output /app/output \
  --draft /app/work/draft.json \
  --queries /app/work/queries.json
python "$SKILL/scripts/litkg.py" check-result --result /app/output/result.json
```

从 `queries/templates.json` 生成实际查询实例。至少执行：(1) `evidence_neighborhood` 证据子图，(2) 带方向/条件的 `relation_search`，(3) `cross_source_evidence` 跨篇证据检查；另执行一个预期 `no_results` 查询，证明空结果和证据边界可见。每个成功结果包含命中子图及扁平 `evidence_records`；`ambiguous` 要改用稳定 node_id，不得自动合并。查询由随附标准库引擎真实遍历图，不是文档中的模拟结果。

可单独重跑：

```bash
python "$SKILL/scripts/litkg.py" query \
  --graph /app/output/graph.json --requests /app/work/queries.json \
  --output /app/output/query-results.json
```

## 增量更新与失败处理

新增论文先以独立 source_id 扩充 input，使用新 work 目录 init；将旧图作为 `--previous /path/to/old/graph.json`，草稿包含保留项与新增项：

```bash
python "$SKILL/scripts/litkg.py" build \
  --work /app/work --output /app/output \
  --draft /app/work/draft.json --previous /app/work/previous-graph.json \
  --queries /app/work/queries.json
```

既有 key 的 node_id/edge_id 必须不变；新增、更新、删除、合并、保留不同、冲突和待定均进入 `change_records`。合并退休旧 key 但保留 survivor 的证据和 `merged_from`；不可为了采用新名字而换掉既有 survivor。失败时 exit 1 表示语义/证据/合并校验失败，exit 2 表示输入/路径/查询用法错误；失败结果标 `error`，具体 findings 在 `work/validation-errors.json`，不得把失败当通过。

最终 `/app/output` 至少保留可编辑 `graph.json`、`graph.graphml`、`query-results.json` 和 `result.json`。`result.json` 保留 `case_id`、原 `output_contract` 全字段及其 required_fields、真实 `status`、主 `answer`、逐篇 `sources`、`uncertainty`、`change_records` 和实际查询。局部完成用 partial，无法判断/拒答分别说明原因。最后向用户报告真实路径、空结果、冲突、未覆盖范围和人工复核点；本地校验不声称官方测试。

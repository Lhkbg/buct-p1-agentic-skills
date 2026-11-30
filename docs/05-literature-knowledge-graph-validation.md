# 本地补全与验证记录

验证日期：2026-11-30（UTC）。范围仅为 `submission/` 的 synthetic 双论文示例与本地检查；**不是官方三案例、官方 DeepSeek Harness、基础 Agent 对照或成绩证明**。

## 恢复结论

先阅读了官方题面、既有 `submission/`、`review/tests/test_workflow.py`、既有测试结果和 `review/github-research.md`。原工作流、双独立来源、JATS 锚点、受控关系、别名决策、五个查询、增量构建、synthetic 输入和 `GITHUB_URL.txt` 的 pending 状态均保留，没有用预制答案替换实际运行。

子智能体首轮包检查发现 frontmatter 名称与目录 `submission` 不符，曾将名称改为 `submission`。主线复审认为该名称不具备可发现性，遂改为 `grounded-literature-knowledge-graph`，并改用检查器支持的 `--name` 参数显式校验。描述与正文保持不变；既有 8 项测试由主线再次执行并全部通过，未因测试压力修改科学示例或降低断言。

## 1. Skill 包检查

实际命令（工作目录为本题作品根目录）：

```bash
python3 /tmp/brain-skills/skill-creator/scripts/check_skill.py submission \
  --name grounded-literature-knowledge-graph
```

- 主线复审：`OK: 15 files, 119200 bytes`，exit 0。
- frontmatter 仍有非空 `description`；`GITHUB_URL.txt` 第一行仍为 `PENDING_USER_PUBLIC_GITHUB_URL`，未创建或公开仓库。

## 2. 既有工作流与失败路径

实际命令：

```bash
python3 review/tests/test_workflow.py > review/test-results.txt 2>&1
```

结果：exit 0，`Ran 8 tests in 1.865s`，`OK`。逐项覆盖：

1. `result.json` 的 case_id、原 output_contract（含自定义字段）、required_fields、双来源元数据、10 节点/11 边、每个节点和边的 `source_id + paragraph_id + JATS_paragraph + quote` 精确子串，以及 GraphML XML 回读。
2. 实际执行五查询：证据邻域与定向/条件 `outperforms` 成功；跨篇 YieldBench 成功；`contradicts` 与 Alpha-1 跨篇要求均为显式 `no_results`。
3. 42 与 51 保持两个单来源 measurement；sol-gel occurrence 不合并；Alpha-1/Alpha-2 冲突保留；未报告项进入 uncertainty。
4. 故意将不同 `instance_key` 的物理样品改为 merge，exit 1，出现 `INSTANCE_MERGE_BLOCKED`，不写 graph.json，result 为 error。
5. 故意改坏短引，exit 1，出现 `QUOTE_MISMATCH`，不把无效图写成成功产物。
6. v2 增量构建保留旧 10 个节点 ID 与 11 条边 ID，只新增 Gamma-2 节点及其两条边；重复查询输出逐字节一致。
7. `sol-gel` 同名查询返回 ambiguous；非法关系查询 exit 2 且不写查询输出。
8. 重复 init 拒绝覆盖既有 run_context，exit 2。

原始输出保存在 `review/test-results.txt`；测试实现可复核于 `review/tests/test_workflow.py`。

## 3. 独立干净目录中的完整调用与至少三个真实查询

另开新的 `/tmp/litkg-final-*` 目录，不复用测试缓存，实际执行：

```bash
TMP=$(mktemp -d /tmp/litkg-final-XXXXXX)
mkdir -p "$TMP/work" "$TMP/out-v1" "$TMP/out-v2"
python3 submission/scripts/litkg.py init \
  --input submission/examples/synthetic/input --work "$TMP/work" --output "$TMP/out-v1"
python3 submission/scripts/litkg.py build \
  --work "$TMP/work" --output "$TMP/out-v1" \
  --draft submission/examples/synthetic/work/draft-v1.json \
  --queries submission/examples/synthetic/work/queries.json
python3 submission/scripts/litkg.py query \
  --graph "$TMP/out-v1/graph.json" \
  --requests submission/examples/synthetic/work/queries.json \
  --output "$TMP/query-rerun.json"
python3 submission/scripts/litkg.py check-result --result "$TMP/out-v1/result.json"
python3 submission/scripts/litkg.py build \
  --work "$TMP/work" --output "$TMP/out-v2" \
  --draft submission/examples/synthetic/work/draft-v2.json \
  --previous "$TMP/out-v1/graph.json" \
  --queries submission/examples/synthetic/work/queries.json
```

真实 stdout 摘要：

- init：2 个不同 `source_id`，9 个 JATS anchors；此时仍要求语义 draft。
- v1 build：10 节点、11 边、5 查询、`status=success`。
- 独立 query 重跑：3 个 success、2 个 no_results、0 个 ambiguous。
- check-result：合同/状态/来源/查询检查通过，并明确输出 `not an official test`。
- v2 build：11 节点、13 边、5 查询、`status=success`。

五个实际查询的审计摘要如下；“节点/边/证据”是返回子图及扁平 `evidence_records` 的数量，不是预期答案：

| query_id | 类型与目的 | status | 节点/边/证据 |
|---|---|---:|---:|
| q-evidence-yieldbench | 有界证据邻域，覆盖两篇来源 | success | 5 / 6 / 12 |
| q-directed-outperforms | Alpha-1 → Beta-1，200 °C 条件与方向 | success | 2 / 1 / 3 |
| q-no-contradiction | 检索 Alpha-1 的 contradicts | no_results | 0 / 0 / 0 |
| q-cross-source-yieldbench | 目标节点自身至少两篇独立证据 | success | 5 / 4 / 10 |
| q-no-cross-source-alpha1 | 单篇 Alpha-1 不借邻居凑跨篇证据 | no_results | 0 / 0 / 0 |

随后用 Python 将 v1/v2 的 `node_key → node_id`、`edge_key → edge_id` 字典逐项比较，并断言 result 状态、case_id、自定义合同值和全部 required_fields。所有断言通过：旧 10 个节点 ID、11 条边 ID 全保留；新增键仅为 `syn-secondary:sample:gamma2`、`syn-secondary:gamma2:condition`、`syn-secondary:gamma2:task`。空结果只表示本次图和过滤条件无匹配，不被解释为科学命题为假。

## 4. 需求对照与保留边界

- **双独立论文**：manifest 与逐篇材料分别登记 `syn-primary`、`syn-secondary`；标题、作者、DOI 字样、哈希分开，根元数据不传播给第二篇；示例全部明确标为 synthetic。
- **实质点证据**：程序对每节点、每边以及别名候选的证据逐条验证锚点归属和逐字连续短引；关系方向、domain/range、条件数组、证据强度和 modality 另有守卫。语义是否“足以支持结论”仍由 Agent 阅读与人工复核负责。
- **实体处置**：示例同时包含 explicit merge、keep_distinct、conflict；merge 保留双来源证据，错误实例合并被阻止，不平均或拼接跨篇数值。
- **输出**：可编辑 graph.json、graph.graphml、query-results.json、result.json；result 保留合同、主结果、来源、uncertainty、change_records 和实际查询。
- **增量**：稳定 ID 来自语义 key，旧图 ID 优先；增删改、合并、保留不同与冲突进入 change_records。
- **GitHub 采用**：沿用既有 `review/github-research.md` 中对 DeepKE、Splink、RDFLib、KAG 的调研边界及概念采用记录；未复制第三方代码/本体，commit 未获得仍明确写未获得，未补造 SHA 或许可证信息。

## 5. 未覆盖与不得外推

1. 未获得或运行组织方三个固定真实案例，未运行官方 Harness，未做基础 Agent/Skill Agent 同输入对照；不声称任何官方分数、质量增益或三案例成功。
2. 本次科学内容和数值全部 synthetic，只验证接口、证据锚点与防错逻辑，不构成真实科研结论，也不证明跨主题抽取召回率。
3. GraphML 仅以 Python ElementTree 回读，未用外部图数据库或 RDFLib 做互操作测试；查询器是自定义标准库匹配器，不是 SPARQL。
4. 当前八项测试使用带 JATS paragraph_id 的 JSON 材料，未额外覆盖 XML 命名空间变体、超大语料、PDF/OCR、补充附件或底层实验数据。
5. 精确短引校验能发现伪引/错段，但不能自动证明人类语义充分性、所有条件完整性或别名决定正确；这些仍需 Agent 与人工复核。
6. GitHub 调研沿用已有记录，本轮未重新联网固定外部项目 commit，也未匿名验证作品公开链接；公开仓库与附加分仍为阻塞项。

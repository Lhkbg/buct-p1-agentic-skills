# 使用与复现说明

## 1. 用途和输入

`atomic-evidence-nanopublication` 将实际科研材料转换为“原子断言—最小充分短引—精确位置—来源—本地RDF”的可复核草稿。它不是论文检索器、自动事实判定器或联网发布客户端。

必需输入：

- `/input/case.json`：对象，含 `case_id`（也接受 `id`）。
- `/input/task.md`：实际任务，必须阅读。
- 其他实际材料：初始化器递归登记；跳过根目录的case/task/output_contract三份控制文件和隐藏路径，拒绝symlink。
- 原 `output_contract`：优先读 `/input/output_contract.json`，否则读case的 `output_contract` 或 `outputContract`。支持字段名列表、字段描述列表、直接字段映射及JSON Schema式 `properties/required`。

对于无可用UTF-8文本层的PDF/扫描件，Agent须先调用平台实际提供的PDF/OCR/渲染工具。Skill不内置OCR，也不把“needs_agent_extraction”冒充已读。

## 2. 依赖和安装

核心仅需 Python 3.10+ 标准库；实测 Python 3.12.4。无需安装、网络、账号、Java、API key或数据库。

- `jsonschema`（可选）：有则运行完整提交内JSON Schema；无则运行必需根字段/类型和语义结构降级检查。
- `rdflib`（可选）：有则使用其JSON-LD/Turtle解析并检查唯一四元组数；无则回读本Skill生成的展开式JSON-LD和一行一三元组Turtle子集。

如环境允许且确需第三方互操作，可在用户指定环境安装，而不是Skill静默联网：

```bash
python -m pip install 'jsonschema>=4,<5' 'rdflib>=7,<8'
```

本次第三方解析互操作仅临时安装 `rdflib 7.6.0` 到 `/tmp/nanopub-rdflib`；未把依赖或第三方源码打包进submission。官方运行是什么包版本由平台决定，本Skill不捏造。

## 3. 正式运行

```bash
SKILL=/skills/weekly-skill
python "$SKILL/scripts/nanopub.py" init \
  --input /input --work /app/work --output /app/output
```

立即形成partial checkpoint。阅读 `work/run_context.json`、task、实际材料以及draft schema，编辑 `/app/work/draft.json`。如果原合同规定额外字段，在 `contract_values` 填同名key；保留未知自定义字段，不能用生成的固定字段覆盖原合同。`case_id/status/assertions/sources/uncertainty/change_records/artifacts/validation`由工作流控制。

无文本层材料的登记命令（`src-001`只是示例，应使用context实际ID）：

```bash
python "$SKILL/scripts/nanopub.py" ingest --work /app/work \
  --source-id src-001 \
  --text /app/work/extracted/src-001.txt \
  --metadata /app/work/src-001.metadata.json
```

metadata JSON例子仅说明形状，**不是要补的值**：

```json
{"title":"not_reported","authors":"not_reported","year":"not_reported","version":"not_reported","identifiers":[]}
```

完成后：

```bash
python "$SKILL/scripts/nanopub.py" finalize \
  --input /input --work /app/work --output /app/output
python "$SKILL/scripts/nanopub.py" check-result \
  --input /input --work /app/work --output /app/output
```

必须看退出码：0为局部技术校验通过，1为finding（结果降级partial），2为输入/解析错误。若材料被改、工作稿非法或RDF缺图，guard不会通过。若时间不足，保留partial并明确剩余人工位置，不能将requested_status改为success规避错误。

## 4. 可复现synthetic调用（非正式案例）

以下24条断言均为虚构教学输入，不是科学事实、组织方三案例、白板或预生成正式答案。

```bash
SUB=/path/to/this/submission
RUN=$(mktemp -d /tmp/nanopub-example.XXXXXX)
cp -R "$SUB/examples/synthetic/input" "$RUN/input"
python "$SUB/scripts/nanopub.py" init \
  --input "$RUN/input" --work "$RUN/work" --output "$RUN/output"
cp "$SUB/examples/synthetic/work/draft.json" "$RUN/work/draft.json"
python "$SUB/scripts/nanopub.py" finalize \
  --input "$RUN/input" --work "$RUN/work" --output "$RUN/output"
python "$SUB/scripts/nanopub.py" check-result \
  --input "$RUN/input" --work "$RUN/work" --output "$RUN/output"
```

题集在 `examples/synthetic/input/task.md`，原合同在同目录 `output_contract.json`，24条语义工作稿在 `examples/synthetic/work/draft.json`（20 direct、2 indirect_inference、2 unsupported）。短引不是预想的官方答案，偏移是从附带虚构材料计算的可核验示例。

## 5. 输出布局和模型

| 产物 | 内容 |
|---|---|
| `/app/output/result.json` | case/task回答、原合同全字段、真实状态、全部断言、材料来源、使用锚点、uncertainty、change_records、验证与完整文件清单 |
| `assertions.jsonl` | 每行一个可编辑断言；即使某条校验失败也保留，便于修复 |
| `nanopublications.jsonld` | 展开式JSON-LD 1.0/1.1兼容命名图数据；四角色由head连接 |
| `rdf/<assertion_id>/head.ttl` | nanopub根与assertion/provenance/pubinfo图链接 |
| `rdf/<assertion_id>/assertion.ttl` | 主谓客方向、rdf:Statement重述、条件、限定、否定、因果与置信说明 |
| `rdf/<assertion_id>/provenance.ttl` | 证据短引、精确偏移、facet覆盖、锚点和材料来源链；间接推论单独记录 |
| `rdf/<assertion_id>/pubinfo.ttl` | 本地工具、case和明确未发布/未签名/无Trusty状态 |
| `rdf-manifest.json` | 每个断言与四个真实Turtle文件的映射 |

本地URI是 `urn:local:nanopub:<case>:<assertion>[:role]` 等可复现值。标准 `np:` 命名空间用于图角色，PROV/DCTerms用于来源，自定义字段使用 `urn:local:nanopub-vocab:`，不假装外部本体已批准它们。四份Turtle与JSON-LD命名图配对，因为普通Turtle本身不编码命名图；没有另行把四图扁平成一个伪造语义的TTL。

## 6. 常见finding和人工接管

| code/状态 | 处理 |
|---|---|
| `MATERIAL_MISSING` / `SOURCE_HASH_MISMATCH` | 恢复实际输入或从新work目录重新初始化，不修改哈希掩盖变化 |
| `UNKNOWN_SOURCE` / `UNKNOWN_ANCHOR` | 使用run_context实际登记ID；OCR材料先ingest |
| `INVALID_QUOTE` / `INVALID_QUOTE_RANGE` | 复制准确短引并重算锚点内零基、end-exclusive字符偏移 |
| `LOCATOR_MISMATCH` | 按实际锚点页/段修正；图表另给position |
| `MISSING_EVIDENCE` | 找最小的直接支撑句，或改unsupported而非拼接无关证据 |
| `INCOMPLETE_EVIDENCE_COVERAGE` | 把遗漏的主体/关系/客体/条件/否定/限定等facet补入证据，或缩减断言 |
| `UNSUPPORTED_WITH_EVIDENCE` | 若能直接支撑则改direct并审语义；否则留空证据与search_scope |
| `MISSING_INFERENCE_RATIONALE` | 将各前提与推理桥分开写，降低confidence |
| `MISSING_CONTRACT_FIELD` / `EMPTY_CONTRACT_FIELD` | 保留并填写原key；未报告应给显式说明而不是null |
| `INVALID_JSONLD` / `INVALID_TURTLE` / `*_DATASET_MISMATCH` | 从干净draft重跑finalize，不手工修计数/检查结果 |
| `RESULT_MISMATCH` | 结果被手改或版本混用；检查实际diff后重新导出 |

技术校验不能证明短引在语义上真的充分，也不能保证OCR与视觉一致。原子性、关系方向、最小性和因果含义仍需Agent逐条阅读原文，必要时人工复核。

## 7. 限制、维护和GitHub状态

- 适合输入边界清楚的论文片段、全文文本、表格/OCR登记材料；不是通用自然语言推理或自动科研真伪判定器。
- 不联网检索、签名、发布、撤回或生成Trusty URI；不取代成熟的nanopub-java/nanopub-py发布流程。
- 内置JSON-LD/Turtle回读器只覆盖本导出的受限语法，用于无依赖降级，不是对任意RDF文件的通用解析器。
- 原合同解析覆盖说明中的常见形状；复杂服务端合同仍需人工核对result的key/value约定。
- 无真实材料时不输出科学断言；样例全部保留SYNTHETIC标识。
- `GITHUB_URL.txt` 第一行记录本作品的公开 GitHub 地址；公开仓库用于展示与评审，不等于已执行赛事提交。

故障排查和新增规则时，应保持 `SKILL.md`、schema字段字典、实现及examples同版。外部实测源码和真实命令报告在交付目录的 `review/`，不是Skill运行依赖。

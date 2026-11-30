---
name: atomic-evidence-nanopublication
description: 从用户提供的科研论文、摘录、表格或实验记录中拆分单一可判定原子断言，绑定最小充分精确短引与页/段/字段位置，区分直接证据、间接推论和未支持，并导出保留assertion/provenance/pubinfo的本地JSON-LD与Turtle；适用于nanopublication草稿、科研断言证据对齐和可复核知识单元生成。邻近非触发：普通摘要或全文翻译且无需原子断言/证据导出、仅书目检索、通用RDF格式转换、非科研问答、写作润色、真正联网发布/签名/Trusty URI生成，以及只需PDF或Office版式处理的任务。
---

# Atomic evidence → local nanopublication

## 边界与事实纪律

只把**本次实际输入**当作科学事实来源。先读 `/input/case.json`、`/input/task.md`、实际材料和其中/旁边的 `output_contract`；不得凭文件名、领域标签、常识或记忆补造成分、效应、作者、年份、版本、DOI或数据库标识。题干要求什么就只覆盖什么。

本Skill产生**未发布的本地可复现草稿**，不是已注册 nanopublication。只使用生成器给出的 `urn:local:...`，或输入材料中真实出现的标识符。绝不捏造 nanopub URL、Trusty URI、签名、DOI、时间戳或发表状态；不联网检索/发布，不索取密钥。邻近任务不触发本Skill，边界见 frontmatter description。

## 固定运行位置

正式运行时Skill位于 `/skills/weekly-skill`。所有中间语义工作在 `/app/work`，最终结构化结果和可编辑机器产物在 `/app/output`。先建立checkpoint，再阅读和改进；不要等最后一次调用才写输出。

```bash
SKILL=/skills/weekly-skill
python "$SKILL/scripts/nanopub.py" init \
  --input /input --work /app/work --output /app/output
```

此步实际登记材料字节SHA-256、task/case哈希、原合同字段、精确段落锚点，并立即写出 `status=partial` 的 `/app/output/result.json`、空JSONL、空JSON-LD与RDF清单。初始化后必须继续语义阅读，不得把checkpoint当完成结果。`init`拒绝覆盖已有工作目录。

## 阅读、文本层与来源登记

1. 先读任务和材料；列出所问实体、终点、条件、比较方向、指定字段和排除范围。保留原合同所有key，包括自定义key。
2. UTF-8文本/Markdown/CSV/JSON等材料由初始化器直接锚定。对PDF、扫描件、双栏文本或图表，使用运行环境实际提供的解析、渲染或OCR工具读取；不可依据标签假装已读。
3. Agent提取的文本写入 `/app/work/extracted/`，页间用换页符 `\f`，段间用空行。将所读页/段登记为精确原文锚点：

```bash
python "$SKILL/scripts/nanopub.py" ingest --work /app/work \
  --source-id src-001 --text /app/work/extracted/src-001.txt \
  --metadata /app/work/src-001.metadata.json
```

4. metadata只能含材料中实际转录的 `title/authors/year/version/identifiers`；缺项保持 `not_reported`，标识符列表为空。不能做外部补全。OCR不完整、页序可疑、双栏错序和图中不可读文字需进入 `uncertainty`，能完成的部分降级为partial。
5. 不要编辑 `run_context.json` 的原始哈希和既有锚点。材料变化会被检出并停止成功状态。不要从其他来源复制“近似”短引。

## 原子断言判据

编辑 `/app/work/draft.json`，完全遵循 `schemas/draft.schema.json` 与 `FIELD_DICTIONARY.md`。

- 每条只有一个可独立判定的 `subject → predicate → object`。并列终点、不同比较、不同条件或不同因果关系拆成不同ID；不要把整段摘要放进statement。
- **方向显式核对原文**：干预是subject、受影响终点是object；A高于B用greater_than(A,B)，A属于B用part_of(A,B)；关联不自动改写成因果。
- 条件、时间点、剂量、种群、模型、实验体系、字段/图表限定留在本条，不能“拆细”后丢失。保留hedged/speculative/expected等语气。
- `negated`表示原命题的否定；`causal=true`只用于明确因果谓词causes/prevents/inhibits/activates。larger than/associated with都表示非因果。predicate=other时用relation_label保留原文方向。
- `statement`必须与结构化关系一致，不能陈述一个值、subject/object却放另一个值。复合因果链可保留一条明确直接关系，但“导致且同时改善另一个终点”应拆开。

## 最小充分证据

对每条 `direct`：

- 选择能同时覆盖subject、关系方向和object的最短连续原文，条件/否定/限定/因果词凡留在断言中就必须含在证据并集里。不要截掉“仅体外”“未显著”“可能”“在该队列中”等限定，也不要附带整段背景。
- `quote`必须逐字等于登记锚点的 `[quote_start:quote_end]`（零基、end-exclusive、Unicode Python字符偏移）；page/paragraph必须与锚点一致。图表另在position标字段、figure/table/formula；没有就是 `{}`，不可编造。
- 用 `covers` 标注实际覆盖的facet，并在 `minimal_rationale` 和 `evidence_sufficiency` 解释“为何够”和“为何不再短/不再长”。多段证据允许，但不能以多引代替原子性。

对 `indirect_inference`：分别引用各前提，覆盖 `premises`，在 `inference_rationale` 写出推理桥；confidence只能low/moderate。原文没直接说出的关系不得标direct，两个前提也不得拼成假“原文短引”。

对 `unsupported`：evidence必须为 `[]`、confidence为unassessed，给unassessed_reason并双向链接uncertainty。`not_reported`不是“阴性结果”；不足、冲突、无法读取和超出范围分别说明。所有not_reported/unsupported都要写实际search_scope。

材料冲突时分别保留各自有证据的断言，记录 `material_conflict` 与所涉来源；不要平均、择一删除或伪造一致。缺失关键答案时用unsupported显式表达边界， requested_status按完成情况选择success/partial/unable_to_determine/refused。

## 定稿、机器可读与错误处理

```bash
python "$SKILL/scripts/nanopub.py" finalize \
  --input /input --work /app/work --output /app/output
python "$SKILL/scripts/nanopub.py" check-result \
  --input /input --work /app/work --output /app/output
```

- `0`：所编校验通过；不代表科学内容经过官方评审。
- `1`：语义/锚点/合同/RDF等校验失败。仍会保留partial结果，但未通过断言不进入RDF。读finding的code/path，修复draft后再跑；不得改validation假装通过。
- `2`：输入、JSON、路径或编码错误。修复输入；不能把exit 2当pass。

最终结果必须保留case_id、原output_contract全字段、真实status、主答案、assertions、sources、uncertainty和change_records。`assertions.jsonl`是可编辑逐条视图；`nanopublications.jsonld`是展开式JSON-LD命名图；每个有效断言有 `rdf/<ID>/{head,assertion,provenance,pubinfo}.ttl` 四份真正的Turtle图，`rdf-manifest.json`链接它们。Turtle不伪装成包含命名图的格式。

定稿器和守卫会执行schema、ID唯一性、关系/否定/因果标记、证据facet、精确短引与偏移、锚点归属、材料哈希、不确定性回链、合同保留、JSON-LD/Turtle重解析和数据集一致性检查。存在jsonschema/rdflib时使用它们；缺失时执行内置结构和**本导出子集**回读检查，不宣称内置器是通用完整RDF库。最后向用户报告真实状态、产物路径、具体不确定项和仍需人工复核的位置。

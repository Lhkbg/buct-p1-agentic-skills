---
name: structured-literature-notes
description: 面向真实科研论文及补充材料的可核验结构化阅读：当用户要求按原文章节和论证顺序总结、制作含问题/数据/方法条件/结果/结论/限制的论文卡、提取可检索知识点、保留未报告与冲突，或让关键笔记回链原文页码/段落/图表和短引时触发。邻近但不触发：只做 PDF/OCR/格式转换、只要无出处摘要或自由写作、仅全文翻译、无材料的文献检索、复现实验或编造数据；组合任务中只把本流程用于论文阅读、证据定位与知识结构化部分。
---

# 文献总结与结构化笔记：章节、断言、证据三层分离

## 目标和硬边界

读取**本次实际** `/input/case.json`、`task.md`、`output_contract` 和论文材料，形成可编辑、可检索、可复核的笔记。科学事实只能来自实际材料；示例永远是 synthetic，不得据文件名、领域标签或记忆预填正文。

采用三层模型：

1. **Evidence**：真实 source、实际论文 outline、原文锚点；只存读取到的原文，不写大意。
2. **Semantic notes**：Agent 判断章节目的、论文卡、知识点归并、断言类别/强度、冲突和未报告。
3. **Deterministic package**：脚本检查合同、锚点、覆盖、重复/冲突记录并输出 Markdown/JSON。脚本通过不代表语义正确，不能用关键词规则代替阅读。

先读 `references/method.md` 与 `references/schema.md`。完整接口、示例和故障说明见 `USAGE.md`。脚本仅需 Python 3.10+ 标准库；PDF 文字/图像提取使用本次环境实际提供的工具，不假定某个解析器或外网可用。

## 运行契约（不可跳过）

1. 官方路径为 `/input`、`/app/work`、`/app/output`，Skill 根目录由当前 `SKILL.md` 所在位置解析为 `$SKILL_ROOT`，不得使用作者本机路径。
2. 找到实际 `output_contract`：优先任务声明的独立文件，其次 case 内 `output_contract`/`outputContract`。不要按 synthetic 字段猜正式合同。
3. 所有中间稿放 `/app/work`，最终 `notes.md`、`notes.json`、`result.json`、验证报告放 `/app/output`。尽早保留 partial，增量完善。
4. `result.json` 必须保留真实 `case_id`、实际合同的**全部请求字段**、`status`、`sources`、`uncertainty`、`change_records`。额外的任务特定合同值写入 `work/notes.json` 的 `contract_values`；保留字段不得借此覆盖。
5. 状态必须是 `success / partial / failed / not_determinable / refused` 之一。材料缺失、不可读、证据不足、冲突、服务失败分别记录，不统称成功或“未报告”。
6. 若合同另需 Office/幻灯片/图形，须提供真实可编辑文件及实际渲染的 PDF/PNG 预览；普通 Markdown/JSON 笔记不伪造这些格式。

## A. 初始化并保存诚实 partial

```bash
python3 "$SKILL_ROOT/scripts/notes_pipeline.py" init \
  --input /input --work /app/work --output /app/output
# 只有合同另在明确路径时才追加：--contract /input/实际合同.json
```

初始化会读取 task、计算全部实际材料的 sha256 清单，并写出 `run_context.json`、`evidence.json`、`notes.json` 骨架及 early partial。它拒绝覆盖已有 work 文件，避免误删 checkpoint；继续已有任务时直接编辑 work，不重复 init。

随后完整阅读 task 和材料。清点主文、补充材料、附录、图表、扫描页、加密/权限限制和文字层质量。PDF 要根据真实页、块、栏、图题和表题提取，不得假定已有文本层。双栏错序、OCR 低置信、公式/图像缺失写入 uncertainty；必要时只对可读部分标 partial。

## B. 建 evidence：先恢复论文自己的骨架

编辑 `/app/work/evidence.json`，字段格式严格见 `references/schema.md`：

- `sources`：沿用初始化给出的实际 path 和 hash，可改 `source_id`，但不得添加未读取材料作为科学证据。
- `anchors`：每条包括 `anchor_id/source_id/section/text`，并至少有 `paragraph/page/figure_table` 一个细粒度定位。页码可用实际 PDF 页和印刷页对象分别记录，不能猜。
- `outline`：按主文/补充材料的真实标题与论证顺序列出 `source_id/section/order/anchor_ids`。不是要每篇套 IMRaD；理论、综述、方法、短文和无编号章节都服从原文。任务排除的章节仍保留在 outline，笔记以 `out_of_scope + coverage_reason` 明示。

锚点 `text` 是实际提取的原文片段。短引必须逐字是它的 substring，不用省略号拼接、不“修正”原文。跨页段可保留页范围与段落标识；图表锚点定位图/表号、题注、行列或单元格。抽取文本与渲染页不一致时保留实际所见并标不确定，不伪造短引。

## C. 逐章做语义笔记，而非通篇压摘要

按 outline 顺序填写 `notes.sections`：

- `purpose`：本节在论证中的作用；若为直接陈述标 `source_fact`，作者对本节意义的解释标 `author_interpretation`，自己的概括标 `reader_inference`。
- `notes`：保留前提、样品/语料、变量、对照、条件、数值、否定、范围、结论和限制。每条关键笔记至少一条本章节锚点；跨章节前提可额外引用，但不能只拿别章证据代替本章。
- `transition_to_next`：原文明确承接则引用原文；自己建立的逻辑关系必须标 `reader_inference`，不能冒充作者结构。
- 不可读或任务范围外不要删章：使用 `partial/unreadable/out_of_scope` 和可接管的 `coverage_reason`。

论文卡六个数组 `problem/data/methods_conditions/results/conclusions/limitations` 都必须存在且非空。确实检索后没写的内容用 `not_reported` 条目占位，不能为了“字段齐全”编造。多个阅读/问答/提取子任务写入 `task_results`，每条答案仍走同一断言与锚点结构。

## D. 区分事实、解释、推断、未报告，并保留强度

每条 note/KP 都显式填写：

- `source_fact`：原文直接报告的方法、观察、数据或陈述；不是“已经由你证明为真”。
- `author_interpretation`：作者的解释、讨论、因果主张或结论，保留其主体。
- `reader_inference`：Agent/读者跨句计算、比较、综合或推论；同时列出作为前提的证据。
- `not_reported`：在明确 `search_scope` 内未找到，不得附一条看似支持“没有”的事实锚点；必须进入 uncertainty。

`strength` 独立记录：`asserted` 为直接断言，`hedged` 为可能/提示/在特定条件下等限定，`speculative` 为推测或读者假说，`not_applicable` 仅供 not_reported。不要把 may/suggest/associated with 改成“证明/导致”，不要把单组条件改成普遍规律。原文限定词应留在短引中。

## E. 可检索知识点：候选去重与冲突保真分开

每个 KP 有稳定 `id`、`canonical_name`、`aliases`、`tags`、独立 `text` 和证据。先去重再编号：

1. 术语、缩写和别名只有在同实体/同概念语境才合并；同名不同物不可机械合并。
2. 比较主体、谓词、客体、方向、极性、数值、时间、剂量/样品/模型、统计条件和强度。仅措辞不同且语义等同时归并，保留全部锚点和代表性限定表述。
3. 条件不同的陈述即使在自由文本中相反，也保留各自条件。无法判断是等价、条件效应还是冲突时保留两条并记录 uncertainty。
4. 真正或表面冲突使用共同 `conflict_group`，并在 `conflicts` 记录双方 ID、描述和 `unresolved/scope_resolved/source_disagreement`。不得只留“综合结论”；unresolved 必须另有 conflict uncertainty。
5. 脚本能查规范化重名、重 alias、重复 statement 和 conflict 集合断链，**不能判断语义等价或发现全部冲突**。Agent 必须另做语义复核。

## F. 未报告、不确定和修改账

- 未报告：写明实际搜索过的章节、附录、表图与补充材料；不等于“该现象不存在”。
- 无法判断：材料存在但文字/图表/证据不足，标 `not_determinable` 或 partial，给出需要人工查看的位置。
- 冲突：保留双方 ID 与各自强度，说明是否能用条件/时间/群体解释；不在 change record 中“解决”成单条事实。
- `change_records`：记录实际初稿到修订的 target/before/after/reason；没修改就是空数组，不编造审计历史。

## G. 确定性检查、语义回读和打包

```bash
python3 "$SKILL_ROOT/scripts/notes_pipeline.py" finalize \
  --input /input --work /app/work --output /app/output

python3 "$SKILL_ROOT/scripts/notes_pipeline.py" check-result \
  --input /input --output /app/output \
  --report /app/output/result-guard.json
```

- `init/finalize/check-result` 成功为 exit 0；finalize/guard 检出错为 1；JSON、路径或运行输入错误为 2。失败路径仍要读 `/app/output/validation.json`，不能把旧报告当本次通过。
- 出错时编辑 work 的语义稿或真实锚点，再重跑；不要删除 finding、伪造匹配短引、放宽验证或直接把 status 改成 success。
- finalize 会展开每条 evidence 为 `source_id + section + paragraph/page/figure_table + anchor_id + quote`，并同步写 `notes.md/json/result.json`。有 error 时若原稿写 success，会自动降为 partial；结构合法的 partial 可以 exit 0，但不代表任务已经完整。
- guard 通过仅表示合同字段、case_id、状态字段类型与声明 artifact 相符。它不验证科学语义。

最后逐条抽读论文卡、章节结论、每个冲突成员和关键数值，对照短引上下文；把脚本覆盖不到的误归纳、漏冲突、抽取错序等残余风险写进 uncertainty，再重跑。正式案例和白板由平台提供，不声称 synthetic 是官方测试或对照增益。

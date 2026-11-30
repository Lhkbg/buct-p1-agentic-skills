---
name: literature-translation
description: 面向真实科研文献的可核验翻译工作流：当用户要求论文或科研 PDF 的全文/指定区间翻译、术语抽取与锁定、长文跨页跨栏续译、段落级双语对照，或术语/数字/单位/公式/引用/否定/限定的一致性核验时触发。邻近但不触发：没有翻译要求的论文摘要或问答、脱离原文的自由写作、一般文学翻译、单纯语言润色、伪造实验数据或参考文献；若任务同时包含翻译，则只把本流程用于翻译及证据核验部分。
---

# 科研文献翻译：先对齐证据，再翻译，再回扫

## 目标与边界

把实际科研材料转为**可编辑、逐段可回查、术语受控、错误可定位**的双语结果，而不是只写大意或流畅改写。翻译、图表题注、表头、公式、引文标记与任务要求的其他结果均服从 `task.md` 范围。所有关键结论回到原文页码、段号、字段、图表或公式位置；不补造材料未报告的信息。

确定性脚本只能发现已编码问题，不能证明译义、指代、OCR 或科学结论正确。必须通过人工/Agent 逐段语义复核补足，并把残余风险写入 `uncertainty`。

## 触发与邻近非触发

### 触发

- 英译中或其他语言对的科研论文、预印本、技术报告、补充材料翻译。
- 只译指定页、章节、段落、图表题注，同时要求保留证据边界。
- 已有译文需要术语统一、双语对齐、漏段/重段检查、数字/公式/引用/否定/限定回扫。
- 长文分批翻译，需要跨页段落合并、上下文交接和断点续译。

### 邻近非触发

- 仅要求概括、评价、复现、文献问答或生成研究内容而不需要翻译。
- 无原文依据的“看起来专业”的改写、编造引文/出处/数值、文学或营销翻译。
- 只做 PDF 格式转换、OCR 或排版而没有翻译/译文核验要求。

## 运行契约（不可跳过）

1. 读取 **`/input/case.json` 和实际 `task.md`**（通常在 `/input/task.md`）；若不在该处，在提供的输入区定位，不猜内容。读取实际 `output_contract`，无论它嵌在 case、独立 JSON 还是任务说明中。再枚举并读取本次实际论文、补充材料、已有词表和 artifact。
2. 以实际材料为唯一科学事实依据。不得根据文件名、领域标签、示例或记忆预填正文；正式 synthetic 示例只说明接口。
3. 在 `/app/work` 留存中间稿、抽取日志和 checkpoint；在 **`/app/output`** 保存最终实际结果与可编辑文件。尽早写入诚实的 partial 结果，再增量完善。不要依赖作者本机路径、未声明软件、秘密或外网。
4. 最终 `result.json` 必须包含真实 `case_id`、**实际合同要求的全部原字段**、`status`、`sources`、`uncertainty`、`change_records`。不改变合同字段名称/类型，不以自有 schema 替代合同；额外诊断字段放在合同允许的位置。
5. 可编辑译文至少包括结构化 JSON 与 Markdown；若合同要求 Office、幻灯片或图形格式，提供真实可编辑文件和实际渲染的 PDF/PNG 预览。此处普通 Markdown 翻译不伪造 Office 预览。
6. 记录真实运行限制。材料缺失、文字层缺失、扫描模糊、无法判断、材料冲突、服务失败分别说明，不统称“成功”。禁止编造基准成绩、正式案例、源版本或软件状态。

## 必备资源

先阅读：

- `references/method.md`：术语生命周期、跨页对齐、语境交接、保护与语义复核。
- `references/data-contracts.md`：`source_map.json`、`translation.json`、`glossary.json` 和结果记录格式。
- `references/qa-rules.md`：检查码、退出码、语言覆盖和误报边界。
- `references/en_zh_markers.json`：默认英译中否定/限定/关系报警词。其他语言对必须提供经审阅的兼容 rules，或禁用该组检查并明确人工复核，不得套用英语规则。

脚本只依赖 Python 3 标准库。Skill 根目录由当前 `SKILL.md` 所在目录解析，下文称 `$SKILL_ROOT`，不要假定开发机目录。

## 执行流程

### A. 识别范围、材料与文字层

1. 明确源语言/目标语言、全文或区间、是否包含参考文献正文、图表内文字、补充材料和附录。任务没要求的扩展内容不要擅自加入。
2. 建立材料清单：真实文件名、格式、页数、可读性、文字层/OCR 状态、sha256（可计算时）、用途。可读取 PDF 的文字/坐标信息时保留页、块、栏坐标；不可用而平台有 PDF/OCR 工具时按实际环境使用。扫描件先 OCR，低置信字符进入人工确认清单。
3. 检查标题、摘要、章节、正文、题注、表头、公式、通信/页眉页脚及参考文献标记。重复页眉页脚或不可译图形不能静默丢弃：在抽取日志中列出排除范围与理由，任务要求时仍保留其块记录。
4. 材料不存在、路径不可读或指定区间不存在时，保留真实 case_id，写 `failed`/`partial`、实际错误、已检查路径和人工接管点；不得用相似论文替代。

### B. 建 source map：跨页跨栏只合并，不复制

1. 按真实阅读顺序建立不可变块 ID，如 `p0003-c02-b005`；再建立稳定逻辑段 ID，如 `s0042`。每段记录 `source_block_ids`、页起止、section、kind 和原文；可获得时保留 bbox。不要用数组位置代替 ID。
2. 跨栏时先完成一栏的阅读顺序再进下一栏；避免把左右栏按横向行交错。跨页时依据句法、标题边界、缩进、块位置和上下文判断是否同段，不能只因相邻就合并。
3. 只在证据支持时修复行末软连字符和换行。合并段保留 `raw_fragments`（块 ID、页、原文片段）、`page_start/page_end`；未合并的接续段使用 `continues_from` 指向真实段 ID。原词拼写不确定时不臆修，记录 uncertainty。
4. 标题、摘要、正文、图注、表头/单元格、公式说明、结论均编号；按任务范围保留独立公式与编号。任何合并/排除都必须可逆回查。

### C. 先抽取候选术语，再锁定，再翻译

1. 从标题、摘要、章节标题、正文、图注和结论抽取重复出现的领域名词短语、缩略语、符号和单复数/拼写变体。记录首次及全部出现段 ID、原文语境、候选译名、依据、置信度、状态。
2. 优先级：用户/任务锁定词表 > 材料自定义译名或缩略语 > 可核验的领域资源 > Agent 建议。外部依据只有在实际读取后才能引用 URL/版本，否则写 unknown。不要把 Agent 建议伪装成词典结论。
3. `locked` 才能强制；不确定项保持 `candidate` 并进入 uncertainty。一个源术语出现多个冲突锁定译名时先解决冲突。专名、基因/蛋白、化学名、统计术语、指标缩写要区分语境，避免用宽泛子串误锁。
4. 每批翻译都携带完整锁定词表、当前段、前后必要语境和最近交接记录。长上下文压缩后必须重新附上锁定表，不依赖模型记忆。

### D. 保护不可改元素并分段翻译

1. 翻译工作稿中把公式、数值及单位、数字/作者年份引用、公式/图表交叉引用、代码和特殊标识替换为 `[[FORMULA:F001]]`、`[[CITATION:C001]]`、`[[NUMBER:N001]]` 等唯一 token；映射保存原文字符串、类型、段 ID、原始位置。
2. 指示译者 token 不改名、不翻译、不重排、不增删；每批收回后先用 token 计数核验，再精确恢复 raw value。最终可编辑译文中不得残留未解释 token；无法恢复时标 `partial` 和人工接管段，不可重打公式“补全”。
3. 每次只处理语义完整的若干段。保留段 ID 数组，返回顺序不能作为唯一对齐机制。每批立即保存 translation.json checkpoint，已存在段不重复请求；下批携带前一段结尾、当前段及后一段开头，不把上下文段再次输出。
4. 忠实保留因果、让步、比较、指代、否定、情态和范围限定。不知道的术语/句子写显式待确认记录，不能用流畅表达掩盖。每段 `translation_basis` 记录术语、跨页拼接、特殊关系或保护恢复依据，而不是空泛“直译”。

### E. 全篇一致性回扫与双语输出

1. 合并所有批次后按 source map 顺序检查：ID 缺失/增加/重复、空译文、跨页 provenance、可选复制原文不一致、同一长译文误配多个不同源段。
2. 回扫标题、摘要、正文、图注和结论中的每个 locked term。出现源术语而锁定目标译名不存在即修复；`forbidden` 变体也检查。修改术语先改词表版本/依据，再逐段修改，并写 `change_records`（段、before/after、理由、证据）；不要盲目全局子串替换。
3. 对数字、单位、公式、引文、图表/公式交叉引用做逐段 multiset 对照。默认保留数字格式、前导零、正负号、小数、单位和公式字符；任务明确要求单位换算或本地化时才可改变，并保留原式、换算依据和 change record。
4. 对否定、可能/近似/仅/至少/至多/分别/全称范围，以及因果和让步做语义回扫。词标报警可能有误报/漏报，Agent 必须读上下文裁决，不能靠替入一个报警词机械消错。
5. 用 renderer 输出逐段 Source/Translation、页/段/块定位、译法依据和术语账。每段仍能回看同一原文，不能只给连续目标语言文章。

### F. 确定性检查、语义复核与结果封装

运行：

```bash
python3 "$SKILL_ROOT/scripts/translation_qa.py" \
  --source /app/work/source_map.json \
  --translation /app/output/translation.json \
  --glossary /app/output/glossary.json \
  --output /app/output/qa.json --report /app/output/qa.md

python3 "$SKILL_ROOT/scripts/render_bilingual.py" \
  --source /app/work/source_map.json \
  --translation /app/output/translation.json \
  --glossary /app/output/glossary.json \
  --output /app/output/bilingual.md
```

- QA exit 0：没有 error（可能有 warning）；exit 1：存在 error（`--strict` 时 warning 也失败）；exit 2：输入/JSON/schema 错误，不能把之前报告当作本次结果。
- 修复真实问题后从原命令重跑。不要删除 finding、放宽规则或添加无依据译名来“通过”。WARNING/INFO 与脚本不能覆盖的语义问题写进 `uncertainty`。
- 非英译中且无兼容规则时，脚本会明确 `semantic_rules_applied=false`；仍运行结构/字面检查，并人工完成语义关系回扫。
- 按实际合同组织主结果与证据，sources 指向实际文件名和页/段/块，change_records 记录 QA 后修复。没修改就为空数组。

最后运行：

```bash
python3 "$SKILL_ROOT/scripts/result_guard.py" \
  --case /input/case.json \
  --contract /app/work/actual_output_contract.json \
  --result /app/output/result.json \
  --qa /app/output/qa.json \
  --editable /app/output/bilingual.md \
  --editable /app/output/translation.json \
  --report /app/output/result-guard.json
```

如实际 `task.md`/合同要求更多 artifact，逐一追加 `--editable` 或按合同另行验证。guard 通过只表示字段、case_id、状态和 artifact 存在性相符，不表示翻译正确。

## 状态与异常处置

- `success`：请求范围内已完整翻译，合同与 QA 无 error，语义复核已完成，残余 uncertainty 已公开。
- `partial`：已有可编辑成果但有缺段、不可读页、未解决 QA error、待确认公式/引用或预算中断。列出已完成 ID、未完成 ID、原因和接管点。
- `failed`：材料/运行条件使实质翻译无法开展；仍写 case_id、合同字段的错误/空表示、实际 sources 检查、uncertainty 和 change_records，不伪造主结果。
- `not_determinable`：材料可读但证据不足，无法判定具体问项或译法；清楚区分“原文未报告”和“Agent 无法判断”。
- `refused`：只在实际安全/权限边界要求时使用并说明原因，不把普通 OCR 或翻译困难归为拒答。

文字层缺失先尝试环境已有的合法解析/OCR 路径；公式或表格只存在于图片、原文损坏、语言混杂、参考文献无法解析时，保留可定位原图/原文、译出可信部分并把剩余项置为待确认。服务失败保留 checkpoint，不重复已确认段，不虚称重试成功。

## 完成定义

交付前逐项确认：

- [ ] 实际 case、task、材料与 output_contract 均已读取，不是按示例作答。
- [ ] 段落集合覆盖请求范围，跨页/跨栏片段可逆，未静默排除。
- [ ] 锁定术语全篇一致；候选/冲突译名未伪装为已确定。
- [ ] 数字、单位、公式、引用、否定、限定、因果/让步和指代经过检查。
- [ ] 双语逐段对齐，译法依据与 sources 可回查，无未解释保护 token。
- [ ] QA 与语义复核有区分；所有修复有 change_records；未知如实标注。
- [ ] result.json 保留 case_id 与实际合同全字段，status 和 QA 真相一致。
- [ ] 只有 synthetic 示例标注为 synthetic；不声称这些检查是官方测试或基准增益。

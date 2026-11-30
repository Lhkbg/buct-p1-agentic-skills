# 方法细则：术语、接续、保护和复核

## 1. 两段式段落模型

### 物理块（physical block）

从 PDF 文本坐标、版面分析、HTML/Markdown 结构或 OCR 得到的最小可定位块。建议 ID：`p0003-c02-b005`，表示第 3 页、第 2 栏、第 5 块；这只是顺序标识，页码必须来自实际材料而非推测。保存原文、页码、栏/块顺序、可得 bbox、提取方式和置信情况。运行页眉、页码、重复标题等也要记日志，不得无声消失。

### 逻辑段（logical segment）

供翻译和双语对齐的稳定单元，建议 ID：`s0042`。一个逻辑段可映射一个或多个物理块；`source_block_ids` 保序，`raw_fragments` 保存合并前原文。`kind` 至少区分 `title`、`heading`、`paragraph`、`figure_caption`、`table_header`、`table_cell`、`formula`、`reference`、`footnote`，可增加实际任务所需类型。

#### 可合并证据

- 前页/前栏末句在句法上明显未完，后块直接续句。
- 没有章节标题、题注、列表重启、作者信息或另一段落起始的介入证据。
- 坐标与栏目阅读顺序支持该连接。
- 行末 `-` 是排版软连字符，而不是复合词、负号或化学命名的一部分。

#### 不自动合并

分栏阅读顺序不清、扫描顺序可疑、前后有公式/图注、段落缩进重启、页码跳变或前后语义不连续。此时保留独立段，使用 `continues_from` 表达可疑接续，并写 uncertainty。不要为了得到整齐段落而猜。

## 2. 术语账生命周期

每项依次可处于：

1. `candidate`：已发现但未充分确定，QA 只提示，不强制目标译名。
2. `locked`：有任务、用户、原文或可实际读取资源的依据，全篇执行。
3. `rejected`：候选被否定，保留历史和理由，不再用于强制。

### 抽取范围

标题、摘要、关键词、章节标题、正文、图表题注、表头、结论与补充材料中的名词短语、缩略语、化学/生物实体、符号、量、方法名。对缩写同时记录展开式和材料中的定义段；记录单复数/连字符/英美拼写 aliases。不要仅用通用高频词表覆盖论文自定义含义。

### 锁定标准

- 用户或实际任务的 lock 优先。
- 论文显式定义优先于外部普通译法。
- 外部译名必须记录实际读取来源、访问语境和适用范围；未读取即为 unknown。
- 同一源术语有语境依赖时，用 `segment_ids` 限定 scope，并说明理由；若有冲突，不能靠多次 lock 掩盖。
- 不用过短、泛化子串做 lock。例如锁定 `storage modulus` 时，不要再无条件锁定 `modulus`，除非材料证明所有语境同义。

### 全篇回扫

对每个源段中的 source/alias，检查 locked target。缺失可能是漏译或同义漂移；forbidden 变体用于捕获已知错误。修改顺序为“证据 → glossary 条目 → 涉及段 → change record → QA 重跑”。每次改词列出全部命中段，特别复查标题、图注和结论。

## 3. 上下文交接与断点续译

每批输入包括：批次目标 ID 列表、各段完整 source、完整 locked glossary、前一段末尾、后一段开头、未决术语/指代列表。上下文段只供理解，不另外翻译输出。

每批响应后立即检查：

- 返回 ID 与目标 ID 完全一致，没有漏项、额外项和重复项。
- 保护 token 数量和字符不变。
- 目标段中的数字/引用/公式执行快速对照。
- 将新指代、未决词和段尾状态写入交接记录，压缩上下文也不丢 locked glossary。

checkpoint 以 segment ID 为键，而不是“第几批”。若中断，读取 source map 和已有 translation map 求差集，只继续缺失/未通过段；不要仅按时间戳或文件名猜测已完成状态。

## 4. 字面保护映射

建议工作记录：

```json
{
  "[[FORMULA:F001]]": {
    "raw": "$E=mc^2$",
    "type": "formula",
    "segment_id": "s0001",
    "locator": "page 1, block p0001-c01-b003"
  }
}
```

token 必须唯一，raw 逐字符来自实际材料。翻译后先按 ID 和 token 对账，再用映射恢复。恢复后 final `translation.json` 保留 raw 公式/引用，不保留无解释 token。若映射与回复不一致， Agent 不得凭常见公式重写 raw；定位到页/块人工确认。

### 推荐保护对象

- 行内/独立 TeX 公式、公式编号、Unicode 数学式。
- 小数、科学计数、百分比、范围、正负号、上下限和单位。
- 数字引用、LaTeX `cite/ref/eqref`、Pandoc citation、作者年份引用。
- 图表编号、基因/蛋白质命名中不可改字符、代码和文件标识。

默认不要求把源语言普通词汇保留原样；翻译对象与保护对象必须区分。

## 5. 语义回扫矩阵

| 关系 | 源文核查 | 译文核查 |
|---|---|---|
| 否定 | `not/no/without/lack/failure` 的作用域，是否双重否定 | 否定词是否作用于同一对象，未把否定转成肯定 |
| 情态/证据强度 | `may/might/suggest/indicate` 是否弱于 `demonstrate/prove` | 不把“可能/提示”强化为“证明/确定” |
| 近似 | approximately、nearly、约数、范围端点 | “约/近”不丢，端点与精度不改 |
| 限定 | only、e.g.、at least/most、all/each、respectively | “仅/例如/至少/至多/每/分别”的范围一致，例如不扩大为穷尽 |
| 因果 | cause/due to/lead to 与相关性的区别 | 不把相关写成因果，不交换原因和结果 |
| 让步/对比 | although/however/whereas/but | 转折方向保留，主从句关系不颠倒 |
| 指代 | it/this/these/that/前者/后者具体先行词 | 歧义未消解时不武断命名，记录待确认项 |

自动 markers 只是检索入口。Agent 必须复读所在句和前一句，尤其检查跨页接缝。对省略主语的中文译文，要确认代词不会被误接成另一对象。

## 6. 双语输出与证据

每个逻辑段按 source map 顺序输出：segment ID、页/章节/块定位、Source、Translation、Translation basis。表格内容若逐单元格编号，应在父段说明表 ID 和坐标。公式编号与图号在 source/target 同时可搜索。

`translation_basis` 写实际动作，例如“沿用 T003 locked term；合并 p002-b006 与 p003-b001；保留 although 和 may”，不写无法证实的“符合领域惯例”。没有依据记录时 renderer 明示未记录并需人工复核。

## 7. 变更记录与不确定性

推荐 change record：

```json
{
  "segment_ids": ["s0002", "s0018"],
  "field": "translation",
  "before": "储存模量",
  "after": "储能模量",
  "reason": "Enforce glossary term T004 after full-document QA",
  "evidence": ["qa.json: TERMINOLOGY_MISSING", "glossary.json: T004"]
}
```

若术语表本身也改动，增加 glossary before/after 和版本/依据。无修改时 `change_records=[]`，不要为“显得有过程”编造修改。

uncertainty 至少区分：未报告、OCR 不确定、术语候选、指代歧义、不可读公式/表格、语言规则未覆盖、自动报警待判断、材料互相冲突。每项给相关 segment/material locator 和人工接管建议。

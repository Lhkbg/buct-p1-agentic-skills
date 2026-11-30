# 最小编辑与语义守恒协议

本规则指导 Agent 的语言判断。`scripts/qa.py` 只做确定性的字符串、集合和合同检查，不据此宣称语义等价。

## A. 三遍法

### 第一遍：冻结事实

- 只在任务指定范围内编辑；保留段落顺序、标题层级、列表和作者信息结构。
- 标出主张句、证据句、解释句和推测句。区分“观察到什么”“说明什么”“猜测什么”。
- 数字不仅包括测量值，还包括样本量、年份、编号、区间、指数、百分比、倍数、正负号、有效数字和单位。数值写法的变化（如 `0.5` 到 `.5`）默认也不做。
- 原样冻结 `$...$`、`$$...$$`、`\(...\)`、`\[...\]`、数学环境、代码块、行内代码、`\cite`/`\ref` 等命令、方括号引文、DOI/URL、`Figure/Fig./Table` 和“图/表”指向。
- 原文自身有疑误时，不静默改成“正确答案”；保留原文并在 `human_review` 记录依据和冲突。

### 第二遍：局部编辑

修改优先级：硬错误 > 明确歧义 > 术语一致 > 搭配与语域 > 可选美化。高强度不等于大改。

允许的典型操作：主谓一致、时态、冠词、介词、单复数、拼写、标点；消除悬垂修饰；拆分无主逻辑的长句；按术语表替换变体；修正明显直译腔。

默认不允许：新增事实、数据、机制、参考文献；删去反例或限制；把推测改成结论；把实验结果改成普遍规律；替换专业术语求“多样”；改变引用编号、图表指向或公式；无依据调整有效数字和单位。

### 第三遍：全篇回扫

1. 以原文为左、润色稿为右逐句回读，而非只读润色稿。特别核查句首/句尾和从句内的限定词，避免修订主句时漏掉从句否定。
2. 搜索所有术语变体和缩写。题名、摘要、正文、图题是否按合同分别定义缩写；后文是否一致。
3. 搜索全部数字、单位、公式、引用和图表指向，结合自动报告核对次数与上下文。
4. 检查每个修改是否能由一条具体语言问题解释；若不能，回退该编辑。
5. 翻译任务做一次独立回译：保留主张客体、极性、条件、程度、因果和时间。回译只是发现风险的方法，不是等价证明。

## B. 语义守恒清单

| 类别 | 必须守恒的内容 | 高风险变化示例（均不应发生） |
|---|---|---|
| 限定强度 | 推测、可能性、置信、近似、范围、统计显著性 | `may/suggest` → `demonstrates/proves`；`约/可能` → `明确/必然` |
| 因果/相关 | 相关、预测、伴随、因果及证据等级 | `is associated with` → `causes`；`相关` → `导致` |
| 否定范围 | 否定词、否定对象、双重否定、例外 | `not all A are B` → `all A are not B`；`并非仅影响 X` → `仅不影响 X` |
| 条件 | 条件、前提、适用范围、约束从句 | `under dry conditions` → 无条件结论；`若…才…` → `若…即…` |
| 量词 | 全称、存在、数量、频率、上下限 | `some/most` → `all`；`至少` → `恰好`；`偶尔` → `经常` |
| 比较与方向 | 增减、优劣、比较对象与基线 | `higher than control` → `higher than baseline`；`降低` → `改变` |
| 时空范围 | 人群、材料、实验条件、时间与外推边界 | `in this cohort` → `in patients`；`本体系` → `所有体系` |

允许等价语言重组，但不能只凭关键词相同就判等价。脚本若发现词表变化，Agent 应回到原句检查；最稳妥的最小编辑通常是保留原限定结构。

## C. 逐句/逐块台账规范

每条记录：

```json
{
  "id": "C0001",
  "section": "Abstract",
  "sentence_id": "S0001",
  "kind": "sentence",
  "original": "The result suggest ...",
  "revised": "The results suggest ...",
  "types": ["grammar"],
  "reason": "修正主谓一致；保留 suggest 所表达的不确定性。",
  "sources": [{"source_id": "src1", "locator": "Abstract, sentence 1"}],
  "semantic_review": {
    "readback": "主语、主张、限定词、条件、量词和数字均保持不变。",
    "back_translation": null,
    "status": "pass"
  }
}
```

`types` 只能从下列值选择，并可多选：`grammar, syntax, spelling, punctuation, word_choice, collocation, concision, clarity, academic_tone, audience_fit, terminology, abbreviation, translation, structure, formatting, protected_token_restoration, none`。`protected_token_restoration` 只用于恢复被前次润色误改的 token；当前任务原始事实没有依据时仍须人工确认。

- 原句未变：`types=["none"]`，理由写保留原因，`semantic_review.status="pass"`。
- 原句有变：不得包含 `none`；理由必须对应具体修改，不能只写“提升学术性”。
- 一句拆成多句时，`kind="sentence_group"`，`original` 是原句，`revised` 是连续的新句组。多句合并同理。每条仍须能原样定位。
- 标题、独立公式、代码等以 `kind="heading"|"display_block"` 记录，不因“不算句子”而漏出台账。
- `sources` 至少指向实际原文。新增语言知识不是事实来源；不要把模型自身列为科研事实来源。
- 回读发现无法判断时 `semantic_review.status="review_required"`，并把问题同步到 `human_review`，不能标 `pass`。

## D. 术语与缩写

`terminology.json` 的结构见模板。`source` 是源文术语或概念写法，`approved` 是目标文唯一规范写法，`variants` 是需要回扫的已见变体，不是任意近义词。若用户表内同一源词对应多个规范译法，保留冲突、暂停自动统一并请求人工选择。

同一概念在全篇保持译名、大小写、连字符和符号一致。不要机械替换位于引文、公式、代码或专有名称内部的字符串；自动脚本的词界匹配有误报可能，最终以人工上下文判断为准。

缩写记录 `abbr`、`full_form`、`first_occurrence`、`scope`、`status`。首次出现位置按章节/句段定位；摘要与正文是否各自展开依目标期刊或任务要求。未知全称写 `null` 并标 `review_required`，不能编造。

## E. 重复运行防漂移

将首轮原文哈希、首轮润色稿、术语表和语义锚点一起作为后续基线。第二轮从“是否还有具体语言错误”开始，而不是“还能怎样说得更好”。没有新错误时全文逐字不变；有新错误时只编辑对应句，并对上一版与本轮再做一次限定词、数字、引用和术语集合核验。不要在不同轮次中轮换 `therefore/moreover/furthermore` 或专业术语来制造变化。

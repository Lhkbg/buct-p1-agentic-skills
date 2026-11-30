# Structured reading notes

- case_id: `synthetic-structured-notes-001`
- status: `success`
- deterministic QA: `pass` (0 errors, 0 warnings)
- Semantic accuracy still requires reading the cited source; deterministic QA is not scientific endorsement.

## Paper

- title: SYNTHETIC: MX-1 and seed germination
- citation: Fictional interface material; no external scientific source.

## Paper card

### problem

- **card-problem** — 研究问题是虚构添加剂 MX-1 是否改变黑暗条件下的种子萌发。
  - type=`source_fact`; strength=`asserted`; key=`True`
  - evidence: source=src-synthetic; section=1 Introduction; paragraph=p001; page=1; anchor=a-intro-question
    > We ask whether the fictional additive MX-1 changes seed germination in darkness.

### data

- **card-data** — 每组使用 30 粒种子，两批均设无添加剂对照。
  - type=`source_fact`; strength=`asserted`; key=`True`
  - evidence: source=src-synthetic; section=2 Methods; paragraph=p001; page=1; anchor=a-methods-design
    > We used 30 seeds per group
  - evidence: source=src-synthetic; section=2 Methods; paragraph=p001; page=1; anchor=a-methods-design
    > Both batches included a no-additive control.

### methods_conditions

- **card-method** — 条件为 20 °C、48 h；批次 A 使用新鲜 MX-1，批次 B 使用陈化 30 天的 MX-1。
  - type=`source_fact`; strength=`asserted`; key=`True`
  - evidence: source=src-synthetic; section=2 Methods; paragraph=p001; page=1; anchor=a-methods-design
    > at 20 °C for 48 h. Batch A used fresh MX-1; batch B used MX-1 aged for 30 days.

### results

- **card-result-a** — 批次 A 中，新鲜 MX-1 组萌发率为 80%，无添加剂组为 50%。
  - type=`source_fact`; strength=`asserted`; key=`True`
  - evidence: source=src-synthetic; section=3 Results; paragraph=p001; page=2; anchor=a-results-batch-a
    > In batch A, germination was 80% with fresh MX-1 and 50% without it.
- **card-result-b** — 批次 B 中，陈化 MX-1 组与无添加剂组的萌发率均为 50%。
  - type=`source_fact`; strength=`asserted`; key=`True`
  - evidence: source=src-synthetic; section=3 Results; paragraph=p002; page=2; anchor=a-results-batch-b
    > In batch B, germination was 50% with aged MX-1 and 50% without it.

### conclusions

- **card-author-conclusion** — 作者仅提示：在添加剂新鲜时，MX-1 可能促进萌发。
  - type=`author_interpretation`; strength=`hedged`; key=`True`
  - evidence: source=src-synthetic; section=3 Results; paragraph=p003; page=2; anchor=a-results-author
    > The authors suggest that MX-1 may promote germination when the additive is fresh.

### limitations

- **card-limitation-not-reported** — 所给三节材料未报告长期成活率，也没有作者局限段落。
  - type=`not_reported`; strength=`not_applicable`; key=`True`
  - search_scope: ['1 Introduction', '2 Methods', '3 Results', '所给材料全部段落；无补充材料']

## Section-aligned argument flow

### 1. 1 Introduction

source_id=`src-synthetic`; coverage=`covered`

#### Purpose

- **sec-intro-purpose** — 本节提出研究问题，并把问题范围限定在黑暗条件。
  - type=`source_fact`; strength=`asserted`; key=`True`
  - evidence: source=src-synthetic; section=1 Introduction; paragraph=p001; page=1; anchor=a-intro-question
    > changes seed germination in darkness

#### Key notes

- **sec-intro-question** — 材料称此条件下的效应尚未得到确认，不能把后文有限结果写成普遍定论。
  - type=`source_fact`; strength=`hedged`; key=`True`
  - evidence: source=src-synthetic; section=1 Introduction; paragraph=p001; page=1; anchor=a-intro-question
    > Its effect under this condition has not been established.

### 2. 2 Methods

source_id=`src-synthetic`; coverage=`covered`

#### Purpose

- **sec-methods-purpose** — 本节给出对照、样本量、环境条件和两个试剂龄期批次。
  - type=`source_fact`; strength=`asserted`; key=`True`
  - evidence: source=src-synthetic; section=2 Methods; paragraph=p001; page=1; anchor=a-methods-design
    > We used 30 seeds per group at 20 °C for 48 h.
  - evidence: source=src-synthetic; section=2 Methods; paragraph=p001; page=1; anchor=a-methods-design
    > Both batches included a no-additive control.

#### Key notes

- **sec-methods-design** — 新鲜与陈化是跨批次变化，并非同一批次内的独立龄期对照。
  - type=`reader_inference`; strength=`asserted`; key=`True`
  - evidence: source=src-synthetic; section=2 Methods; paragraph=p001; page=1; anchor=a-methods-design
    > Batch A used fresh MX-1; batch B used MX-1 aged for 30 days.

### 3. 3 Results

source_id=`src-synthetic`; coverage=`covered`

#### Purpose

- **sec-results-purpose** — 本节先并列两批结果，随后只针对新鲜添加剂给出限定解释。
  - type=`reader_inference`; strength=`asserted`; key=`True`
  - evidence: source=src-synthetic; section=3 Results; paragraph=p001; page=2; anchor=a-results-batch-a
    > In batch A
  - evidence: source=src-synthetic; section=3 Results; paragraph=p002; page=2; anchor=a-results-batch-b
    > In batch B
  - evidence: source=src-synthetic; section=3 Results; paragraph=p003; page=2; anchor=a-results-author
    > when the additive is fresh

#### Key notes

- **sec-results-a** — 批次 A 的处理组报告值比其对照高 30 个百分点。
  - type=`reader_inference`; strength=`asserted`; key=`True`
  - evidence: source=src-synthetic; section=3 Results; paragraph=p001; page=2; anchor=a-results-batch-a
    > 80% with fresh MX-1 and 50% without it
- **sec-results-b** — 批次 B 两组报告值相同。
  - type=`source_fact`; strength=`asserted`; key=`True`
  - evidence: source=src-synthetic; section=3 Results; paragraph=p002; page=2; anchor=a-results-batch-b
    > germination was 50% with aged MX-1 and 50% without it
- **sec-results-author** — 作者解释使用 suggest 与 may，并明确限于新鲜添加剂。
  - type=`author_interpretation`; strength=`hedged`; key=`True`
  - evidence: source=src-synthetic; section=3 Results; paragraph=p003; page=2; anchor=a-results-author
    > suggest that MX-1 may promote germination when the additive is fresh
- **sec-reader-age** — 两批差异可能与试剂龄期有关，但批次和龄期不可分离，机制仍未确定。
  - type=`reader_inference`; strength=`speculative`; key=`True`
  - evidence: source=src-synthetic; section=2 Methods; paragraph=p001; page=1; anchor=a-methods-design
    > Batch A used fresh MX-1; batch B used MX-1 aged for 30 days.
  - evidence: source=src-synthetic; section=3 Results; paragraph=p001; page=2; anchor=a-results-batch-a
    > 80% with fresh MX-1 and 50% without it
  - evidence: source=src-synthetic; section=3 Results; paragraph=p002; page=2; anchor=a-results-batch-b
    > 50% with aged MX-1 and 50% without it

## Task-specific results

### answer-general-effect — Does MX-1 generally promote germination?

status=`success`

- **task-general-effect** — 不能据所给材料概括为普遍促进：作者只对新鲜添加剂提出可能促进，陈化批次两组均为 50%。
  - type=`reader_inference`; strength=`hedged`; key=`True`
  - evidence: source=src-synthetic; section=3 Results; paragraph=p003; page=2; anchor=a-results-author
    > may promote germination when the additive is fresh
  - evidence: source=src-synthetic; section=3 Results; paragraph=p002; page=2; anchor=a-results-batch-b
    > In batch B, germination was 50% with aged MX-1 and 50% without it.

## Searchable knowledge points

- **kp-batch-a** — 批次 A 中新鲜 MX-1 组为 80%，对照为 50%。
  - type=`source_fact`; strength=`asserted`; key=`True`
  - canonical_name: MX-1与萌发（新鲜，批次A）; aliases: ['fresh MX-1 batch A']; tags: ['result', 'condition-scoped']
  - conflict_group: `conflict-batch`
  - evidence: source=src-synthetic; section=3 Results; paragraph=p001; page=2; anchor=a-results-batch-a
    > In batch A, germination was 80% with fresh MX-1 and 50% without it.

- **kp-batch-b** — 批次 B 中陈化 MX-1 组与对照均为 50%。
  - type=`source_fact`; strength=`asserted`; key=`True`
  - canonical_name: MX-1与萌发（陈化，批次B）; aliases: ['aged MX-1 batch B']; tags: ['result', 'condition-scoped']
  - conflict_group: `conflict-batch`
  - evidence: source=src-synthetic; section=3 Results; paragraph=p002; page=2; anchor=a-results-batch-b
    > In batch B, germination was 50% with aged MX-1 and 50% without it.

- **kp-author-interpretation** — 作者提示新鲜 MX-1 可能促进萌发，而不是断言普遍效应。
  - type=`author_interpretation`; strength=`hedged`; key=`True`
  - canonical_name: 作者对新鲜MX-1的限定解释; aliases: ['author fresh-additive interpretation']; tags: ['interpretation', 'hedged']
  - evidence: source=src-synthetic; section=3 Results; paragraph=p003; page=2; anchor=a-results-author
    > The authors suggest that MX-1 may promote germination when the additive is fresh.

## Preserved conflicts

- **conflict-batch** (`unresolved`): 两批结果的数值关系不同；批次与试剂龄期同时变化，材料不能确定这是实质冲突还是条件效应，故双方均保留。
  - members: ['kp-batch-a', 'kp-batch-b']

## Uncertainty / not reported

- **u-long-term** (not_reported): 长期成活率未在所给材料中报告；这不等于长期没有影响。 Related: ['card-limitation-not-reported']. Action: 若任务需要长期效应，应取得后续实验或真实补充材料。
- **u-conflict-batch** (conflict): 无法由所给文本分离批次效应与试剂龄期效应。 Related: ['conflict-batch']. Action: 查看同批龄期对照或额外实验，不删除任一批次结果。
- **u-synthetic-scope** (scope): 这是虚构接口示例，不确定性和数值均不构成真实科学证据。 Related: []. Action: 真实运行时完全依据实际输入材料重建语义层。

## Change records

- **change-hedging** target=card-author-conclusion; before='MX-1 promotes germination.'; after='作者仅提示：在添加剂新鲜时，MX-1 可能促进萌发。'; reason=SYNTHETIC 修订示意：根据原文恢复 suggest/may 和 fresh 条件，不表示真实项目历史。

## Sources

- `src-synthetic`: materials/synthetic-paper.txt; sha256=`a14c90d11b8bf3889e95a262a12dee0d0149867e2d011601004d1e1ec674c500`

## Deterministic findings

No deterministic findings.

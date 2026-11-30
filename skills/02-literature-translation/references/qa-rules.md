# 确定性 QA 口径

## 1. 总体规则

- 比较单位为 source map 中的同一 `segment_id`，纯 Python 标准库、无随机步骤、同输入得到同输出。
- 字面类检查以 multiset 对照，能发现缺失、增加和重复次数变化；不会因对象键序改变而改变。
- 数字/单位检查先遮蔽已识别公式、引用和 protected token，避免同一公式内数字被重复解释；公式和引用仍由专门规则核验。
- 数字比较移除千位逗号并统一 Unicode 负号 `−` 为 `-`；公式忽略排版空白并做 NFKC；单位比较统一 `µ`/`μ`。其他变化不会自动放行。
- 术语与语言关系是词汇报警，不能证明译义。
- QA exit `0` = 无 error；`1` = 有 error，或 `--strict` 时有 warning；`2` = JSON/输入结构不可读。Markdown 报告只是 qa.json 的可读视图。

## 2. 检查码

| 检查码 | 级别 | 触发 |
|---|---|---|
| `STRUCTURE_ERROR` | error | segment 行不是对象、id 无效或指定文本字段不是字符串 |
| `EMPTY_SOURCE` / `EMPTY_TRANSLATION` | error | 空源文/空译文 |
| `DUPLICATE_SOURCE_ID` / `DUPLICATE_TRANSLATION_ID` | error | 同一 ID 出现多次 |
| `MISSING_SEGMENT` / `EXTRA_SEGMENT` | error | 源侧无对应译文/译文无对应源段 |
| `SOURCE_MISMATCH` | error | translation 行可选 source 副本与 source map 不一致 |
| `DUPLICATE_TRANSLATION` | error | 至少 40 个规范化字符的同一译文对应不同源文；捕获复制错段，短重复图注不以此规则误杀 |
| `CROSS_PAGE_PROVENANCE_MISSING` | warning | page_end > page_start 但少于两个 source_block_ids |
| `CROSS_PAGE_FRAGMENTS_MISSING` | warning | 跨页但缺少至少两个 raw_fragments |
| `CONTINUATION_TARGET_MISSING` | error | continues_from 指向不存在 ID |
| `GLOSSARY_STRUCTURE_ERROR` / `GLOSSARY_CONFLICT` | error | 词表结构/状态无效，或同源词有冲突 lock |
| `TERMINOLOGY_MISSING` | error | scoped locked 源词/alias 出现，但锁定 target 未出现 |
| `TERMINOLOGY_FORBIDDEN` | error | 锁定源词语境内出现 forbidden target |
| `UNLOCKED_TERM_PRESENT` | info | candidate 源词出现；提示依然需要审阅，不当作确定译法 |
| `PROTECTED_TOKEN_MISMATCH` | error | FORMULA/CITATION/NUMBER/UNIT/KEEP token multiset 不同 |
| `FORMULA_MISMATCH` | error | display/inline TeX、equation/align 等环境或 FORMULA token 不同 |
| `CITATION_MISMATCH` | error | 数字方括号引用、LaTeX cite/ref/eqref、Pandoc 或所识别作者年份引用不同 |
| `NUMBER_MISMATCH` | error | 遮蔽公式/引用/token 后的数字 multiset 不同 |
| `UNIT_MISMATCH` | error | 遮蔽后“数字+已配置单位” multiset 不同 |
| `NEGATION_MISSING` | error | 源侧否定 marker 出现，目标侧无任何已配置否定 marker |
| `NEGATION_EXTRA` | warning | 目标否定 marker 无已配置源侧对应；重点复核极性，可能误报 |
| `QUALIFIER_MISSING` | error | 情态、近似、范围、限定等源侧 marker 无目标 marker |
| `RELATION_MISSING` | error | 因果、让步/对比等源侧 marker 无目标 marker |
| `SEMANTIC_RULES_NOT_RUN` | info | glossary 与 rules 的 language_pair 不同，未套用词汇规则 |
| `INPUT_ERROR` | error | JSON 文件/解码/根结构无法读取，exit 2 |

检查码要连同 segment ID 和 details 处理，不能只看总计数。修复后必须重跑；旧 qa.json 不是新译文的证明。

## 3. Renderer 与 result guard

`render_bilingual.py` 遇到缺失/额外/重复 ID、空文本时 exit 2 且不产生主文件。它按 source map 排列 Source/Translation，附 source-map 规范化 JSON 的 SHA-256 作为内部一致性线索；该哈希不是原 PDF 的文件哈希。

`result_guard.py`：

- 强制通用 `case_id,status,sources,uncertainty,change_records` 与实际合同字段。
- 检查 `result.case_id == case.case_id`，必填字段不为 null，状态枚举有效。
- qa 为 fail/input_error 时禁止 result 为 success/completed/complete。
- 检查每个 `--editable` 路径确实存在且非空；不检查文件内容的科学正确性。
- exit 0 通过，1 验证失败，2 输入不可读。

## 4. 自动检查覆盖不到的内容

- 错误但同样的公式/数字、错误页码本身、OCR 将字符识别错、源 map 原本漏段。
- 指代先行词错误、否定作用域改变但仍有否定词、逻辑主从关系交换。
- 仅术语 target 出现但语义不通、术语 scope 错配、未抽取术语漂移。
- 未列入 unit 列表的单位、非 TeX/未被 token 化的图片公式、特殊引用格式。
- 意译导致的合法数字/单位格式改变。默认流程要求原样保留；若任务允许改变，应改造规则并做独立人工核验，不要忽略 finding。
- 非 en-zh 语言对、中文报警词的一词多义、无 lexical marker 的隐含限定或因果。

因此 QA pass 只能写“已配置检查通过”，不能写“翻译无误”“科学证据正确”“官方测试通过”或“优于基础 Agent”。

## 5. 最小故障测试

`examples/synthetic` 提供正常路径；`review/tests/test_translation_workflow.py` 在同一 synthetic 数据上做受控 mutation，覆盖术语漂移/forbidden、数字变更、公式/引用丢失、缺段、重复 ID、译文复制重段、单位/否定/限定/关系丢失、protected token 丢失、坏 JSON、renderer 拒绝错位以及 result guard 的合同/身份/状态错误。那些结果是开发验证，不是官方固定案例评测。

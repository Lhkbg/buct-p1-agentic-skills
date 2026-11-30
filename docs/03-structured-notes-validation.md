# 实测验证记录

验证日期：2026-11-30。仅验证本提交脚本和**显式 synthetic** 输入/受控故障注入。未运行组织方三个固定案例、官方 DeepSeek Harness、白板、真实 PDF/OCR、基础 Agent 或三次重复对照；不声称官方测试通过或产生质量/效率增益。实测时 `/input/case.json` 不存在，因此用 `/tmp` 的同接口目录映射，没有伪造官方输入。

原始最终测试输出见 `review/test-results.txt`，Skill 检查见 `review/check-skill.txt`，资源审计见 `review/resource-audit.txt`；测试代码在 `review/tests/test_notes_workflow.py`，全部故障文件只在 `/tmp` 运行并清理。

## 1. `check_skill.py` 与静态合同检查

实际执行（`ROOT` 为本题 `03-structured-notes` 目录）：

```bash
python3 /tmp/brain-skills/skill-creator/scripts/check_skill.py \
  "$ROOT/submission" --name structured-literature-notes
```

真实输出，退出码 0：

```text
OK: 18 files, 143773 bytes
```

另用 Python AST 与静态审计实际检查：SKILL.md frontmatter 仅 `name/description`；所有文件 UTF-8；Python 可解析；无 symlink、缓存、个人用户绝对路径或常见私钥/API key 形式；GITHUB_URL.txt 第一行精确为 `PENDING_USER_PUBLIC_GITHUB_URL`。

按本题更严格的资源约束（不是 checker 自身的较宽松上限）审计 submission：

- **18 个文件，143,773 bytes**；最大单文件 **54,157 bytes**；
- 满足 ≤50 文件、总量 ≤2 MiB、单文件 ≤500 KiB；
- 检查器与自审均为 exit 0。

## 2. synthetic 正常路径实测

实际运行了 USAGE 中的等价命令：把 `case.json/task.md/output_contract.json/materials/synthetic-paper.txt` 复制到 `/tmp/structured-notes-manual.2UeJR2/input`，依次执行：

```bash
python3 "$ROOT/submission/scripts/notes_pipeline.py" init \
  --input "$RUN/input" --work "$RUN/work" --output "$RUN/output"
# 将 synthetic 的语义工作稿复制到 work/evidence.json 与 work/notes.json
python3 "$ROOT/submission/scripts/notes_pipeline.py" finalize \
  --input "$RUN/input" --work "$RUN/work" --output "$RUN/output"
python3 "$ROOT/submission/scripts/notes_pipeline.py" check-result \
  --input "$RUN/input" --output "$RUN/output"
```

真实结果：三步均 exit 0。

```text
initialized partial scaffold: 1 material(s), case_id='synthetic-structured-notes-001'
finalize pass: 0 errors, 0 warnings
check-result pass: 0 errors, 0 warnings
result: status=success, fields=12, conflicts=1, uncertainty=3
```

持久化在 `submission/examples/synthetic/expected/` 的五份输出与本次运行一致。实际观察：

- 真实读取 task 并记录其 hash，1 个实际 material 及 sha256、原合同快照进入 run context；result 保留 `synthetic-structured-notes-001` 和合同全部 12 个字段，包括自定义 `scope_note`。
- Markdown 按 Introduction → Methods → Results 排列，六字段齐全；关键笔记展开 source/section/paragraph/page/anchor/quote。
- `kp-batch-a` 与 `kp-batch-b` 均保留证据，共同进入 `conflict-batch=unresolved`；没有用“去重”删除一方。
- 作者结论是 `author_interpretation + hedged`；龄期机制是 `reader_inference + speculative`；30 个百分点差值也标为 reader inference。
- 长期成活率是 `not_reported + not_applicable`，evidence 为空、search_scope 非空，并有对应 uncertainty。
- sources、3 条 uncertainty、1 条 synthetic change record 均保留；可编辑 notes.md/notes.json 与 result.json 同时生成。

这些只证明接口和已编码规则。synthetic 数值不是科学证据，也不是正式案例答案。

## 3. 正常/失败测试套件

最终实际命令：

```bash
set -o pipefail
TIMEFORMAT='ELAPSED=%R s'
time python3 "$ROOT/review/tests/test_notes_workflow.py" 2>&1 \
  | tee "$ROOT/review/test-results.txt"
```

真实结果：**Ran 23 tests in 9.916s，OK，总命令 exit 0；shell 计时 10.085s**。预期失败测试是断言 CLI 返回 1/2 和具体 finding；总测试通过不表示被注入的错误被接受。

| 测试 | 实际场景与被断言行为 |
|---|---|
| 01 | 正常 init/finalize/guard 全 exit 0；task/material hash、case、12 合同字段、状态、sources、uncertainty、changes 与四类断言均核实 |
| 02 | 两个独立 output 中 notes.md/json、result、validation 字节完全一致，证明确定性打包 |
| 03 | 编造短引：finalize exit 1，检出 `INVALID_QUOTE`；success 降 partial，仍生成可编辑笔记 |
| 04 | 不存在的 anchor 加删除页/段定位：检出 `UNKNOWN_ANCHOR` 与 `MISSING_FINE_LOCATOR` |
| 05 | 删除 paper_card.data：检出 `MISSING_CARD_FIELD`，result=partial 且 notes.md 仍存在 |
| 06 | 在 result 删除 scope_note 后独立 guard exit 1，检出 `MISSING_CONTRACT_FIELD` |
| 07 | scope_note 置空：检出 `EMPTY_CONTRACT_FIELD`，状态 partial |
| 08 | 正常冲突记录双向回链，双方 source_id 证据与 conflict uncertainty 都存在 |
| 09 | 把冲突成员改为不存在 KP：检出 `CONFLICT_MEMBER_MISSING` 和 `CONFLICT_SET_MISMATCH` |
| 10 | 删除 conflicts 但保留 KP conflict_group：检出 `UNDECLARED_CONFLICT`，不能静默消冲突 |
| 11 | 两个 KP statement 相同：检出 `DUPLICATE_STATEMENT` |
| 12 | 跨非冲突 KP 复制别名：检出 `DUPLICATE_ALIAS` |
| 13 | 正常 not_reported 无 evidence、有范围与 uncertainty，strength=not_applicable |
| 14 | 给 not_reported 偷加“事实证据”：检出 `UNREPORTED_WITH_EVIDENCE` |
| 15 | 删除检索范围及对应 uncertainty：检出 `MISSING_SEARCH_SCOPE`、`MISSING_NOT_REPORTED_UNCERTAINTY` |
| 16 | 反转章节并把 Introduction 证据指向 Results：检出 `SECTION_COVERAGE_MISMATCH`、`SECTION_ANCHOR_MISMATCH` |
| 17 | 清空关键问题笔记 evidence：检出 `MISSING_EVIDENCE` |
| 18 | 伪造 source hash 以及 init 后修改 material：分别检出 `SOURCE_HASH_MISMATCH`、`MATERIALS_CHANGED` |
| 19 | notes.json 写成坏 JSON：CLI exit 2、stderr 为 input error，不沿用 pass 报告 |
| 20 | 对已有 checkpoint 重复 init：exit 2，拒绝覆盖 |
| 21 | contract_values 试图覆盖 status：检出 `RESERVED_CONTRACT_OVERRIDE` |
| 22 | 非法 epistemic type 与实质 note 的 not_applicable：检出 `INVALID_NOTE_TYPE`、`SUBSTANTIVE_NOT_APPLICABLE` |
| 23 | 删除 unresolved 冲突的 uncertainty：检出 `MISSING_CONFLICT_UNCERTAINTY` |

开发中正常路径曾暴露 `contract_values` 在证据展开时未传入 result 的真实缺陷，已修复并重跑全部测试；测试中的冲突记录预期也曾拆分为独立用例。上表仅列最终通过的实测版本，不把中间失败隐去当作功能。

## 4. 可复核路径

- Skill 与必要资源：`submission/`
- Synthetic 输入/工作稿：`submission/examples/synthetic/`
- 同版本示意输出：`submission/examples/synthetic/expected/`
- 测试：`review/tests/test_notes_workflow.py`
- 原始输出：`review/test-results.txt`、`review/check-skill.txt`、`review/resource-audit.txt`

## 5. 局限与阻塞项（不得扩写为成功）

1. 正式 `/input/case.json` 当前不存在；没有实际官方三案例或真实论文运行结果。仅在临时目录验证了同 CLI 路径映射。
2. 未测试扫描 PDF、加密文件、双栏错序、图中公式、超长文或非英文真实论文。这些由 Agent/平台工具处理，当前脚本只验证登记的提取证据。
3. `INVALID_QUOTE` 通过不保证 PDF 抽取与原页视觉一致，更不保证笔记正确；重复/冲突脚本只能检查已登记结构和候选重复，语义漏检仍需人工/Agent 阅读。
4. 合同检查支持已列常见形式，不是完整 JSON Schema 引擎；复杂正式合同可能需要在其允许位置额外填充和人工核查。
5. 没有同论文、同预算、同解析器的基础 Agent 对照，不能声称质量增益、效率提升、官方分数或排名。
6. 用户未提供公开作品 URL，且本任务禁止创建/提交公开仓库，因此 `GITHUB_URL.txt` 保持 PENDING；未核验公开可访问性，不预期该项附加分。

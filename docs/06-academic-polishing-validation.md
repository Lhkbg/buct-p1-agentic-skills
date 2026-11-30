# 实测验证记录与边界

验证日期：2026-11-30。测试全部为本实现自行构造的合成单元/回归测试，测试代码位于 `review/tests/run_tests.py`，运行临时目录为 `/tmp/academic-polishing-tests-*`，结束后自动删除。**没有运行组织方固定案例、官方 DeepSeek Harness、基础 Agent 对照或人工盲评，也没有计算或声称质量增益。**

## 1. 资源包检查

从交付根目录执行：

```bash
python submission/scripts/check_skill.py
```

真实输出：

```json
{"status": "pass", "files": 24, "bytes": 79241, "limits": {"files": 50, "total_bytes": 2097152, "file_bytes": 512000}}
```

覆盖：UTF-8 和 JSON/Python 语法；YAML frontmatter 只有 `name/description`；必需文件；24 个文件低于 50；总字节数 79241，低于 2 MiB；单文件低于 500 KiB；无 symlink、缓存/VCS 目录、常见 secret 和个人/工作区绝对路径；`GITHUB_URL.txt` 为规定的待填值；合成示例标记完整。

## 2. 合成正常与失败回归

执行：

```bash
python review/tests/run_tests.py
```

进程退出码为 0，真实摘要为 `status=pass, tests=20`。其中“测试通过”对负例表示**预期错误被检出并且 QA 退出码为 1**，不是这些篡改文本通过质量验收。

| # | 合成测试 | 真实结果 |
|---|---|---|
| 1 | Skill 资源合同 | 通过；见上方 24 文件/77475 字节 |
| 2 | 正常微型润色 | QA pass；3 条逐句记录、1 条实际修改、0 error；生成 diff 与报告 |
| 3 | `may → will` 限定强度漂移 | 检出 `SEMANTIC_MARKER_CHANGED`；负例按预期失败 |
| 4 | `is associated with → causes` 相关变因果 | 检出 `SEMANTIC_MARKER_CHANGED`；负例按预期失败 |
| 5 | `does not improve all → improves no` 否定范围漂移 | 检出语义标记变化；负例按预期失败 |
| 6 | 删除 `under dry conditions` 条件 | 检出语义标记变化；负例按预期失败 |
| 7 | `all → some` 量词漂移 | 检出语义标记变化；负例按预期失败 |
| 8 | `12.5% → 15.0%` 数字改变 | 检出 `PROTECTED_TOKEN_CHANGED:number_unit` |
| 9 | `[1] → [2]` 引用改变 | 检出 `PROTECTED_TOKEN_CHANGED:citation`，同时数字保护报警 |
| 10 | `Figure 1 → Figure 2` 图表指向改变 | 检出 `PROTECTED_TOKEN_CHANGED:figure_table`，同时数字保护报警 |
| 11 | 规范术语改为禁用变体 | 同时检出 `TERM_VARIANT_PRESENT` 与 `TERM_APPROVED_MISSING` |
| 12 | `$E=mc^2$ → $E=mc^3$` 公式改变 | 检出 `PROTECTED_TOKEN_CHANGED:formula` |
| 13 | 空修改清单 | 检出 `CHANGES_EMPTY`、`SOURCE_LEDGER_INCOMPLETE` 等；无修改需求时仍要求 no-op 台账 |
| 14 | `result.sources` 缺失 | 检出 `RESULT_FIELDS_MISSING` 等合同错误 |
| 15 | 修改记录引用未登记的 `source_id` | 检出 `RECORD_SOURCE_UNKNOWN`，防止来源链接悬空 |
| 16 | `result.json` 顶层为数组而非对象 | 检出 `RESULT_NOT_OBJECT`，正常生成失败报告而非未处理异常 |
| 17 | 原稿不是合法 UTF-8 | 退出码 2，输出 `INPUT ERROR`，不生成通过报告 |
| 18 | 长文：900 句、超过 40000 字符 | QA pass；900 条顺序完整记录，0 error；这是脚本规模测试，不是长文模型润色质量测试 |
| 19 | 将首轮润色稿再次作为输入，全文无新错误而逐字复制 | QA pass；3 条 no-op，source 与 polished SHA-256 相同 |
| 20 | 同一输入重复运行 QA | 两次退出码均为 0，`qa-report.json` 字节一致；SHA-256 `2721c0e784cad8df8798246ee6a1f672858f68121962c580b7e3e48cdffabaf5` |

另外，直接对 `submission/examples/synthetic/` 的输入/示意输出运行 `qa.py`，真实输出为：

```json
{"status": "pass", "records": 3, "changed": 1, "errors": 0, "warnings": 0}
```

示例目录中的 `polishing.diff` 与 `qa-report.json` 是该次真实合成运行生成的文件。它们是接口示例，不是正式案例输出。

## 3. 脚本实际检查什么

- 以 `difflib.unified_diff` 生成原改差异；记录源/改后文本 SHA-256、字符数、修改/未修改条数。
- 以原样字符串和顺序游标检查每条原改文是否能在对应文本定位；记录间和末尾只允许空白，防止漏段、额外正文和无台账修改。
- 以多重集合比较代码、数学公式、引用/LaTeX 引用命令/DOI/URL、图表指向、数字与单位；不能靠新增一个同值 token 抵消另一个被删 token。
- 对限定强度、因果/相关、否定、条件、量词做词汇级变化报告；默认 `strict` 会使其失败，提醒 Agent 回读而不是自动断言语义错误类型。
- 回扫术语批准写法、禁用变体、同语言规范词出现次数下降和术语/缩写冲突。
- 核对 `case_id`、完整 `output_contract` 深相等副本、合同声明的顶层字段和文件、主产物实际存在、状态、来源、不确定性、材料缺口、人工确认、台账计数及 QA 字段；逐条检查修改台账的来源 ID/定位是否有效且已登记。
- `complete` 状态若伴随任何 QA 错误，会再报状态不一致；无错误但未在结果中记录自动检查 `pass` 也会失败。

## 4. 不能据此推出的结论与已知局限

1. **语义判断不能自动化为词表。** 同义改写、隐含否定、复杂从句、零形回指和跨句条件可能误报或漏报；回译仍须 Agent 阅读。词表严格模式会有意把某些等价变化变成待处理警报。
2. **字面保护不是排版等价。** 合法单位换算、作者—年份引文复杂形式、公式语义等价改写也可能被拦截或漏识别；当前设计默认不允许这些变化。Markdown/LaTeX 深层语法并未完整解析。
3. **术语没有领域词形还原。** 英文复数/格变化、日文/中文分词、引文和代码中的同名子串需要人工复核。缩写首次出现的正确性主要由 Agent 台账和回读负责，脚本只可靠检查冲突等机械项。
4. **长文测试只证明脚本可处理规模。** 900 句均是确定性的 no-op 数据，没有验证模型跨章节术语治理、预算耗尽、PDF/OCR 或 Office 渲染。
5. **重复测试只证明防漂移流程的机械验收和 QA 确定性。** 它不等于 DeepSeek 或其他模型多次生成必然逐字一致；实际重复运行仍须按 Skill 规则保存并比较模型产物。
6. **未做官方/对照测试。** 没有固定案例访问结果，没有基础 Agent/通用工具/人工润色对照，没有证明语法质量、效率、得分或统计显著提升。
7. **公开仓库未配置。** 按要求未创建或公开仓库，`GITHUB_URL.txt` 保持 `PENDING_USER_PUBLIC_GITHUB_URL`，需用户提供真实公开地址后才能替换。

## 5. 失败处置验证边界

已实际验证 QA 负例退出码 1、正常例退出码 0、报告与 diff 落盘；缺失/不可读 UTF-8 或 JSON 由脚本路径返回输入错误码 2。正式平台的 64 次请求、900 秒预算、服务暂停和固定材料行为未在本环境复现，不能声称端到端官方运行通过。

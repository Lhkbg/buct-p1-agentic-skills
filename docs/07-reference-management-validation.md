# 实测验证报告

时间：2026-11-30T09:32:10Z；环境：远程 Linux，Python 3.12.4。以下均为本提交内的**合成测试**，不是组织方 3 个固定案例、官方 Harness、官方评分或基础 Agent 对照。未获得正式 case，因此不声称官方测试通过率、质量增益或分数。

## 1. Skill 静态检查

实际执行：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 submission/scripts/check_skill.py --root submission
```

最终真实输出：

```json
{"status": "pass", "files": 15, "bytes": 101947, "limits": {"files": 50, "total_bytes": 2097152, "file_bytes": 512000}}
```

检查覆盖 frontmatter 仅 name/description、必需文件、UTF-8、Python/JSON 语法、symlink、cache/VCS、常见 secret 模式、工作区/个人绝对路径、单文件与总量限制、synthetic 标识和 GitHub 占位。

中间一次检查曾发现先前手工 DOCX 调试产生的 `scripts/__pycache__/refman.cpython-312.pyc`；核对绝对目标后删除该 cache，最终检查如上通过。没有保留 cache。

## 2. 正常与失败测试

实际执行：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 submission/scripts/test_synthetic.py --include-failures --keep /tmp
```

返回码 0。测试输入复制到 `/tmp` 下隔离临时目录，运行结束自动清理；未向其他题目录写文件。

| 测试 | 实测结果 | 断言证据 |
|---|---|---|
| normal | **pass**，应用结果 `status=success` | 原 6 条库记录经 1 次 merge、正文 cited-only 筛选后输出 3 条；case_id 和 `custom_contract_field` 均保留；ZIP 内 result.json 与外部一致 |
| 插入/删除/调序连锁编号 | **pass** | 移动后“方法乙”旧 `[2]`→新 `[1]`；插入正式版为 `[2]`；图注旧 `[3]` 保持 `[3]`；附录再次出现方法乙同步 `[1]`；删除综述句 `[1]`；文末仅 `[1]..[3]`，无 `[4]` |
| 去重与拒绝误合并 | **pass** | D0001 依据 exact_arxiv_id、exact_normalized_title、author_overlap 合并 preprint2023→adaptive2024；D0002/D0003 因会议版、DOI/页码/年份等差异显式 reject；合并年份 2023/2024 冲突进入 uncertainty |
| 孤立项 | **pass（两类）** | 正常例未引用的 review2020、conference2024 各产生 `uncited_library_entry`；另一例正文 `[9]` 无条目时进程非零、result `status=failed`，不生成貌似成功的同步稿 |
| 缺 DOI | **pass** | 删除 methodb2022 DOI 且 `require_doi=true` 后，应用返回 `partial`；uncertainty 含 entry_id、`status=missing_doi`。默认非强制缺 DOI 不推断为伪造 |
| 坏文件 | **pass** | 将库改成非法 UTF-8 字节后进程非零，仍写 failed result，保留 case_id 和 `input_or_runtime_error` |
| 未决定去重 | **pass** | 清空 dedup_decisions 后结果 `partial`，报告 3 个 `undecided_duplicate_candidate`，没有自动合并 |
| DOCX 往返 | **pass** | 由同一合成稿生成最小 DOCX，实际输出可重新解析的 manuscript.docx；物理段落顺序确已移动，正文/附录编号与 3 个参考段一致，同时提供 manuscript.md |
| BibTeX→RIS | **pass** | 输出 RIS 被独立回读为 3 条，无解析 issue，3 条 DOI 均保留 |
| 离线真实性边界 | **pass** | 正常例未联网；所有被引条目只为 `syntax_valid_not_online_verified`，没有 `verified_online` 或真实性断言 |

原始测试摘要：

```json
{
  "synthetic": true,
  "official_test": false,
  "tests": {
    "normal": {"status": "pass", "cascade": true, "merge": true, "reject_mismerge": 2, "orphan_entries_reported": 2, "ris_entries": 3},
    "docx_roundtrip": {"status": "pass", "editable_docx": true, "physical_block_move": true, "reference_paragraphs": 3},
    "missing_doi": {"status": "pass", "observed": "partial", "reason": "required DOI missing"},
    "orphan_citation": {"status": "pass", "observed": "failed", "reason": "citation [9] has no entry"},
    "bad_file": {"status": "pass", "observed": "failed", "reason": "invalid UTF-8 library"},
    "undecided_duplicates": {"status": "pass", "observed": "partial", "undecided_candidates": 3}
  }
}
```

## 3. 最终文件约束实测

最终整个 `07-reference-management` 为 17 文件；submission 为 15 文件、101947 bytes；最大文件 `submission/scripts/refman.py` 59615 bytes；symlink=0，cache=0。全部远低于 50 文件/2MB，单文件低于 500KB。`GITHUB_URL.txt` 为唯一占位行 `PENDING_USER_PUBLIC_GITHUB_URL`。

## 4. 未覆盖与局限

- 未运行官方固定案例、官方 DeepSeek Harness、在线 Crossref 成功/404 路径或三遍重复性实验；不得据此推断正式成绩。
- 未做加载/不加载 Skill 的公平基础 Agent 对照，因此没有质量或效率增益数值。
- DOCX 实测为最小标准段落包；复杂修订、域代码、文本框、脚注/尾注、跨容器移动和 run 级格式仍需人工复核。未生成或声称 Office 渲染 PDF/PNG 预览。
- GB/T 输出在合成例中实测；APA 7、EndNote tagged、CSL JSON、RIS 作为输入的完整案例未在本轮测试。复杂 BibTeX 宏、CNKI 私有格式、作者—年份/脚注引用和 LaTeX 稿件不属于已验证范围。
- 词面候选不等于论断语义支持。合成例的 rationale 仅演示审计结构，不构成对真实科研论文的证据评价。
- GitHub commit SHA 因 API/raw 读取失败与直连超时未取得，详见 github-research.md；本报告没有编造 commit。

# 参考文献与引用管理 Skill v2 验证记录

验证日期：2026-12-01。全部案例和条目均为合成数据；本文结果不是官方固定案例成绩，也不是与基础 Agent 的实测对照。

## 1. 版本隔离与既有成绩

原 v1 目录保持不改动。逐文件 SHA-256 对照表明，v1 的 15 个文件与官方 attempt `131578` 对应 Harbor 包中的 `outputs/submission/` 完全一致。该 attempt 的官方最终分为 **48/100**；现有公开信息没有评分子项或足够堆栈，故不把该分数归因于某一个已修复缺陷，也不预测 v2 的官方分数。

v2 使用独立目录和 Skill 名 `reference-citation-manager-v2`，核心版本为 `2.0.0`。GitHub 发布目录为 `skills/07-reference-management-v2`，包内 `GITHUB_URL.txt` 指向该公开路径；旧 v1 目录和地址继续保留。2026-12-01 已推送并回读远端 `main=d3cd7eef265b945f7565a68b5f56275bac83734c`。

## 2. 主要修正

- 强制 inspect→decisions→apply；apply 不再在决定后自动重建 inspection，并核对完整输入 manifest 与决定锚点。
- 参考项不再按文献库顺序猜配；经批准合并后，原先仅因预印本/正式版歧义而未决的映射可按别名唯一消解并留痕。
- 插入决定要求真实、精确、可定位的 quote；quote 校验与语义支持理由分列。
- 去重使用 DOI/arXiv/题名/作者/年份 blocking；未决或 defer 不得报告 success，链式/竞争 merge 被拒绝。
- 标题节移动携带完整节；非标题跨节、参考区移动和 DOCX 跨容器移动被拒绝，参考区边界在移动后重算。
- BibTeX 截断尾部、RIS/EndNote/CSL 未转换字段进入 fatal 或 loss 记录；有效前缀不掩盖后续损坏。
- APA7 使用作者—年份正文标记和不编号的排序文献表，拒绝数字 APA；非简单期刊文章及复杂作者情形明确降级。
- DOCX 不再把整段压成单个 run；未改节点、关系部件和媒体保留，默认执行真实 Office 预览。
- Crossref 空 200、坏 JSON、404、网络失败、超时和元数据不匹配不再混入 `verified_online`。
- 六类动作生成 coverage；无操作、阻塞或失败不能由自述 disposition 覆盖为完成。
- 失败重跑清理旧 managed 输出和旧 ZIP，避免把先前 success 包当作本次结果。

## 3. 本地执行环境与命令

环境：Python 3.12.4、LibreOffice 24.2.7.2、pdftoppm 24.02.0、Linux x86_64。正式打包检查使用官方 Playground CLI 0.1.59。

```bash
PYTHONDONTWRITEBYTECODE=1 python submission/scripts/test_synthetic.py --include-failures
PYTHONDONTWRITEBYTECODE=1 python submission/scripts/test_regressions.py
PYTHONDONTWRITEBYTECODE=1 python submission/scripts/check_skill.py --root submission
```

### 3.1 合成流程套件

结果：**6/6 通过**。

| 测试 | 观测结果 |
|---|---|
| 正常级联 | success；移动、删除、插入、合并、拒绝误合并及编号同步均通过；3 个 RIS 输出条目 |
| DOCX 往返 | success；可编辑 DOCX、物理块移动、3 个参考段落及真实预览通过 |
| 强制 DOI 缺失 | 按预期 partial |
| 悬空引用 `[9]` | 按预期 failed |
| 非 UTF-8 文献库 | 按预期 failed |
| 未决重复候选 | 按预期 partial，3 个未决候选 |

静态 `examples/synthetic/output/result.json` 已由当前 v2 重新生成：`status=success`，输入 6 条、输出 3 条，插入 1、删除 1、移动 1、merge 1、精确证据 1。保留的不确定性仅为正式版/预印本年份冲突，以及两个按合同未输出的未引库条目；它不是正式案例输出。

### 3.2 独立回归套件

结果：**20/20 通过，0 failure，0 error，0 skip**。套件通过子进程调用标准 runner；Crossref 场景全部 mock，未访问真实网络。

覆盖：陈旧稿件/任务/库拒绝、无库顺序猜配、伪/缺 quote、null/未知嵌套选项、必需动作无操作、BibTeX 截断尾部、RIS 未知字段损失、标题节与附录保留、危险跨节移动、APA7 作者—年份与排序、数字 APA 拒绝、空 Crossref 200、404、请求网络失败、作者/刊名/页码 mismatch、复杂 DOCX 节点与真实预览、重复运行确定性、1000 条去重 blocking、数字范围/上标分组、失败后旧成功包清理。

千条测试构造 1000 个不同 ID/DOI/题名，形成 500 个有共同 blocking 键的候选对；实际 `SequenceMatcher` 调用 500 次，而不是全部 499,500 个条目对。该结果只证明此合成分布下避免全量两两比较，不证明任意高碰撞块具有线性复杂度。

## 4. 静态与资源检查

`check_skill.py --root submission` 通过：**16 个文件，260,152 字节**；限制为 50 文件、单文件 512,000 字节、总计 2,097,152 字节。检查覆盖 frontmatter、必需文件、Python/JSON 语法、UTF-8、NUL、symlink、缓存/VCS、常见密钥和个人绝对路径。

官方 Playground CLI 0.1.59 的 `submit --dry-run` 通过，仅构建本地包，未创建 attempt、未上传、未提交。生成 `harbor/07-product-arena-03-429cc14d-v2.zip`：

- 大小：817,068 字节；SHA-256：`c0d33a9b5107b9260e57426395dd839e980a59c74441e20d242537c635b4e519`。
- ZIP CRC 通过，共 60 个条目；`arm_manifest.json`、`traces/trace.jsonl` 和 `outputs/submission/SKILL.md` 均存在。
- `native_trace/` 恰有一个文件；16 个归档 Skill 文件与当前 `submission/` 逐字节一致；无 `__pycache__` 或 `.pyc`。
- `GITHUB_URL.txt` 指向本仓库的 `skills/07-reference-management-v2` 公开目录。

核心文件 SHA-256：

| 文件 | SHA-256 |
|---|---|
| `scripts/refman.py` | `d8f90d9eb52fc31afa1cf1a231e37e481c84be6441e37beb09e392d54b8c0c91` |
| `scripts/run_case.py` | `1039158c10170d09dfa6b05a4326a8408eff166e2ec15efd2cf14fec92a56270` |
| `scripts/test_synthetic.py` | `87802c39b7bcfb7763c6e42df0b219ec9197bd86d87df098d5050bd01809a85d` |
| `scripts/test_regressions.py` | `5c31c892d02d1bd841aa9338d6dadaca581c09cf7387654c0971346d64fcfcf8` |

## 5. 尚未证明的事项

- 尚未运行平台 3 个固定案例及其三次重复，未获得 v2 官方分数。
- 尚未取得相同输入下基础 Agent 与 v2 的质量、人工修改量、返工轮次或资源成本对照，因此不宣称已实测使用增益。
- 未验证完整 CSL/APA7、CNKI RefWorks、复杂 LaTeX/BibTeX 宏、所有 Word 域/文本框/修订或跨容器移动。
- DOCX 节点保留和一次真实渲染通过不证明所有 Office 版本视觉一致。
- 在线核验测试使用 mock；真实 Crossref 服务可用性、网络策略和响应分布需在允许联网的运行环境另行验证。
- GitHub 公开目录用于代码、文档与测试复用；公开发布本身不证明官方案例效果或使用增益。

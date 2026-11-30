# 使用说明：grounded-introduction-related-work

## 1. 适用范围与边界

本 Skill 将真实论文、相关文献和图表/结果材料组织为可编辑引言与相关工作，同时交付论断—证据矩阵、分组比较、空白推导链、贡献—图表对照和确定性 QA。中英文材料均可；结构规则不依赖特定学科。

它不自动发现“正确”文献，不凭题名或标签创造引用，不在线认证 DOI，不证明语义蕴含、优先权、统计显著性或论文质量。支持 Markdown/TXT/LaTeX 文本、常见结构化文本和 PDF（需 `pdftotext` 或平台 PDF 提取工具）。引用机械检查支持 Pandoc `[@key]` 与 LaTeX `\cite{key}`；其他风格会明确报合同不支持，而非假装已检查。

## 2. 环境与依赖

- Python 3.10+，脚本仅使用标准库。
- PDF 可选依赖：系统 `pdftotext`。没有时使用平台 PDF 工具将实际页面文本写入 work 的 `extracted/`，并在证据中填 `text_path` 与 `page=N`。
- 默认完全离线，不需要 API key，不安装模型，不下载文献，不捆绑任何调研项目源码。
- 所有输入路径使用相对 input 的路径；所有提取文本路径使用相对 work 的路径。禁止以 `..` 或绝对路径逃逸。

## 3. 输入布局

```text
/input/
  case.json
  task.md
  materials/
    own-paper.md          # 或 PDF、TXT、TeX 等实际论文
    literature.md         # 可为多个文献/PDF/BibTeX/JSON 等
```

`case.json` 至少包含稳定 `case_id`。`materials` 可为路径字符串列表，也可含 `{"path": ...}` 对象；未列路径时扫描 `materials/`。`output_contract` 必须是对象，脚本保留其全部字段。

支持的合同控制项：

| 字段 | 含义 |
|---|---|
| `deliverable_filename` | 主稿文件名，限 `.md/.txt/.tex`，默认 `manuscript.md` |
| `required_sections` | 四个规范名之外的附加标题也会检查；四个核心部分始终必需 |
| `required_artifacts` | 必须存在的产物文件名或 artifacts 键 |
| `citation_style` | `pandoc/markdown` 或 `latex/cite` |

其他字段原样复制到 result 顶层并保留在 `output_contract` 快照中。标准运行字段（如 status、sources）采用真实运行值；即使合同含同名字段，快照也不丢失。

## 4. 推荐调用：写作与核对分离

### 第一步：只检查材料

```bash
python3 scripts/run_case.py --input /input --work /app/work --output /app/output --inspect-only
```

平台安装后用 `/skills/weekly-skill/scripts/run_case.py`。阅读 `task.md`、原始材料和 `/app/work/inspection.json`。inspection 列出实际文件摘要、PDF 提取状态及可用锚点，不包含预写答案。

### 第二步：Agent 阅读并写两个 work 文件

1. 复制 `templates/writing_plan.template.json` 为 `/app/work/writing_plan.json`，按 `rules/evidence-schema.md` 填 sources、claims、groups、gaps、contributions；复杂 PDF 可填 anchors。
2. 复制 `templates/manuscript.template.md` 为 `/app/work/manuscript.md`，依据材料写成四个承接部分。不要把模板占位或合成示例当正式内容。
3. 每个论断块一个 `<!-- claim:C-ID -->`；文献事实引用与证据键一致。组、空白、贡献分别使用 `<!-- group:G1 -->`、`<!-- gap:GAP1 -->`、`<!-- contribution:CON1 -->`。
4. 摘录必须来自实际来源，元数据摘录必须同时覆盖作者、年份、题名、来源及填写的 DOI。支持说明要解释语义关系；脚本只核对原文存在，Agent 不得把机械通过当作语义证明。

### 第三步：渲染与独立 QA

```bash
python3 scripts/run_case.py --input /input --work /app/work --output /app/output
```

渲染器只转写 Agent 草稿和计划，不生成新科学事实。随后 `qa.py` 独立重读输入、计划和产物。也可单独复核：

```bash
python3 scripts/qa.py --input /input --work /app/work --output /app/output
```

standalone QA 有错误时退出非零；完整 runner 在能留下可编辑部分稿时返回 0，并以 `status: partial` 表示内容错误，阻断性输入错误返回非零且 `status: failed`。

## 5. 输出

```text
/app/output/
  manuscript.md                 # 可直接编辑，保留审计锚点
  references.md                 # 来源元数据与本地定位
  evidence_matrix.md            # 论断、类型、引文、摘录、支持说明
  related_work_groups.md        # 分组依据与共同维度比较
  gap_chains.md                 # 已引前提 → 空白 → 响应 → 边界
  contribution_alignment.md     # 贡献 → 方法 → 图/表/结果 → 范围
  qa_report.json                # 错误、警告、覆盖计数与检查边界
  change_records.json           # 输入/计划/草稿/产物摘要和 QA 记录
  result.json                   # 合同、状态、来源、不确定性、修改记录
```

状态定义：

- `success`：确定性 QA 无错误；不代表语义或科学质量已获人工认可，可能仍有材料提取警告。
- `partial`：已留下可编辑稿/骨架，但存在无来源引用、证据缺口、元数据不匹配、贡献无结果锚点、关键章节缺失或合同未满足等。
- `failed`：case/task/JSON/UTF-8 等输入或运行错误使流程无法可靠完成。

## 6. 合成示例与测试

`examples/synthetic/` 全部为人工构造内容，不是真实文献、正式案例、白板或官方答案，不包含科研效果声明。示例输入内含 Agent 本应写入 work 的计划与草稿，仅为展示接口。

```bash
python3 scripts/test_synthetic.py
python3 scripts/check_skill.py --root .
```

测试在 `/tmp` 创建隔离目录并自动清理，覆盖正常通过、重复运行一致、无来源引用、贡献无图表/结果锚点、空白无证据、元数据不匹配、关键章节缺失、空泛/强度措辞、缺计划/草稿及 malformed case。真实命令输出和局限记录在提交目录外的 review 报告；测试不是官方测评，不比较基础 Agent，也不声称质量或效率增益。

## 7. 失败处理与维护

- **文献为空/原文不可读**：不新增引用；保留 `[待补证据]`，partial。PDF 提取失败与文献不存在是不同状态。
- **引用无来源**：保留稿与矩阵，报 `citation_source_missing`，不得自动创建来源条目。
- **元数据不一致**：报 `metadata_mismatch` 或 `metadata_unverified`；回到来源修正，不根据 DOI 外观猜字段。
- **空白无前提**：报 `gap_without_evidence`；不得用“研究较少”替代推导链。
- **贡献无锚点**：报 `contribution_without_result_anchor`；不要链接无关图表。
- **措辞误报**：空泛/强度词表是保守启发式。若技术语境确需保留，补 claim 级证据并由作者复核；不得为躲检查而删除不确定性。
- **合同冲突**：保留合同快照并报告不支持项，不伪造完成状态。
- **维护**：改动规则、渲染或 QA 后重跑正常和全部负例、check_skill，并更新外部 review/validation.md。不要提交缓存、密钥、symlink、正式案例答案或个人绝对路径。

## 8. 已知限制

确定性检查不能发现所有未锚定的事实句，也不能证明一段摘录在语义上支持论断；`claim_type` 和 `strength_supported` 是需复核的作者/Agent 声明。Markdown 块与标题解析不支持所有复杂 LaTeX、DOCX 修订、脚注或幻灯片结构。PDF 页码定位依赖提取文本的分页符与原文质量。参考文献输出是带来源定位的通用可编辑列表，不声称满足特定期刊的全部排版规范。

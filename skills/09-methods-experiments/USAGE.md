# 使用说明：有来源的方法与实验章节

## 适用与边界

输入是真实科研代码、配置、日志、数据说明和实验记录，输出是可编辑方法与实验章节及审计附件。脚本无需第三方 Python 包；PDF 提取使用已有 `pdftotext` 或平台 PDF 工具。它不替作者补值、不裁决冲突、不联网核验版本、不实际执行科研命令，也不把“文本匹配通过”声称为科学语义已被证明。

## 官方运行接口

```bash
python3 /skills/weekly-skill/scripts/run_case.py \
  --input /input --work /app/work --output /app/output --inspect-only
```

操作与判断：

1. **输入**：`/input/case.json`、`task.md`、`materials/` 或 `case.json` 显式相对路径。**操作**：完整阅读任务、合同和实际文件。**输出**：`work/inspection.json`。**判断**：输入缺失/JSON/UTF-8 错误会生成 `failed` 结果；PDF 提取失败则换平台工具并保留页码，不能跳过关键证据后假装完整。
2. **输入**：原文件与材料清单。**操作**：按 `rules/evidence-schema.md` 写 `work/methods_plan.json`，逐事实保留摘录和定位。**输出**：结构化中间层。**判断**：缺字段或冲突必须写 `gaps[]`，不得填默认值。
3. **输入**：已核对计划和任务文体。**操作**：独立撰写 `work/manuscript.md`，加锚点并分训练/验证/测试。**输出**：可读草稿。**判断**：任何正文参数与计划不一致都需回源修正，而非润色掉差异。
4. **输入**：计划和正文。**操作**：运行上述命令但去掉 `--inspect-only`。**输出**：全部最终产物。**判断**：读 `qa_report.json`；有错修改计划/正文后重跑。`run_case.py` 为保留部分产物，即使 QA 失败也返回 0，最终状态以 `result.json.status` 和 QA 为准。
5. **独立复核**：也可运行 `python3 /skills/weekly-skill/scripts/qa.py --input /input --work /app/work --output /app/output`。有 QA 错误返回 1；输入/运行错误返回 2。

## 输出说明

| 文件 | 用途 |
|---|---|
| `methods.md`（或合同文件名） | 可编辑章节，含可追溯锚点和显式待确认标记 |
| `methods_plan.json` | 六类要素、结构化事实和来源中间层 |
| `parameter_table.md` | 名称、值、单位、对象、阶段、来源 |
| `evidence_index.md` | 每条摘录的原文件、提取文本和行/页定位 |
| `reproducibility.md` | 代码版本、环境、数据获取、工作目录和命令 |
| `author_questions.md` | 缺失、冲突、不确定项及影响 |
| `qa_report.json` | 参数/步骤来源、正文一致性、阶段、划分、基线、缺口、合同的真实检查结果 |
| `change_records.json` | 输入与草稿哈希、写入和 QA 记录 |
| `result.json` | 合同全字段、`case_id`、状态、产物、来源、不确定性和修改记录 |

`success` 仅表示确定性 QA 通过且无开放追问；`partial` 表示有错误或待确认；`failed` 表示无法可靠处理输入。任何状态都不表示外部实验复跑成功。

## 合成示例（非官方案例）

示例明确标为 `synthetic=true`。在临时目录执行：

```bash
DEMO=$(mktemp -d /tmp/methods-skill-demo.XXXXXX)
cp -a /skills/weekly-skill/examples/synthetic/input "$DEMO/input"
cp -a /skills/weekly-skill/examples/synthetic/work "$DEMO/work"
PYTHONDONTWRITEBYTECODE=1 python3 /skills/weekly-skill/scripts/run_case.py \
  --input "$DEMO/input" --work "$DEMO/work" --output "$DEMO/output"
```

随后比较 `$DEMO/output` 与包内 `examples/synthetic/output`。包内输出是合成调用的留档，不是正式答案、白板或官方测试。

## 资源自查

```bash
PYTHONDONTWRITEBYTECODE=1 python3 /skills/weekly-skill/scripts/check_skill.py \
  --root /skills/weekly-skill
```

检查 50 文件/2MB/单文件 500KB、UTF-8、JSON/Python 语法、frontmatter、占位仓库地址、合成标签、缓存/密钥/个人路径。该检查不覆盖科学语义；确定性失败测试和实测局限记录在交付的 `review/validation.md`，测试代码不放入 Skill 资源包。

## 常见失败处理

- **配置与日志不同**：保留两个来源和值，添加 `kind=conflict` 的 gap；正文标待确认。
- **参数没有来源**：不得引用任务说明或常识补洞；留空并添加 missing gap。
- **训练/测试串台**：按锚点所在标题修正；指标必须来自相应阶段记录。
- **缺种子/版本/划分**：保持 `partial`，追问具体字段，不写“采用默认设置”。
- **基线预算不同**：`same_budget=false`，删除直接优劣断言，说明不可直接比较。
- **缺口未标**：依据 QA 的 `target` 添加追问与 `gap:ID` 正文锚点。

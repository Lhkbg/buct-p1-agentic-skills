# 使用说明：literature-translation

## 用途

这是一个供 Agent 调用的科研文献翻译 Skill，核心不是自动调用某一家翻译 API，而是约束 Agent 完成：真实材料盘点 → 源段落映射 → 术语抽取/锁定 → 带上下文续译 → 字面量保护/恢复 → 双语逐段渲染 → 确定性 QA → 语义回扫 → 合同化 result。

适合真实论文、技术报告、补充材料的全文或指定区间翻译，以及已有译文的对齐与质量核验。它不是版面复刻软件，也不能证明所有译义或 OCR 正确。

## 依赖与资源

- Python 3（开发与实测为 Python 3.12），三个脚本均只使用标准库，无 `pip install`、API key、网络服务或外部翻译模型依赖。
- Agent 负责读取任务、实际 PDF/文本并完成翻译。PDF 解析、OCR、渲染只使用平台当时实际提供且可运行的工具；若不存在，诚实降级并记录。
- 必需文件：`SKILL.md`、`references/` 的四个资源、`scripts/` 的三个脚本。`examples/synthetic/` 仅演示接口。
- 第三方 GitHub 项目只提供方法启发，没有复制其代码或捆绑其模型；具体调研见交付的 `review/github-research.md`。

## 在赛事 Harness 中

Skill 安装后，Agent 按 `SKILL.md`：

1. 读取 `/input/case.json`、实际 `task.md`、实际材料及 output_contract。
2. 在 `/app/work` 中间处理并保留 checkpoint。
3. 在 `/app/output` 写可编辑 bilingual/translation/glossary、QA 和 result。最终文件名及 result 字段服从实际合同。
4. `result.json` 保留实际 `case_id`、全部合同字段、`status`、`sources`、`uncertainty`、`change_records`；未知不编造。

本 Skill 不携带三个正式案例、白板、预制译文或评分。

## 独立复用

把整个 `submission/` 作为 Skill 根目录。告诉 Agent 源文献、目标语言、页/段范围、是否包含图表/参考文献、已有术语表和输出要求。让 Agent 先读 `SKILL.md`，再按引用资源执行。

若只使用确定性 QA，需要自行准备三个 UTF-8 JSON：

| 文件 | 最小内容 |
|---|---|
| source map | `{"segments":[{"id":"s001","source":"..."}]}` |
| translation | `{"segments":[{"id":"s001","translation":"...","translation_basis":[...]}]}` |
| glossary | `{"language_pair":"en-zh","terms":[{"source":"...","target":"...","status":"locked"}]}` |

跨页段还要有多个 `source_block_ids` 和 `raw_fragments`。完整 schema、scope、rules 与 result 约定见 `references/data-contracts.md`。

### 1. QA

```bash
python3 scripts/translation_qa.py \
  --source /app/work/source_map.json \
  --translation /app/output/translation.json \
  --glossary /app/output/glossary.json \
  --output /app/output/qa.json \
  --report /app/output/qa.md
```

可加 `--strict` 让 warning 也触发 exit 1。非英译中可传 `--rules reviewed_rules.json`；没有可靠语言规则时用 `--no-semantic-rules`，并人工复核否定/限定/关系。

退出码：

- `0`：无 error；可能仍有 warning/info，仍需语义复核。
- `1`：检出 error；按 qa.json 的 code、segment_id、details 修复，再从原命令重跑。
- `2`：JSON 或输入结构错误；本次 QA 未执行，不可视作 pass。

### 2. 渲染双语 Markdown

```bash
python3 scripts/render_bilingual.py \
  --source /app/work/source_map.json \
  --translation /app/output/translation.json \
  --glossary /app/output/glossary.json \
  --title "Bilingual scientific literature translation" \
  --output /app/output/bilingual.md
```

缺段、额外段、重复 ID、空文本会被拒绝（exit 2）， renderer 不会通过截断来“对齐”。每个段落包含 ID、定位、Source、Translation、Translation basis，后附术语账。

### 3. 合同与状态检查

先把实际合同原样保存为 `/app/work/actual_output_contract.json`，再运行：

```bash
python3 scripts/result_guard.py \
  --case /input/case.json \
  --contract /app/work/actual_output_contract.json \
  --result /app/output/result.json \
  --qa /app/output/qa.json \
  --editable /app/output/bilingual.md \
  --editable /app/output/translation.json \
  --report /app/output/result-guard.json
```

每个必需可编辑 artifact 再加一个 `--editable`。exit 0/1/2 分别为通过/验证失败/输入错误。guard 检查字段与状态一致性，不评价翻译内容。

## 完整 synthetic 示例

进入 `examples/synthetic/` 后按其中 README 执行三条命令。目录已经附正常运行的 `bilingual.example.md`、`qa.example.json/.md`、`result-guard.example.json` 和手工构造的 `result.example.json`。

**所有文本、页码和引文均为 synthetic；不是正式案例、真实科研证据或官方结果。** 示例同时展示跨页合并元数据、locked glossary、negation/qualifier、数字/单位、TeX 公式、引用及 protected_map 恢复后的最终 raw 文本。

预期正常示例：

- QA：`pass`，0 errors、0 warnings，5 个 aligned unique segments。
- renderer：5 组 Source/Translation。
- result guard：`pass`，0 errors。

这组预期只供复现调用，不证明语义完美或任何相对增益。

## 自查与失败处理

### 翻译前

- 确认实际 case_id、任务范围和 output_contract。
- 可读 PDF 逐页盘点文字层；扫描/模糊/混合栏页标记风险。
- source map 每段有唯一 ID 和可逆定位；排除项有日志。
- 锁定译名有依据，候选没伪装成 lock。

### 翻译中

- 每批只返回指定 ID；上下文段不重复输出。
- token 先对账再恢复 raw；final 中无未解释 token。
- 保存 checkpoint，重试只处理缺失/失败 ID。
- 不丢失否定、可能、近似、仅、至少/至多、分别、因果/让步、指代。

### 交付前

- QA 修复后重新运行，不能只手工编辑 qa 报告。
- Agent 再逐段读 source/target 做语义复核；自动 marker 不能代替它。
- result 的 status 与 QA/缺口一致；sources 指向实际材料；change_records 记录修复；unknown 不补造。

| 场景 | 处置 |
|---|---|
| 材料不存在/不可读 | 保存失败报告，status=`failed` 或 `partial`，列出已检查路径与接管点，不换相似论文 |
| 扫描件或文字层缺失 | 用实际可用 OCR；低置信页/字符定位到 uncertainty，可信部分先保存 |
| 公式/表格是图片 | 保留定位与原样，无法可靠恢复的标待确认，不凭常识重写 |
| 跨页/跨栏顺序不明 | 不盲目合并，保留独立段与 uncertainty |
| 术语无法确定 | 保持 candidate，列出语境和候选，不编造权威依据 |
| QA error | 修复对应段并重跑；无法完成则 status=`partial` 而非 success |
| 非支持语言对 | 结构/字面 QA 仍运行，语言 markers 不硬套并做人工关系回扫 |
| 服务/预算中断 | 使用 checkpoint，列完成和缺口，不虚称重试成功 |

## 限制

- 默认数字/单位策略为原样保留，不自动接受换算或中文数字化；任务要求转换时必须保留原值、换算依据和变更记录。
- 公式识别面向常见 TeX 与显式 placeholder；图片公式、Unicode 复杂公式和特殊引用需保护映射或人工复核。
- QA 单位的识别列表有限；可扩充脚本但需同步测试和版本说明。
- 重复译文规则只针对至少 40 个规范化字符且对应不同源段的情况，重复 ID 单独报错。
- result guard 支持常见合同形态；遇到其他格式仍需人工逐字段核对。
- 任何自动检查通过都不等于官方固定案例通过，也不构成基础 Agent 对照提升的证据。

维护时同步修改 `SKILL.md`、schema/rules 文档、示例和 mutation tests；不要仅放宽 QA 以隐藏失败。

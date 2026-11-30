# 使用说明

## 适用范围与依赖

本 Skill 把实际科研论文/补充材料整理成按原文章节排列、六字段论文卡、可检索知识点和逐条证据回链。Agent 负责语义阅读；`scripts/notes_pipeline.py` 只负责确定性合同、锚点、覆盖、重复/冲突记录和打包。

- Python 3.10+，只用标准库，无需 pip 安装或网络。
- PDF/OCR/渲染使用运行环境实际提供的工具；本资源不捆绑解析器、模型或密钥。
- 官方入口：`/input/case.json`、`/input/task.md`、实际材料和 output_contract。
- 官方工作区 `/app/work`，交付区 `/app/output`；Skill 安装路径以实际 `$SKILL_ROOT` 为准。

## 三步运行

```bash
export SKILL_ROOT=/skills/weekly-skill

python3 "$SKILL_ROOT/scripts/notes_pipeline.py" init \
  --input /input --work /app/work --output /app/output
```

完整读 task、合同和材料，按 `references/schema.md` 编辑 `/app/work/evidence.json` 与 `/app/work/notes.json`，语义规则见 SKILL.md 和 `references/method.md`。初始化骨架是 partial，不是答案；继续已有 work 时不要再次 init。

```bash
python3 "$SKILL_ROOT/scripts/notes_pipeline.py" finalize \
  --input /input --work /app/work --output /app/output

python3 "$SKILL_ROOT/scripts/notes_pipeline.py" check-result \
  --input /input --output /app/output \
  --report /app/output/result-guard.json
```

最终文件：

| 文件 | 用途 |
|---|---|
| `notes.md` | 人工阅读/编辑；逐条展开 source、章节、细粒度位置和短引 |
| `notes.json` | 可检索/可继续加工的完整结构 |
| `result.json` | case_id、实际合同全字段、status、sources、uncertainty、change_records |
| `validation.json/md` | 本次确定性检查及发现，不是语义评分 |
| `result-guard.json` | 独立结果合同/artifact 检查 |

如合同在别处，给 init/finalize/check-result 都追加同一个 `--contract /input/实际合同.json`。相对 `--contract` 按 input 目录解析。默认发现顺序和字段映射见 `references/schema.md`。

## synthetic 最小示例（非真实科学证据）

`examples/synthetic/` 是一篇明确虚构的 MX-1 种子萌发小材料，只用于展示接口：三章原文、六字段卡片、一个条件性/未解决冲突、一个 not_reported、一个 reader inference 和一条 change record。不要把它当正式案例、真实实验或基准。

以下命令会全新创建 `/tmp` 临时运行目录；请将 `$EXAMPLE` 设为该示例目录。`init` 之后用示例的**语义工作稿**替换刚生成的空骨架，模拟 Agent 真实读完材料后的输入：

```bash
EXAMPLE="$SKILL_ROOT/examples/synthetic"
RUN="$(mktemp -d /tmp/structured-notes-synthetic.XXXXXX)"
mkdir -p "$RUN/input/materials" "$RUN/work" "$RUN/output"
cp "$EXAMPLE/case.json" "$EXAMPLE/task.md" "$EXAMPLE/output_contract.json" "$RUN/input/"
cp "$EXAMPLE/materials/synthetic-paper.txt" "$RUN/input/materials/"

python3 "$SKILL_ROOT/scripts/notes_pipeline.py" init \
  --input "$RUN/input" --work "$RUN/work" --output "$RUN/output"
cp "$EXAMPLE/work/evidence.json" "$RUN/work/evidence.json"
cp "$EXAMPLE/work/notes.json" "$RUN/work/notes.json"
python3 "$SKILL_ROOT/scripts/notes_pipeline.py" finalize \
  --input "$RUN/input" --work "$RUN/work" --output "$RUN/output"
python3 "$SKILL_ROOT/scripts/notes_pipeline.py" check-result \
  --input "$RUN/input" --output "$RUN/output"
```

预期：init/finalize/check-result 均 exit 0；finalize 输出 `pass: 0 errors`；结果状态为 success，同时 uncertainty 非空，因为“成功完成笔记”不等于“所有科学问题已无不确定性”。`expected/` 是同版本实际生成的一份示意输出。

正常成功仍显示：

- 两批结果均保留，`conflict-batch` 未被合并成单向结论；
- 作者的新鲜 MX-1 解释是 `author_interpretation + hedged`；龄期机制推论另标 `reader_inference + speculative`；
- 长期成活率未报告，列出搜索范围与 uncertainty，而不是写“没有长期影响”。

## 状态与退出码

- `success`：任务范围均完成，已编码检查无 error，语义复核已做；仍可公开残余 uncertainty/冲突。
- `partial`：已有可编辑成果，但有缺章、不可读、未解决结构 error、合同字段待补或预算中断。
- `failed`：实质工作无法开展，仍保留真实 case、已查 sources 和原因。
- `not_determinable`：材料可读，但证据不足，具体问项无法判断。
- `refused`：仅实际权限/安全要求时，附理由，不用于普通阅读困难。

CLI：正常 exit 0；验证 error exit 1；JSON/路径/输入/文件系统错误 exit 2。init 会保护已有 work 文件并拒绝覆盖。不得删除 finding 或修改检查器来“通过”；修复 work 后从原命令重跑。旧 validation 不能证明本次结果。

## 常见失败处理

| 问题 | 处理 |
|---|---|
| `UNKNOWN_ANCHOR` / `INVALID_QUOTE` | 回到实际提取文本，注册正确 anchor 或复制精确短引；不要改检查 |
| `SECTION_COVERAGE_MISMATCH` | 按真实 outline 补齐顺序和标题；范围外也要保留章节及理由 |
| `EMPTY_CARD_FIELD` | 读材料补字段；确实未写用 not_reported + search_scope |
| `DUPLICATE_ALIAS/STATEMENT` | 语义判断是否同一知识点；同名异物要消歧，不能机械合并 |
| conflict 集合错误 | 恢复双方 ID、反链和 conflict record；unresolved 加 uncertainty |
| `EMPTY_CONTRACT_FIELD` | 查看实际合同，在 contract_values 填任务特定值；不得伪造答案 |
| 扫描件/双栏/图表不可读 | 尝试环境已有合法工具，保留可读部分、位置和 uncertainty，标 partial |

## 复用与限制

JSON 中 `canonical_name/aliases/tags` 可直接建索引；段落和页/图定位便于下一次阅读与写作。重复运行同一 input/work 会得到确定性文件内容（不写入当前时间或随机 ID）。

限制：脚本不做 PDF OCR，不做向量检索，不自动发现所有同义/冲突，不判断引用是否真正蕴含笔记，不证明科学结论，不验证任意 JSON Schema 的全部高级约束。外部文献、正式模型结果、官方三案例、白板、基础 Agent 对照和运行增益均须由实际平台运行产生，本示例不提供这些证据。

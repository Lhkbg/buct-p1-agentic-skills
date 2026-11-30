# 使用说明

## 适用范围

本 Skill 处理**已有科研文本的语言润色**：中/英文语法与句法、学术语气、最小编辑、术语/缩写全篇一致性、按受众与文体调整，以及任务明确要求的中英互译后润色。产物是完整可编辑稿和逐句/逐块修改台账，不是写作建议列表。

纯问答、概念解释、不返回改稿的总结或事实检索不触发。材料外事实、缺失全称、冲突译法和疑似科学错误必须标为不确定性或人工确认，不能由模型补造。

## 环境与安装

- Python 3.9+；`qa.py` 和 `check_skill.py` 只使用 Python 标准库，无安装包、API key、网络或外部模型依赖。
- Agent 按平台方式安装本目录为 `/skills/weekly-skill`。语言润色由当前 Agent 完成，脚本不会调用另一个模型，也不会自动“优化”正文。
- 所有资源均为 UTF-8 文本；运行输入可来自实际 `/input`，工作文件仅写 `/app/work`，最终文件写 `/app/output`。

## 标准运行

1. 阅读 `SKILL.md` 与三份 `rules/*.md`，再读取真实 `case.json`、`task.md`、材料及 `output_contract`。
2. 把实际待润色正文以 UTF-8 形式保存为 `/app/work/source.md`，记录抽取方式和来源定位。不要覆盖 `/input`。
3. 可选：生成一份逐句/逐块初始台账，减少长文漏句。它只是 `none/review_required` 草稿，Agent 必须逐条做语言判断：

   ```bash
   python /skills/weekly-skill/scripts/qa.py \
     --source /app/work/source.md \
     --init-ledger /app/work/ledger.initial.json
   ```

4. 按合同完成 `/app/output/polished.md`、`changes.json`、`changes.md`、`terminology.json`、`result.json`。模板在 `templates/`；每条原改文要能在全文中按顺序原样定位，记录之间只允许有空白间隔。标题、图题、独立公式与代码也要纳入台账。
5. 运行确定性检查：

   ```bash
   python /skills/weekly-skill/scripts/qa.py \
     --source /app/work/source.md \
     --polished /app/output/polished.md \
     --changes /app/output/changes.json \
     --changes-md /app/output/changes.md \
     --terminology /app/output/terminology.json \
     --case /input/case.json \
     --result /app/output/result.json \
     --output-dir /app/output \
     --semantic-mode strict
   ```

   退出码 `0` 为机械检查通过，`1` 为发现 QA/合同问题，`2` 为输入读取或 JSON 格式错误。脚本生成 `polishing.diff` 和 `qa-report.json`。失败时修复并重跑；结果仍为 `complete` 而 QA 失败会被视为不一致。

6. 进行人工式双通道回读：逐句核对语义锚点；翻译任务额外回译。把结果如实写入 `result.qa.manual`。脚本通过不能替代这一步，也不证明科学有效性。

## 输入配置

`case.json` 至少应有 `case_id` 和 `output_contract`，并指出真实材料；受众、`genre`、`language`、`edit_strength`（`proofread/light/moderate`）可放在任务或 case 中。术语表结构：

```json
{
  "entries": [{
    "source": "source term",
    "approved": "required term",
    "variants": ["variant to reject"],
    "case_sensitive": false,
    "evidence": [{"source_id": "src1", "locator": "sentence 1"}]
  }],
  "abbreviations": [{"abbr": "ABBR", "full_form": "full form", "first_occurrence": "sentence 1", "scope": "document", "status": "pass"}],
  "conflicts": []
}
```

无用户术语表时，Agent 从实际文本建立保守术语表；不要凭常识杜撰专业译名。若合同指定其他可编辑格式、文件名或附加预览，以合同为准并保留全部通用审计文件。

## 合成示例

`examples/synthetic/` 自带明确标记的微型合成输入与示意输出，不是正式案例答案或对照数据。复制到 `/tmp` 后可端到端复跑，不改写已安装 Skill：

```bash
SKILL_ROOT=/skills/weekly-skill
DEMO=$(mktemp -d /tmp/academic-polishing-demo.XXXXXX)
cp -R "$SKILL_ROOT/examples/synthetic/input" "$DEMO/input"
cp -R "$SKILL_ROOT/examples/synthetic/output" "$DEMO/output"
python "$SKILL_ROOT/scripts/qa.py" \
  --source "$DEMO/input/materials/source.md" \
  --polished "$DEMO/output/polished.md" \
  --changes "$DEMO/output/changes.json" \
  --changes-md "$DEMO/output/changes.md" \
  --terminology "$DEMO/output/terminology.json" \
  --case "$DEMO/input/case.json" \
  --result "$DEMO/output/result.json" \
  --output-dir "$DEMO/output"
```

预期摘要为 `status=pass`、`records=3`、`changed=1`、`errors=0`。这只验证示例与脚本接口，不代表真实科研文本的语言质量增益。

## 资源包自检

```bash
python /skills/weekly-skill/scripts/check_skill.py
# 或在其他目录检查副本
python scripts/check_skill.py --root /path/to/skill-copy
```

检查 YAML 仅含 `name/description`、UTF-8、必需文件、JSON/Python 语法、文件数/大小、无 symlink/cache/secret/个人绝对路径以及合成示例标记。它不会运行平台官方测试。

## 限制与维护

- 数字、公式、引用、图表采用严格字面多重集合比较；即使语义等价的单位换算也会报警，这是刻意的保守策略。
- 限定强度等采用词汇警报，不能理解所有释义、隐含否定和句法范围；`strict` 下等价改写也可能需要回退为原表达。
- 术语匹配无领域词形还原，英文变形、上下文同义词、引文内部字符串和复杂中日文边界可能误报/漏报。
- 逐句覆盖采用按顺序的原样定位，支持一句拆多句/多句合并的记录，但不自动评价切句是否自然。
- 维护时同步更新规则、模板、示例和外部合成失败测试；不能加入正式案例、白板、预制答案或未披露的第三方代码。

仓库地址：见 `GITHUB_URL.txt` 第一行；公开仓库用于展示与评审，不等于已执行赛事提交。

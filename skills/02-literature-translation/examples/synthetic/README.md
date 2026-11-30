# SYNTHETIC 最小调用示例

**本目录完全是为接口与规则测试构造的 synthetic 示例，不是赛事正式案例、真实论文、预提交答案或科学证据。** 文本中的页码和引文同样仅用于测试对应关系。正式运行时只读取平台实际材料。

## 调用

以下命令从本目录运行；脚本路径按安装后的 Skill 根目录调整：

```bash
python3 ../../scripts/translation_qa.py \
  --source source_map.json --translation translation.json \
  --glossary glossary.json --output qa.example.json --report qa.example.md

python3 ../../scripts/render_bilingual.py \
  --source source_map.json --translation translation.json \
  --glossary glossary.json --title "SYNTHETIC bilingual example" \
  --output bilingual.example.md

python3 ../../scripts/result_guard.py \
  --case case.json --contract output_contract.json --result result.example.json \
  --qa qa.example.json --editable bilingual.example.md \
  --report result-guard.example.json
```

`result.example.json` 中的文件字段使用本 synthetic 目录内的相对文件名；正式运行必须使用 `/app/output` 和实际 `output_contract`。

## 预期

正常 synthetic 数据的 QA 应为 `pass`（0 error、0 warning），renderer 生成五个一一对应段落，result guard 应为 `pass`。任何“通过”都只说明所配置的确定性检查通过，不代表科学内容真实、语义完全正确或官方测评结果。

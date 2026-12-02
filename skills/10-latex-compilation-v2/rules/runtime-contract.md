# 运行时与输出合同

## 固定路径与输入

- 输入：`/input/case.json`、`/input/task.md` 和实际材料。
- 工作：`/app/work/source`（Agent 唯一编辑处）、`/app/work/original`（原快照）、`/app/work/build`（脚本所有的构建目录）。
- 输出：`/app/output`。初始化只复制输入一次；之后必须 `--resume`，避免覆盖修改。resume 核对 case、task 和完整输入清单，任何漂移都要求使用新 work/output 初始化。
- 输入、输出、必需产物和脚本写入目标不得通过 symlink 逃逸；必需产物必须是输出树内的普通文件。
- `case.json` 可用 `main_tex`/`root_tex` 和 `engine` 显式指定根文件与引擎。所有根路径均为材料目录内相对路径，拒绝绝对路径、`..` 逃逸和 symlink。
- 可选 `template_required_fields: ["title", "author", ...]`；`output_contract.required_artifacts` 是输出相对路径数组。

## 标准调用

```bash
python /skills/weekly-skill/scripts/run_case.py \
  --input /input --work /app/work --output /app/output
# 编辑 /app/work/source，并按需添加 /app/work/change-notes.json
python /skills/weekly-skill/scripts/run_case.py \
  --input /input --work /app/work --output /app/output --resume
```

可重复时间戳模式：初次和 resume 均传同一个 `--source-date-epoch 946684800`。默认不修改 TeX 时间环境。固定 epoch 时，脚本在真实引擎 PDF 上仅将路径敏感的 trailer `/ID` 改为内容哈希；`pdf_engine_sha256`、`pdf_normalization` 和最终 `pdf_sha256` 全保留，不改动页面内容。

整案默认且最大时限为 900 秒，可用 `--case-timeout` 调小，`--pass-timeout` 设置单进程上限。TeX/Bib 和渲染使用剩余时间，脚本预留最终写入时间；超时不复用旧 PDF。

## 输出布局

```text
/app/output/
  result.json
  discovery.json
  qa_report.json
  render-report.json
  source-snapshot-manifest.json
  source/                 # 当前完整可编辑材料与 TeX 工程
    ...
  source_snapshot/        # 初始材料副本
    ...
  preview/                # 仅本轮最终构建且验真通过的 main.pdf/page-1.png
  provenance/             # 实际 case.json 和 task.md
  changes/                # unified diff 与 change-records.json
  logs/run_NNN/
    build-report.json
    pass-01.console.log
    pass-01.tex.log
    bibtex.console.log    # 如实际运行
    main.fls              # 如引擎实际生成
```

PDF/PNG 二进制是运行时产物，不属于 UTF-8 Skill 资源包。`pdfinfo` 可用时要求有效页数；`pdftoppm` 明确拒绝时不保留 PDF 成功声明。若工具缺失或构建失败，预览字段为 null，限制写入结果；失败和早期退出会清理当前旧预览，不复制历史文件。

## result.json 保证

始终包含：

- `case_id`、`skill_version=2.0.0`；`output_contract` 原对象/数组；若原合同为对象，其全部顶层键也保留在结果顶层。保留的描述性字段不被当成完成证据，实际文件在 `artifacts`。
- `status`: `success` / `partial` / `failed`。
- `sources`: 每个实际输入的相对路径、字节数和 SHA-256。
- `uncertainty`: 构建、渲染、语义验证、合同和材料限制。
- `change_records`: added/modified/deleted、前后 SHA-256、文本 diff 路径、来源备注状态。
- `artifacts`、`editable_source`、`main_tex`、`pdf`、`preview`、`build`、`qa`、`render`、`discovery`、`contract_compliance` 和 `official_test=false`。
- 合成案例另有 `synthetic=true`。

`success` 要求引擎状态成功、辅助状态收敛、静态/日志 QA 无错误且合同必需文件存在。缺编译器、主构建失败或 PDF 验真失败为 `failed`；有 PDF 但未解析引用、重复标签、缺图、溢出、Bib 失败或合同错误为 `partial`。PNG 工具缺失但 PDF/QA 成功时可为 `success`，同时明确只有 PDF。失败路径也使用同一完整结果结构。

## change-notes.json

```json
[
  {
    "path": "project/main.tex",
    "line": 12,
    "before": "\\ref{eq:missing}",
    "after": "\\eqref{eq:energy}",
    "reason": "Repair pointer without changing equation content",
    "source": "project/main.tex original label at line 9"
  }
]
```

`path`、`reason`、`source` 必须是非空字符串，`path` 必须是工程内相对路径。脚本自动 diff 不能替代此语义来源记录。纯格式化也建议记录；任何未配对的修改会在 uncertainty 中提示。每轮重建 changes，旧 diff 不保留为当前证据，路径编码避免不同文件覆盖同一 diff。

## 命令与退出码

- `run_case.py`: 0 success；3 partial；1 构建失败；2 输入/异常。所有情况尽量先写 `result.json`。
- `build.py`: 相同成功/部分/失败语义，输入错误 2。
- `qa.py`: 0 无错误；1 有错误；2 输入错误。
- `parse_log.py`、`discover.py`: 0 已完成分析（不代表文档通过），2 输入错误。
- `render.py`: 0 有真实 PDF；1 无 PDF；2 异常。

# 实测验证记录

日期：2026-11-30（UTC）。以下均为本地合成案例和故障注入的真实运行结果；不是组织方固定三案例、官方测试、白板对比或质量增益证明。

## 1. 资源检查

实际运行 `submission/scripts/check_skill.py`，结果保存于 `review/check-skill.json`：

- `status=pass`；38 个文件，总计 186,542 bytes。
- 限额为 50 文件、2,097,152 bytes、单文件 512,000 bytes。
- 另一次全目录审计（`review/resource-audit.json`）发现：submission 最大文件为 `examples/synthetic/output/qa_report.json`，30,478 bytes；无 symlink、缓存、非 UTF-8、个人绝对路径或潜在密钥命中。
- 该检查证明本次资源合同与语法检查通过，不代表平台官方验收。

## 2. 正常合成运行

将 `examples/synthetic/input` 的实际代码、配置、日志和数据说明放入 `/input`，Agent 中间层放在 `/tmp`，按默认输出合同写 `/app/output`。最终一次运行结果：

- `case_id=synthetic-methods-001`，`status=success`，QA 0 errors、0 open questions。
- 生成可编辑 `methods.md`、`methods_plan.json`、`parameter_table.md`、`evidence_index.md`、`reproducibility.md`、`author_questions.md`、`qa_report.json`、`change_records.json`、`result.json`。
- 合成留档的 QA 有 104 条证据核对记录，104 条匹配；其中同一证据会在通用递归索引与字段级检查中各出现一次，因此不是 104 个独立科学事实。
- `result.json` 实测保留了自定义合同字段 `custom_contract_field={"preserve_exactly":true}`、完整 `output_contract`、状态、实际 sources、uncertainty 和 change records。
- 包内 `examples/synthetic/output` 也独立重跑为相同成功状态。原始合成包明确未附科研数据，且未执行配置中的训练/评测命令；正文将这一点列为具体失效限制。

## 3. 失败注入测试

外部测试代码：`review/tests/test_synthetic.py`；完整真实输出：`review/test-results.json`。最终为 **10/10 pass**，每次均在 `/tmp` 新建独立输入、计划和输出。

| 测试 | 观察到的结果 |
|---|---|
| `normal_complete` | success，无错误，无开放问题，合同字段保留 |
| `config_body_mismatch` | 正文把 0.001 改为 0.01 后，报 `manuscript_fact_mismatch`，target=`param:P-LR` |
| `unsourced_parameter` | 删除学习率来源后，报 `evidence_missing` 和 `unmarked_gap`，target=`parameters[1]` |
| `training_test_phase_cross` | 交换训练/测试设置锚点后，报 `condition_phase_mismatch` |
| `missing_seed_version_split` | 删除训练种子、验证软件版本、测试划分、代码版本后，对应 target 均报 `required_fact_missing`；测试划分另报 `dataset_split_missing` |
| `unfair_baseline` | `same_budget=false` 后报 `baseline_budget_mismatch` |
| `unmarked_gap` | 删除步骤判断条件且不加追问，报 `required_fact_missing` 与 `unmarked_gap` |
| `marked_gap_still_partial` | 缺训练种子但登记 G-SEED 后，不再对该 target 报 unmarked_gap；结果仍 partial，open_questions=1 |
| `contract_artifact_missing` | 合同新增未交付文件后报 `contract_artifact_missing` |
| `malformed_input_failed` | 非法 case.json 返回码 1，result.status=failed，qa.status=not_run，记录 input_or_runtime_error |

这些结果只证明上述注入条件被当前规则捕获，不证明所有语义错误都能被识别。

## 4. 调研实测边界

实际浅克隆并阅读 MLflow、DVC、Hydra 的固定提交、LICENSE 与指定源码/文档；commit 和定位见 `review/github-research.md`。未安装或运行三个第三方完整系统，不声称其性能或兼容性已经验证。DVC 首次克隆遇到一次 CONNECT 503，随后单独重试成功；最终 commit 可从本地 Git 记录复核。

## 5. 未覆盖与阻塞项

- 组织方三个固定案例、白板和官方 DeepSeek Harness 未提供，无法实测正式表现、基础 Agent 对照或增益。
- 未提供真实公开 GitHub 仓库地址，因此保留 `PENDING_USER_PUBLIC_GITHUB_URL`；未创建仓库、未提交赛事。
- 本次没有 PDF/OCR 案例，PDF 页级提取路径未做真实文件测试；需要平台工具时仍可能受扫描质量影响。
- 未执行科研训练/测试命令，未验证外部数据、硬件、权限或环境可用性；脚本只核对命令来源。
- YAML/TOML 语义组合由 Agent 阅读，标准库脚本不自动解析复杂覆盖；证据匹配不等于语义蕴含，未锚定正文仍需人工审查。

# GitHub 同类项目调研与采用记录

调研日期：2026-11-30（UTC）。通过实际浅克隆读取仓库，并用 `git rev-parse HEAD` 固定提交；没有运行第三方完整系统，也没有复制其代码或文档到 `submission/`。以下优劣仅指对“从代码/配置/日志写方法与实验章节”的任务适配，不是性能排名。

## 1. MLflow：运行级参数、指标与数据上下文

- 仓库：https://github.com/mlflow/mlflow
- 固定提交：[`7d6fdfa2dce92d4cb54f7a7b8eee6d2bc4ee644f`](https://github.com/mlflow/mlflow/commit/7d6fdfa2dce92d4cb54f7a7b8eee6d2bc4ee644f)
- License：Apache-2.0；[固定提交的 LICENSE.txt](https://github.com/mlflow/mlflow/blob/7d6fdfa2dce92d4cb54f7a7b8eee6d2bc4ee644f/LICENSE.txt)。
- 实际阅读：
  - [`mlflow/tracking/fluent.py` 的 `log_param`](https://github.com/mlflow/mlflow/blob/7d6fdfa2dce92d4cb54f7a7b8eee6d2bc4ee644f/mlflow/tracking/fluent.py#L949-L983) 将参数绑定当前 run，且值会被字符串化；异步记录还有同步/刷新语义。
  - 同文件 [`log_params`](https://github.com/mlflow/mlflow/blob/7d6fdfa2dce92d4cb54f7a7b8eee6d2bc4ee644f/mlflow/tracking/fluent.py#L1392-L1435) 批量形成 `Param(key, str(value))`；[`log_input`](https://github.com/mlflow/mlflow/blob/7d6fdfa2dce92d4cb54f7a7b8eee6d2bc4ee644f/mlflow/tracking/fluent.py#L1456-L1491) 将数据输入绑定 `training` / `testing` 等 context。
  - README 的 [Model Training](https://github.com/mlflow/mlflow/blob/7d6fdfa2dce92d4cb54f7a7b8eee6d2bc4ee644f/README.md#L146-L155) 明确区分 parameters、metrics 与 evaluation results。
- 优点：以 run 为边界保存参数和指标，数据 context 能帮助区分训练/测试；参数与指标不是混在自由文本中的同一种记录。
- 不足：有跟踪记录不等于记录完整；值字符串化会丢失部分类型/单位语义，run 本身不能证明配置与论文正文一致，也不自动检查基线预算或数据划分。
- 采用与优化：采用“运行边界 + 参数/指标/数据用途分栏”；本 Skill 额外要求 `phase`、显式 `unit`、作用对象、逐字摘录和行/页定位，并把训练/验证/测试设置分开。对于异步日志或未完成运行，只承认实际可见记录，不把计划值当实际值。

## 2. DVC：依赖—命令—参数—输出的可复现流水线

- 仓库：https://github.com/iterative/dvc
- 固定提交：[`b59add99ee667f2b352cc1be337619f965fe3fea`](https://github.com/iterative/dvc/commit/b59add99ee667f2b352cc1be337619f965fe3fea)
- License：Apache-2.0；[固定提交的 LICENSE](https://github.com/iterative/dvc/blob/b59add99ee667f2b352cc1be337619f965fe3fea/LICENSE)。
- 实际阅读：
  - [`dvc/schema.py`](https://github.com/iterative/dvc/blob/b59add99ee667f2b352cc1be337619f965fe3fea/dvc/schema.py#L82-L96) 的 stage 定义包含 `cmd/deps/params/outs/metrics/plots`；lock schema 还保存参数、依赖和输出数据结构。
  - [`dvc/commands/repro.py`](https://github.com/iterative/dvc/blob/b59add99ee667f2b352cc1be337619f965fe3fea/dvc/commands/repro.py#L46-L64) 支持指定 stage 复现，并提供 `--force`、`--dry` 等不同执行语义；不能把这些语义混写为同一种“已复现”。
  - [`dvc/commands/params.py`](https://github.com/iterative/dvc/blob/b59add99ee667f2b352cc1be337619f965fe3fea/dvc/commands/params.py#L71-L103) 将参数差异限定到 Git 修订、工作区及目标文件；README 的[流水线说明](https://github.com/iterative/dvc/blob/b59add99ee667f2b352cc1be337619f965fe3fea/README.rst#L73-L89)把代码、数据、命令、输出和指标连成计算图。
- 优点：显式依赖和输出适合转为有序步骤；版本间参数差异和 `repro` 命令为复现清单提供直接线索。
- 不足：流水线存在不保证数据可获取、环境可重建或外部权限可用；stage 粒度可能过粗，不能自动产生每步判断条件，也不证明对照实验同预算。
- 采用与优化：采用“输入依赖—命令—输出—指标”的结构，扩展为每步 `input/operation/output/decision`；复现表同时要求代码版本、环境、数据获取、工作目录和各阶段命令。明确区分“命令有来源”与“命令在当前环境执行成功”，缺失数据/权限写成具体失效场景。

## 3. Hydra：最终配置快照与命令行覆盖

- 仓库：https://github.com/facebookresearch/hydra
- 固定提交：[`975652a79285905487bff29137d531c52548a130`](https://github.com/facebookresearch/hydra/commit/975652a79285905487bff29137d531c52548a130)
- License：MIT；[固定提交的 LICENSE](https://github.com/facebookresearch/hydra/blob/975652a79285905487bff29137d531c52548a130/LICENSE)。
- 实际阅读：
  - [Output/Working directory 文档](https://github.com/facebookresearch/hydra/blob/975652a79285905487bff29137d531c52548a130/website/docs/tutorials/basic/running_your_app/3_working_directory.md#L11-L57) 显示每次运行保存 `.hydra/config.yaml`、`hydra.yaml`、`overrides.yaml` 和应用日志；三者分别对应用户配置、Hydra 配置和命令行覆盖。
  - [Hydra config 文档](https://github.com/facebookresearch/hydra/blob/975652a79285905487bff29137d531c52548a130/website/docs/configure_hydra/Intro.md#L110-L135) 区分单 run、sweep 和自动填充的 runtime/overrides；这些字段不应由作者反向猜填。
- 优点：配置快照与覆盖记录能降低“静态默认值被误当实际运行值”的风险；每次运行独立目录便于和日志对齐。
- 不足：快照不一定包含数据版本、硬件、种子集合或统计方法；组合配置很复杂时，仅摘某一个 YAML 仍可能遗漏覆盖，且输出目录可配置或禁用。
- 采用与优化：采用“最终配置 + overrides + 对应日志”三角核对；本 Skill 将冲突观察值并列并要求作者裁决，禁止用默认值覆盖日志实际值。正文—参数表锚点检查进一步捕捉配置已改但正文未改的情况。

## 综合采用与独立实现

| 调研启发 | 本 Skill 的独立实现 | 相比直接套用项目功能的补强 |
|---|---|---|
| run 级参数、指标、数据 context | `parameters/settings/evaluation/datasets` 分轨，显式 phase | 防止训练/测试串台，补单位与作用对象 |
| stage 的 deps/cmd/params/outs | 步骤四元组、复现命令表、来源定位 | 增加判断条件、工作目录和数据获取失效 |
| 配置快照与 overrides | 实际行/页摘录、冲突观察值、正文锚点 | 不把静态默认当运行值，检测正文漂移 |
| 参数/指标差异 | 参数表、指标集合/重复/种子一致性 QA | 增加基线版本与同预算公平性检查 |
| 可复现目标 | `success/partial/failed`、作者追问与 change records | 未执行外部实验时不宣称已复现 |

## 许可证与合规

- MLflow、DVC 为 Apache-2.0，Hydra 为 MIT；版权及许可文本均可由上述固定提交链接复核。
- 本交付只记录公开设计思想并独立编码，没有复制、修改或再分发三个项目的源码、文档段落、图片、模型或数据，因此 `submission/` 不捆绑其 LICENSE/NOTICE；`NOTICE.md` 明确此边界。
- 若未来改为复制代码或文档，必须按相应许可证保留版权和许可文本；Apache-2.0 项目还需检查 NOTICE 与修改标记义务。不能用“参考过”为由省略。
- 未创建公开仓库、未提交赛事、未修改其他题目录；`GITHUB_URL.txt` 保留 `PENDING_USER_PUBLIC_GITHUB_URL`。

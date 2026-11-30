# 方法与实验（合成接口示例）

> 本稿仅演示来源对齐，不是正式科研案例，也不报告性能结论。

## 方法步骤

1. 输入为 config.yaml 与 synthtab.csv；执行 `read_config_and_validate_columns`，输出 `validated_table`。必需字段存在则继续，否则停止。 <!-- step:S-LOAD -->

2. 输入 `validated_table`；执行 `median_imputation_and_standardization`，输出 `preprocessed_features`。仅在训练子集拟合预处理，再应用到验证和测试子集。 <!-- step:S-PREP -->

3. 输入 `preprocessed_training_features`；执行 `fit_logistic_regression`，输出 `trained_model`。按验证集 macro_f1 选择检查点。 <!-- step:S-TRAIN -->

## 实验设置

### 训练设置

硬件为 NVIDIA A100 80GB；软件版本为 Python 3.11.8; PyTorch 2.2.1；种子为 11, 22, 33；重复 3 次。 <!-- setting:SET-TRAIN -->

分类器设置为 model=logistic_regression。 <!-- param:P-MODEL -->

优化器参数为 learning_rate=0.001（无单位）。 <!-- param:P-LR -->

训练加载器的 batch_size=16 samples。 <!-- param:P-BATCH -->

### 验证设置

验证阶段的硬件为 NVIDIA A100 80GB；软件版本为 Python 3.11.8; PyTorch 2.2.1；种子为 11, 22, 33；重复 3 次。验证仅用于检查点选择。 <!-- setting:SET-VALIDATION -->

### 测试设置

测试阶段的硬件为 NVIDIA A100 80GB；软件版本为 Python 3.11.8; PyTorch 2.2.1；种子为 11, 22, 33；重复 3 次。 <!-- setting:SET-TEST -->

测试指标为 macro_f1，统计方式为 mean_and_standard_deviation，重复 3 次，种子集合为 11, 22, 33。 <!-- evaluation:E-TEST -->

## 数据集与划分

数据集为 SynthTab，版本 v1，总规模 900 rows；预处理对应步骤 S-PREP。 <!-- dataset:D-MAIN -->

| 子集 | 数量 | 比例 | 随机方式 | 划分种子 | 用途 |
|---|---:|---:|---|---:|---|
| training | 630 | 70% | stratified_random | 101 | model_fitting |
| validation | 135 | 15% | stratified_random | 101 | checkpoint_selection |
| testing | 135 | 15% | stratified_random | 101 | final_evaluation |

## 基线与评价

基线为 SynthBase，版本 1.4。基线预算和本文预算均为 12h，材料记录 same_budget=true；双方均使用 macro_f1、mean_and_standard_deviation、3 次重复和种子集合 11, 22, 33。本例没有性能数值，因此不作优劣结论。 <!-- baseline:B-MAIN -->

## 复现命令与限制

代码版本为 syn0001；环境为 Python 3.11.8; PyTorch 2.2.1; Ubuntu 22.04。数据访问记录为 local path materials/synthtab.csv recorded by the author; raw data are not bundled in this synthetic interface example。以下来自配置的命令仅作转写，本合成示例未执行这些科研命令。

### 训练复现

工作目录为 repository root，执行 `python train.py --config materials/config.yaml`。 <!-- command:R-TRAIN -->

### 验证复现

工作目录为 repository root，执行 `python evaluate.py --split validation --config materials/config.yaml`。 <!-- command:R-VALIDATION -->

### 测试复现

工作目录为 repository root，执行 `python evaluate.py --split test --config materials/config.yaml`。 <!-- command:R-TEST -->

### 限制与失效

当 required columns are absent from synthtab.csv 时，后果为 loading_stops_at_column_validation；该判断的适用范围是 applies_to_the_recorded_S-LOAD_check。 <!-- limitation:L-MISSING -->

本接口包存在具体限制：raw data are not bundled in this synthetic interface example，因此 recorded commands cannot be rerun from this interface example alone；该限制仅适用于 applies to the synthetic package, not a claim about the author's original environment。 <!-- limitation:L-DATA -->

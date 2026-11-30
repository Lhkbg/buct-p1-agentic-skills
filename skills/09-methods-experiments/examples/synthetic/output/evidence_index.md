# 证据索引

本索引列出计划中的原文摘录与定位；机器核对结果见 `qa_report.json`。摘录匹配不证明语义蕴含。

| 证据键 | 原文件 | 提取文本 | 定位 | 原文摘录 |
|---|---|---|---|---|
| plan.parameters[0].evidence[0] | materials/config.yaml | — | line=3 | model: logistic_regression |
| plan.parameters[1].evidence[0] | materials/config.yaml | — | line=4 | learning_rate: 0.001 |
| plan.parameters[2].evidence[0] | materials/config.yaml | — | line=5 | batch_size: 16 samples |
| plan.steps[0].evidence[0] | materials/train.log | — | line=2 | step=S-LOAD input=config.yaml and synthtab.csv operation=read_config_and_validate_columns output=validated_table decision=continue_if_required_columns_exist_otherwise_stop |
| plan.steps[0].evidence[1] | materials/train.py | — | line=15-20 | def validate_columns(columns): required = {"feature_1", "feature_2", "label"} missing = sorted(required - set(columns)) if missing: raise ValueError(json.dumps({"missing_columns": missing})) return True |
| plan.steps[1].evidence[0] | materials/dataset.md | — | line=3 | step=S-PREP input=validated_table operation=median_imputation_and_standardization output=preprocessed_features decision=fit_preprocessing_on_training_only_then_apply_to_validation_and_testing |
| plan.steps[2].evidence[0] | materials/train.log | — | line=4 | step=S-TRAIN input=preprocessed_training_features operation=fit_logistic_regression output=trained_model decision=select_checkpoint_by_validation_macro_f1 |
| plan.settings[0].hardware.evidence[0] | materials/train.log | — | line=1 | phase=training hardware=NVIDIA A100 80GB seeds=11,22,33 repeats=3 |
| plan.settings[0].software_versions.evidence[0] | materials/environment.txt | — | line=1 | software_versions=Python 3.11.8; PyTorch 2.2.1 |
| plan.settings[0].seed.evidence[0] | materials/train.log | — | line=1 | phase=training hardware=NVIDIA A100 80GB seeds=11,22,33 repeats=3 |
| plan.settings[0].repeats.evidence[0] | materials/train.log | — | line=1 | phase=training hardware=NVIDIA A100 80GB seeds=11,22,33 repeats=3 |
| plan.settings[1].hardware.evidence[0] | materials/train.log | — | line=3 | phase=validation hardware=NVIDIA A100 80GB seeds=11,22,33 repeats=3 |
| plan.settings[1].software_versions.evidence[0] | materials/environment.txt | — | line=1 | software_versions=Python 3.11.8; PyTorch 2.2.1 |
| plan.settings[1].seed.evidence[0] | materials/train.log | — | line=3 | phase=validation hardware=NVIDIA A100 80GB seeds=11,22,33 repeats=3 |
| plan.settings[1].repeats.evidence[0] | materials/train.log | — | line=3 | phase=validation hardware=NVIDIA A100 80GB seeds=11,22,33 repeats=3 |
| plan.settings[2].hardware.evidence[0] | materials/test.log | — | line=1 | phase=testing hardware=NVIDIA A100 80GB seeds=11,22,33 repeats=3 |
| plan.settings[2].software_versions.evidence[0] | materials/environment.txt | — | line=1 | software_versions=Python 3.11.8; PyTorch 2.2.1 |
| plan.settings[2].seed.evidence[0] | materials/test.log | — | line=1 | phase=testing hardware=NVIDIA A100 80GB seeds=11,22,33 repeats=3 |
| plan.settings[2].repeats.evidence[0] | materials/test.log | — | line=1 | phase=testing hardware=NVIDIA A100 80GB seeds=11,22,33 repeats=3 |
| plan.datasets[0].evidence[0] | materials/dataset.md | — | line=1 | dataset=SynthTab version=v1 total_count=900 rows |
| plan.datasets[0].version.evidence[0] | materials/dataset.md | — | line=1 | dataset=SynthTab version=v1 total_count=900 rows |
| plan.datasets[0].size.evidence[0] | materials/dataset.md | — | line=1 | dataset=SynthTab version=v1 total_count=900 rows |
| plan.datasets[0].splits[0].count.evidence[0] | materials/dataset.md | — | line=4 | split=training count=630 proportion=70% random_method=stratified_random split_seed=101 purpose=model_fitting |
| plan.datasets[0].splits[0].proportion.evidence[0] | materials/dataset.md | — | line=4 | split=training count=630 proportion=70% random_method=stratified_random split_seed=101 purpose=model_fitting |
| plan.datasets[0].splits[0].random_method.evidence[0] | materials/dataset.md | — | line=4 | split=training count=630 proportion=70% random_method=stratified_random split_seed=101 purpose=model_fitting |
| plan.datasets[0].splits[0].seed.evidence[0] | materials/dataset.md | — | line=4 | split=training count=630 proportion=70% random_method=stratified_random split_seed=101 purpose=model_fitting |
| plan.datasets[0].splits[1].count.evidence[0] | materials/dataset.md | — | line=5 | split=validation count=135 proportion=15% random_method=stratified_random split_seed=101 purpose=checkpoint_selection |
| plan.datasets[0].splits[1].proportion.evidence[0] | materials/dataset.md | — | line=5 | split=validation count=135 proportion=15% random_method=stratified_random split_seed=101 purpose=checkpoint_selection |
| plan.datasets[0].splits[1].random_method.evidence[0] | materials/dataset.md | — | line=5 | split=validation count=135 proportion=15% random_method=stratified_random split_seed=101 purpose=checkpoint_selection |
| plan.datasets[0].splits[1].seed.evidence[0] | materials/dataset.md | — | line=5 | split=validation count=135 proportion=15% random_method=stratified_random split_seed=101 purpose=checkpoint_selection |
| plan.datasets[0].splits[2].count.evidence[0] | materials/dataset.md | — | line=6 | split=testing count=135 proportion=15% random_method=stratified_random split_seed=101 purpose=final_evaluation |
| plan.datasets[0].splits[2].proportion.evidence[0] | materials/dataset.md | — | line=6 | split=testing count=135 proportion=15% random_method=stratified_random split_seed=101 purpose=final_evaluation |
| plan.datasets[0].splits[2].random_method.evidence[0] | materials/dataset.md | — | line=6 | split=testing count=135 proportion=15% random_method=stratified_random split_seed=101 purpose=final_evaluation |
| plan.datasets[0].splits[2].seed.evidence[0] | materials/dataset.md | — | line=6 | split=testing count=135 proportion=15% random_method=stratified_random split_seed=101 purpose=final_evaluation |
| plan.evaluation[0].metrics[0].statistic.evidence[0] | materials/test.log | — | line=2 | evaluation metric=macro_f1 statistic=mean_and_standard_deviation repeats=3 seeds=11,22,33 |
| plan.evaluation[0].metrics[0].repeats.evidence[0] | materials/test.log | — | line=2 | evaluation metric=macro_f1 statistic=mean_and_standard_deviation repeats=3 seeds=11,22,33 |
| plan.evaluation[0].metrics[0].seed_set.evidence[0] | materials/test.log | — | line=2 | evaluation metric=macro_f1 statistic=mean_and_standard_deviation repeats=3 seeds=11,22,33 |
| plan.baselines[0].evidence[0] | materials/baseline.md | — | line=1 | baseline=SynthBase version=1.4 baseline_budget=12h proposed_budget=12h same_budget=true |
| plan.baselines[0].version.evidence[0] | materials/baseline.md | — | line=1 | baseline=SynthBase version=1.4 baseline_budget=12h proposed_budget=12h same_budget=true |
| plan.baselines[0].same_budget.evidence[0] | materials/baseline.md | — | line=1 | baseline=SynthBase version=1.4 baseline_budget=12h proposed_budget=12h same_budget=true |
| plan.baselines[0].budget.evidence[0] | materials/baseline.md | — | line=1 | baseline=SynthBase version=1.4 baseline_budget=12h proposed_budget=12h same_budget=true |
| plan.baselines[0].metrics[0].statistic.evidence[0] | materials/baseline.md | — | line=2 | baseline_metric=macro_f1 statistic=mean_and_standard_deviation repeats=3 seeds=11,22,33 |
| plan.baselines[0].metrics[0].repeats.evidence[0] | materials/baseline.md | — | line=2 | baseline_metric=macro_f1 statistic=mean_and_standard_deviation repeats=3 seeds=11,22,33 |
| plan.baselines[0].metrics[0].seed_set.evidence[0] | materials/baseline.md | — | line=2 | baseline_metric=macro_f1 statistic=mean_and_standard_deviation repeats=3 seeds=11,22,33 |
| plan.reproducibility.code_version.evidence[0] | materials/config.yaml | — | line=2 | code_commit: syn0001 |
| plan.reproducibility.environment.evidence[0] | materials/environment.txt | — | line=1-2 | software_versions=Python 3.11.8; PyTorch 2.2.1 os=Ubuntu 22.04 |
| plan.reproducibility.data_access.evidence[0] | materials/dataset.md | — | line=2 | data_access=local path materials/synthtab.csv recorded by the author; raw data are not bundled in this synthetic interface example |
| plan.reproducibility.commands[0].command.evidence[0] | materials/config.yaml | — | line=9 | train_command: python train.py --config materials/config.yaml |
| plan.reproducibility.commands[1].command.evidence[0] | materials/config.yaml | — | line=10 | validation_command: python evaluate.py --split validation --config materials/config.yaml |
| plan.reproducibility.commands[2].command.evidence[0] | materials/config.yaml | — | line=11 | test_command: python evaluate.py --split test --config materials/config.yaml |
| plan.limitations[0].evidence[0] | materials/dataset.md | — | line=7 | limitation_scenario=required columns are absent from synthtab.csv expected_failure=loading_stops_at_column_validation scope=applies_to_the_recorded_S-LOAD_check |
| plan.limitations[1].evidence[0] | materials/dataset.md | — | line=2 | data_access=local path materials/synthtab.csv recorded by the author; raw data are not bundled in this synthetic interface example |

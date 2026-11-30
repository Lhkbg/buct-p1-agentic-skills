dataset=SynthTab version=v1 total_count=900 rows
data_access=local path materials/synthtab.csv recorded by the author; raw data are not bundled in this synthetic interface example
step=S-PREP input=validated_table operation=median_imputation_and_standardization output=preprocessed_features decision=fit_preprocessing_on_training_only_then_apply_to_validation_and_testing
split=training count=630 proportion=70% random_method=stratified_random split_seed=101 purpose=model_fitting
split=validation count=135 proportion=15% random_method=stratified_random split_seed=101 purpose=checkpoint_selection
split=testing count=135 proportion=15% random_method=stratified_random split_seed=101 purpose=final_evaluation
limitation_scenario=required columns are absent from synthtab.csv expected_failure=loading_stops_at_column_validation scope=applies_to_the_recorded_S-LOAD_check

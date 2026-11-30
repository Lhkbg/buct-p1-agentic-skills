# Explicitly synthetic minimum example

This is a generated two-column toy PDF for interface demonstration only. It is not an official case, expected benchmark answer, or quality claim. The generator refuses to overwrite an existing folder.

```bash
export SKILL_DIR=/path/to/this/package
python3 "$SKILL_DIR/examples/synthetic/make_input.py" ./synthetic-input
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input-dir ./synthetic-input --work-dir ./synthetic-work \
  --output-dir ./synthetic-output --ocr never
```

Read `./synthetic-output/parsed/*/document.json` and verify the first numbered heading's **actual** line ID/box against the generated preview. The accompanying `task-result.example.json` is an illustrative answer for this toy input. Copy it to a work file outside the package, update it if actual anchors differ, then finalize:

```bash
cp "$SKILL_DIR/examples/synthetic/task-result.example.json" ./synthetic-work/task_result.json
python3 "$SKILL_DIR/scripts/finalize_result.py" \
  ./synthetic-output/result.json ./synthetic-work/task_result.json \
  --status success --reason "SYNTHETIC example completed and evidence validated"
```

Expected shape only: `result.json` retains `case_id=synthetic-example-001`, the original two-key `output_contract`, top-level `answer` and `evidence`, `status`, `sources`, `uncertainty`, `documents`, and appended `change_records`; editable `document.md` and structured `document.json` live under `synthetic-output/parsed/`. No output is bundled in this package.

# Synthetic interface example; not a prepared official answer.
import json


def load_config(path):
    values = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if ":" in line:
                key, value = line.split(":", 1)
                values[key.strip()] = value.strip()
    return values


def validate_columns(columns):
    required = {"feature_1", "feature_2", "label"}
    missing = sorted(required - set(columns))
    if missing:
        raise ValueError(json.dumps({"missing_columns": missing}))
    return True

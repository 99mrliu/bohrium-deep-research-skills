# Configuration reference

Configuration is UTF-8 JSON. Pass it with `--config`, put an inline object in `case.cleaning` / `case.cleaning_config`, or set `case.cleaning_config` to a path. CLI `--config` takes precedence. Relative input paths resolve from the explicit config file directory; inline config resolves from the case directory.

## Top level

```json
{
  "input": {
    "path": "measurements.csv",
    "format": "delimited",
    "encoding": "utf-8-sig",
    "delimiter": ",",
    "table": "optional_sqlite_relation"
  },
  "missing_tokens": ["NA", "?"],
  "trim_for_matching": false,
  "rules": []
}
```

- `format`: `delimited` or `sqlite`; omitted format detects SQLite magic, otherwise delimited.
- `delimiter`: one character, or the string `tab`; extension supplies the default.
- `missing_tokens`: exact extra strings treated as missing by default. `NULL` is not a magic CSV token unless declared; actual SQLite null is always missing.
- `trim_for_matching`: global boolean, default false. It affects matching only, never silently trims output values.
- `rules`: ordered array. Omitting it activates two safe flag rules; an empty array activates none.

All selected columns must exist. `columns:["*"]` expands to all columns for safe default missing flags, but is forbidden for missing/drop and normalize. IDs default to rule position/type; explicit unique IDs matching `[A-Za-z0-9_.-]+` are recommended.

## Shared provenance

Every mutation/deletion (`normalize`, `drop`, `impute`, `clip`, `set_null`, including non-numeric drop/set-null) requires:

```json
{
  "source": "task.md section 2; data_dictionary.json field value.valid_range",
  "justification": "Why this exact action is authorized for this data"
}
```

Use actual inspected locations. These strings are preserved in resolved config; the engine does not pretend to verify their semantic validity.

## `normalize`

Explicit text mutations applied before/after other rules according to array position.

```json
{
  "id": "normalize_labels",
  "type": "normalize",
  "columns": ["group"],
  "operations": ["unicode_nfkc", "trim", "collapse_whitespace", "casefold"],
  "on_non_string": "ignore",
  "source": "task/dictionary locator",
  "justification": "Declared label-entry normalization"
}
```

Operations execute in their listed order. `trim` strips leading/trailing Unicode whitespace; `collapse_whitespace` also collapses internal whitespace runs; `casefold` is Unicode case folding; `unicode_nfkc` may change compatibility characters and therefore must never be an unstated default. `on_non_string` is `ignore` (default) or `flag`. Only actual differences become cell changes; non-string flags can affect a row without changing a cell.

## `type`

Validates without automatic coercion by default.

```json
{
  "id": "check_types",
  "type": "type",
  "types": {"replicate": "integer", "value": "number", "label": "text"},
  "action": "flag"
}
```

Types are `integer`, `number`, or `text`. Numeric parsing trims only for validation and requires finite values. Integer strings allow an optional sign; a finite float with integral value is also an integer. Empty/null values are left for missing rules. Actions are `flag` (default), `drop`, or `set_null`; invalid columns and counts enter the trace. There is no silent string-to-number conversion.

## `duplicates`

```json
{
  "id": "deduplicate_measurement",
  "type": "duplicates",
  "keys": ["sample_id", "replicate"],
  "keep": "first",
  "action": "drop",
  "source": "task/dictionary key declaration",
  "justification": "Why later duplicates are redundant"
}
```

`keys` defaults to `["*"]`; `keep` is `first` (default), `last`, or `none`; `action` is `flag` (default) or `drop`. See method.md for exact victim semantics.

## `missing`

```json
{
  "id": "required_value",
  "type": "missing",
  "columns": ["value"],
  "action": "drop",
  "source": "task/dictionary locator",
  "justification": "Why a missing value excludes this record"
}
```

Actions:

- `flag`: default; trace missing columns only.
- `drop`: explicit columns required; wildcard is refused.
- `set_null`: replace missing cells with typed null.
- `impute`: requires `strategy` and provenance.

Constant example:

```json
{
  "id": "fill_declared_covariate",
  "type": "missing",
  "columns": ["site"],
  "action": "impute",
  "strategy": "constant",
  "values": {"site": "not_recorded"},
  "source": "dictionary's explicit not_recorded category",
  "justification": "Use the declared category, not an inferred scientific value"
}
```

Use `"value": ...` instead of `values` for the same fill in every selected column. `mean`, `median`, and `mode` need no fill value but use only active eligible rows. Rule-level `missing_tokens` and `trim_for_matching` override global settings.

## `outliers`

Fixed data-dictionary bounds:

```json
{
  "id": "declared_range",
  "type": "outliers",
  "method": "bounds",
  "columns": ["value"],
  "min": 0,
  "max": 100,
  "action": "clip",
  "on_non_numeric": "flag",
  "source": "dictionary field value.valid_range",
  "justification": "Why clipping, rather than flagging or deletion, is requested"
}
```

Actions are `flag` (default), `drop`, `clip`, and `set_null`. `on_non_numeric` is `flag` (default), `drop`, or `set_null`. A missing value is not non-numeric for this rule.

Data-derived alternatives:

```json
{"type":"outliers", "method":"iqr", "columns":["value"], "k":1.5, "action":"flag"}
```

```json
{"type":"outliers", "method":"zscore", "columns":["value"], "threshold":3, "ddof":0, "action":"flag"}
```

Selecting these rules is explicit even though `k`, `threshold`, and `ddof` have documented computational defaults. Fitted parameters appear in rule details; flagging is preferable when the task does not authorize mutation/deletion.

## Priority example

```json
{
  "rules": [
    {"type":"normalize", "id":"01_labels", "columns":["group"], "operations":["trim"], "source":"dictionary", "justification":"declared entry whitespace"},
    {"type":"type", "id":"02_types", "types":{"value":"number"}, "action":"flag"},
    {"type":"duplicates", "id":"03_keys", "keys":["sample_id"], "keep":"first", "action":"drop", "source":"task", "justification":"declared unique key"},
    {"type":"missing", "id":"04_required", "columns":["value"], "action":"drop", "source":"task", "justification":"required response"},
    {"type":"outliers", "id":"05_range", "method":"bounds", "columns":["value"], "min":0, "action":"flag"}
  ]
}
```

This order means duplicates are selected after label normalization and before missing deletion; outlier parameters never use rows already dropped. Changing array order changes the result and is therefore part of the audited method, not an implementation detail.

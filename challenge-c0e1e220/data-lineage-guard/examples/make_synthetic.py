#!/usr/bin/env python3
"""Generate the labelled synthetic example; never uses official case data."""
from __future__ import annotations

import csv
import json
from pathlib import Path


def main() -> None:
    target = Path(__file__).resolve().parent / "generated_input"
    target.mkdir(parents=True, exist_ok=True)
    rows = [
        ["S001", "control", "10.1", "4.2", "north"],
        ["S002", "control", "11.0", "4.8", "north"],
        ["S003", "control", "9.8", "NA", "south"],
        ["S004", "control", "10.7", "5.1", "south"],
        ["S005", "control", "11.5", "4.5", "north"],
        ["S006", "control", "10.4", "4.9", "south"],
        ["S007", "control", "-999", "5.0", "north"],
        ["S008", "control", "10.9", "4.4", "south"],
        ["S009", "control", "12.0", "5.3", "north"],
        ["S010", "control", "11.2", "4.7", "south"],
        ["S011", "control", "9.9", "4.1", "north"],
        ["S012", "control", "28.0", "4.6", "south"],
        ["S013", "treatment", "12.2", "4.9", "north"],
        ["S014", "treatment", "12.8", "5.2", "south"],
        ["S015", "treatment", "11.9", "bad", "north"],
        ["S016", "treatment", "13.4", "5.5", "south"],
        ["S017", "treatment", "12.5", "5.0", "north"],
        ["S018", "treatment", "13.0", "5.4", "south"],
        ["S019", "treatment", "12.1", "4.8", "north"],
        ["S020", "treatment", "13.7", "5.8", "south"],
        ["S021", "treatment", "12.6", "5.1", "north"],
        ["S022", "treatment", "13.1", "5.3", "south"],
        ["S023", "treatment", "12.4", "5.2", "north"],
        ["S024", "treatment", "12.9", "5.6", "south"],
    ]
    # Exact duplicate: same full row, marked but retained.
    rows.append(rows[5].copy())
    # Key duplicate but not an exact duplicate: marked separately, retained.
    rows.append(["S006", "control", "10.6", "4.9", "south"])
    fields = ["sample_id", "cohort", "response_mg", "instrument_reading", "site"]
    for name, delimiter in (("measurements.csv", ","), ("audit_copy.tsv", "\t")):
        with (target / name).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, delimiter=delimiter, lineterminator="\n")
            writer.writerow(fields)
            writer.writerows(rows)
    case = {
        "case_id": "synthetic-lineage-demo",
        "synthetic_example": True,
        "data_files": [
            {"path": "measurements.csv", "role": "primary"},
            {"path": "audit_copy.tsv", "role": "cross-source audit copy"},
        ],
        "constraints": {
            "primary_source": "measurements.csv",
            "group_column": "cohort",
            "outcome_column": "response_mg",
            "key_columns": ["sample_id"],
            "missing_tokens": ["-999"],
            "duplicate_policy": "mark_only",
            "alpha": 0.05,
        },
        "data_dictionary": {
            "sample_id": {"role": "identifier", "description": "Synthetic specimen key; uniqueness must be audited."},
            "cohort": {"role": "group", "description": "Synthetic control/treatment label."},
            "response_mg": {"role": "outcome", "unit": "mg", "description": "Synthetic continuous response."},
            "instrument_reading": {"description": "Synthetic reading with deliberately unspecified unit."},
            "site": {"role": "covariate", "description": "Synthetic collection site."},
        },
        "output_contract": {
            "required_fields": [
                "case_id", "cleaning", "descriptive", "hypothesis_test", "effect_size",
                "confidence_interval", "interpretation", "limitations", "sources",
                "uncertainty", "change_records", "lineage_summary"
            ]
        },
    }
    (target / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (target / "task.md").write_text(
        "# 合成示例任务\n\n"
        "> **合成示例，仅用于现场演示，不是正式案例或正式答案。**\n\n"
        "审计 measurements.csv 与 audit_copy.tsv 的来源和一致性。按 cohort 比较 response_mg，"
        "报告描述统计、Welch 两组检验、均值差 95% CI、Hedges g、实际意义与因果边界。"
        "sample_id 是指定键；缺失、完全重复、键重复和 IQR 异常均须留痕。\n",
        encoding="utf-8",
    )
    print(f"Synthetic example inputs written to {target}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Synthetic report stage: backfill prose only from generated JSON evidence."""

import argparse
import json
import os
from pathlib import Path
import tempfile


def atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(dir=str(path.parent), prefix=".report-", text=True)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stats", required=True)
    parser.add_argument("--rules", required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    with Path(args.stats).open("r", encoding="utf-8") as handle:
        stats = json.load(handle)
    with Path(args.rules).open("r", encoding="utf-8") as handle:
        rules = json.load(handle)
    task = Path(args.task).read_text(encoding="utf-8").strip()
    if stats.get("synthetic") is not True or rules.get("synthetic") is not True:
        raise ValueError("报告只接受明确标记的 synthetic 输入")
    lines = [
        "# 合成多阶段分析报告",
        "",
        "**合成示例，不是正式案例或成绩。**",
        "",
        "## 任务",
        "",
        task,
        "",
        "## 清洗依据",
        "",
        "- 输入行数：%d；清洗后行数：%d。" % (rules["input_rows"], rules["output_rows"]),
        "- 去重记录：%s。" % (", ".join(rules["duplicates_removed"]) or "无"),
        "- 中位数填补记录：%s。" % (", ".join(rules["missing_imputed"]) or "无"),
        "",
        "## 描述统计",
        "",
        "| group | n | mean | median | min | max |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for group, values in sorted(stats["groups"].items()):
        lines.append(
            "| {group} | {n} | {mean} | {median} | {min} | {max} |".format(
                group=group, **values
            )
        )
    lines.extend(
        [
            "",
            "总体 n=%d，均值=%s，中位数=%s。"
            % (stats["overall"]["n"], stats["overall"]["mean"], stats["overall"]["median"]),
            "",
            "## 不确定性与边界",
            "",
            "- 本报告只做描述统计，没有做假设检验。",
            "- 所有数字来自 statistics.json；清洗口径来自 cleaning_rules.json。",
            "- 合成数据只用于验证 checkpoint 和恢复行为，不支持实际科研推断。",
            "",
        ]
    )
    atomic_text(Path(args.output), "\n".join(lines))
    print(json.dumps({"synthetic": True, "stage": "report"}, sort_keys=True))


if __name__ == "__main__":
    main()

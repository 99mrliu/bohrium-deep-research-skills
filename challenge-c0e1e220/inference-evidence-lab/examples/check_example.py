#!/usr/bin/env python3
"""合成示例：好例断言及报告方向篡改后的预期失败断言。"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-cards", type=int, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "completed", result["status"]
    assert len(result["analyses"]) == args.expected_cards
    assert result["cleaning"]["exact_duplicates_removed"] == 1
    assert result["cleaning"]["missing_group"] >= 1
    assert result["cleaning"]["missing_or_nonnumeric_outcome"] >= 2
    pairs = [c for c in result["analyses"] if c["analysis_role"] == "pairwise_primary"]
    assert pairs, "expected at least one pairwise Welch card"
    for card in result["analyses"]:
        estimate = card["estimate"]["value"]
        ci = card["confidence_intervals"]["estimate"]
        if ci is not None:
            assert ci["lower"] <= estimate <= ci["upper"]
        effect = card["effect_size"]["value"]
        eci = card["confidence_intervals"]["effect"]
        if eci is not None and effect is not None:
            assert eci["lower"] <= effect <= eci["upper"]
        raw_p = card["test"].get("p_value")
        adjusted = card["multiplicity"].get("p_adjusted")
        if raw_p is not None and adjusted is not None:
            assert raw_p <= adjusted + 1e-12
    positive = next(c for c in pairs if c["estimate"]["value"] > 0)
    assert positive["numeric_direction"] == "higher"
    print(f"PASS good-output assertions: {output}; cards={args.expected_cards}")

    # Tamper each available natural-language direction and refresh the report
    # hash, ensuring semantic direction—not just hashing—must fail in both ways.
    original_report = (output / "report.md").read_text(encoding="utf-8")
    tamper_directions = [("更高", "更低"), ("更低", "更高")]
    if args.expected_cards > 1:
        assert all(source in original_report for source, _ in tamper_directions), \
            "multi-group example must exercise both positive and negative directions"
    for source, replacement in tamper_directions:
        if source not in original_report:
            continue
        with tempfile.TemporaryDirectory(prefix=".tamper-check-", dir=output.parent) as tmp:
            tampered = Path(tmp) / "output"
            shutil.copytree(output, tampered)
            report_path = tampered / "report.md"
            report_path.write_text(original_report.replace(source, replacement, 1), encoding="utf-8")
            tampered_result_path = tampered / "result.json"
            tampered_result = json.loads(tampered_result_path.read_text(encoding="utf-8"))
            tampered_result["artifacts"]["report.md"]["sha256"] = hashlib.sha256(report_path.read_bytes()).hexdigest()
            tampered_result_path.write_text(json.dumps(tampered_result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            lint = Path(__file__).resolve().parents[1] / "scripts" / "evidence_lint.py"
            proc = subprocess.run([sys.executable, str(lint), "--output", str(tampered)],
                                  text=True, capture_output=True, check=False)
            combined = proc.stdout + proc.stderr
            assert proc.returncode != 0, f"tampered report unexpectedly passed lint: {source} -> {replacement}"
            assert "direction mismatch" in combined, combined
            print(f"PASS expected-failure assertion: {source} -> {replacement} report rejected by semantic lint")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

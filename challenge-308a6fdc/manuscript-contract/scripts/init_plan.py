#!/usr/bin/env python3
"""Initialize an Agent-editable delivery plan from case.output_contract."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from contract_common import (
    SCHEMA_VERSION,
    ContractError,
    load_json,
    safe_output_path,
    write_json,
)


def infer_paths(contract: dict[str, Any]) -> list[str]:
    candidates: list[Any] = []
    for key in ("deliverables", "artifacts", "files"):
        value = contract.get(key)
        if isinstance(value, list) and value:
            candidates = value
            break
    paths: list[str] = []
    for item in candidates:
        path: Any = item
        if isinstance(item, dict):
            path = item.get("path")
        if isinstance(path, str) and path.strip():
            paths.append(path)
    if not paths:
        paths = ["manuscript.md"]
    # Initialization must reject unsafe paths early, using a neutral root.
    for path in paths:
        safe_output_path(Path("/app/output"), path)
    return list(dict.fromkeys(paths))


def string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def media_type(path: str) -> str:
    suffix = Path(path).suffix.lower()
    if suffix in {".md", ".markdown"}:
        return "text/markdown"
    if suffix == ".json":
        return "application/json"
    if suffix == ".txt":
        return "text/plain"
    return "application/octet-stream"


def build_plan(case: dict[str, Any], task_path: Path) -> dict[str, Any]:
    if not isinstance(case, dict):
        raise ContractError("case.json must contain a JSON object")
    case_id = case.get("case_id")
    contract = case.get("output_contract")
    if not isinstance(case_id, str) or not case_id.strip():
        raise ContractError("case.json requires a non-empty string case_id")
    if not isinstance(contract, dict):
        raise ContractError("case.json requires an object output_contract")
    paths = infer_paths(contract)
    languages = string_list(contract.get("languages"))
    headings = string_list(contract.get("required_sections"))
    declarations = string_list(contract.get("required_declarations"))
    artifacts: list[dict[str, Any]] = []
    for index, path in enumerate(paths):
        artifacts.append(
            {
                "id": f"artifact-{index + 1}",
                "path": path,
                "role": "primary" if index == 0 else "secondary",
                "required": True,
                "media_type": media_type(path),
                "language": languages[index] if index < len(languages) else "",
                "min_words": None,
                "max_words": None,
                "require_single_h1": True,
                "required_headings": headings if index == 0 else [],
                "required_declarations": declarations if index == 0 else [],
            }
        )

    citation_style = contract.get("citation_style")
    numeric = (
        isinstance(citation_style, str)
        and "numeric" in citation_style.lower()
        and paths
        and media_type(paths[0]) == "text/markdown"
    )
    bilingual = len(paths) > 1 and len(languages) > 1
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "draft",
        "case_id": case_id,
        "task_path": str(task_path),
        "task_summary": "",
        "output_contract": contract,
        "plan_notes": [
            "Agent must replace this draft with a ready plan after reading task.md.",
            "Write the actual requested manuscript or structured deliverables, not an outline.",
            "Use output-relative paths and keep output_contract unchanged.",
            "Record bibliographic sources only; this plan is not an upstream evidence ledger.",
            "Set requires_binary_preview=false contracts to previews=[] when no preview is requested.",
        ],
        "artifacts": artifacts,
        "figures": [],
        "tables": [],
        "numeric_references": (
            [
                {
                    "artifact": "artifact-1",
                    "reference_heading": "参考文献",
                    "continuous": True,
                    "require_first_appearance_order": True,
                    "min_references": 1,
                }
            ]
            if numeric
            else []
        ),
        "bilingual": {
            "enabled": bilingual,
            "pairs": (
                [{"source": "artifact-1", "target": "artifact-2"}] if bilingual else []
            ),
            "retain_terms": [],
        },
        "previews": [],
        "manual_review": {"status": "pending", "reviewer": "", "notes": ""},
        "contract_values": {key: None for key in contract},
        "sources": [],
        "uncertainty": [],
        "delivery_gaps": [],
        "change_log": [],
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create /app/work/plan.json from case.output_contract; never writes the manuscript."
    )
    parser.add_argument("--case", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--task", type=Path, default=Path("/input/task.md"))
    parser.add_argument("--work", type=Path, default=Path("/app/work"))
    parser.add_argument(
        "--force", action="store_true", help="Replace an existing work/plan.json."
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        case = load_json(args.case)
        # Reading the task here catches a missing/unreadable input without generating content.
        from contract_common import read_utf8

        task = read_utf8(args.task)
        if not task.strip():
            raise ContractError(f"task file is empty: {args.task}")
        plan_path = args.work / "plan.json"
        if plan_path.exists() and not args.force:
            raise ContractError(f"{plan_path} already exists; edit it or pass --force")
        plan = build_plan(case, args.task)
        write_json(plan_path, plan)
    except ContractError as exc:
        print(f"initialization error: {exc}", file=sys.stderr)
        return 2
    print(f"initialized draft plan: {plan_path}")
    print("next: Agent edits plan.json and writes the actual artifacts before validation")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

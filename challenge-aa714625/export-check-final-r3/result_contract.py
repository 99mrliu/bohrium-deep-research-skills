"""Build the platform result.json from real artifacts and a dynamic contract."""
from __future__ import annotations

import json
from pathlib import Path


def _load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None


def discover_case(requirements_path: Path, cfg: dict) -> dict:
    """Prefer explicit fields, then a sibling case/input JSON, then the filename."""
    case = {}
    if isinstance(cfg.get("case"), dict):
        case.update(cfg["case"])
    for name in ("case.json", "input.json"):
        candidate = _load_json(requirements_path.parent / name)
        if isinstance(candidate, dict):
            case.update(candidate)
            break
    for key in ("case_id", "id", "output_contract", "result_contract"):
        if key in cfg:
            case[key] = cfg[key]
    return case


def _field_names(contract) -> list[str]:
    if isinstance(contract, list):
        names = []
        for item in contract:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict):
                value = item.get("name") or item.get("key") or item.get("field") or item.get("id")
                if isinstance(value, str):
                    names.append(value)
        return names
    if not isinstance(contract, dict):
        return []
    structural = {"required", "required_fields", "properties", "fields", "additionalProperties", "type", "$schema"}
    if isinstance(contract.get("fields"), (list, dict)):
        return _field_names(contract["fields"])
    if isinstance(contract.get("required_fields"), list):
        names = [name for name in contract["required_fields"] if isinstance(name, str)]
        if isinstance(contract.get("properties"), dict):
            names.extend(name for name in contract["properties"] if name not in names)
        names.extend(name for name in contract if name not in structural and name not in names)
        return names
    if isinstance(contract.get("required"), list) and isinstance(contract.get("properties"), dict):
        names = [name for name in contract["required"] if isinstance(name, str)]
        names.extend(name for name in contract["properties"] if name not in names)
        return names
    if isinstance(contract.get("properties"), dict):
        return list(contract["properties"])
    if isinstance(contract.get("required"), list):
        return [name for name in contract["required"] if isinstance(name, str)]
    return [name for name in contract if name not in structural]


def _lookup(mapping: dict, name: str):
    if name in mapping:
        return mapping[name]
    folded = name.replace("-", "_").lower()
    for key, value in mapping.items():
        if str(key).replace("-", "_").lower() == folded:
            return value
    return None


def _known_value(name: str, case_id: str, cfg: dict, report: dict, status: str,
                 requirements_path: Path):
    key = name.replace("-", "_").lower()
    checks = report.get("checks", {})
    if key in {"case_id", "caseid"}:
        return case_id
    if key in {"status", "state"}:
        return status
    if key in {"all_pass", "allpass"}:
        return bool(report.get("all_pass", False))
    if key in {"failed_checks", "failures"}:
        return [name for name, item in checks.items() if not item.get("pass", False)]
    if key in {"checks", "preflight_checks"}:
        return checks
    if key in {"figure_file", "figure", "artwork_file", "artwork", "export_file",
               "output_file", "figure_path", "artwork_path", "file"}:
        return cfg.get("file_name")
    if key in {"preflight_file", "preflight_json", "preflight", "preflight_report",
               "report_file", "report"}:
        return "preflight.json"
    if key in {"format", "file_format"}:
        return cfg.get("format")
    if key in checks and isinstance(checks[key], dict):
        return checks[key].get("measured")
    if key in {"requirements", "requirements_file", "requirements_json"}:
        return requirements_path.name
    if key in {"journal"}:
        return cfg.get("journal")
    return None


def build_result(requirements_path: Path, cfg: dict, report: dict,
                 status: str | None = None, output_dir: Path | None = None) -> dict:
    case = discover_case(requirements_path, cfg)
    case_id = case.get("case_id") or case.get("id") or requirements_path.stem
    if status is None:
        status = "complete" if report.get("all_pass") else "partial"
    contract = case.get("output_contract", case.get("result_contract"))
    names = _field_names(contract)
    if not names:
        result = {
            "case_id": case_id,
            "status": status,
            "artwork_file": cfg.get("file_name"),
            "preflight_file": "preflight.json",
            "all_pass": bool(report.get("all_pass", False)),
            "failed_checks": [name for name, item in report.get("checks", {}).items()
                              if not item.get("pass", False)],
        }
    else:
        result = {"case_id": case_id}
        for name in names:
            if name == "case_id":
                continue
            result[name] = _known_value(name, case_id, cfg, report, status, requirements_path)
        if "status" not in result and "state" not in result:
            result["status"] = status
        unknown = [name for name, value in result.items() if name != "case_id" and value is None]
        if unknown and status == "complete":
            result["status"] = "partial"
    # A declared file path is not complete unless it names a real nonempty artifact.
    if result.get("status") == "complete":
        output_dir = (output_dir or requirements_path.parent).resolve()
        for name, value in result.items():
            lowered = name.lower()
            if not isinstance(value, str) or not any(token in lowered for token in ("file", "figure", "artwork", "preflight", "report", "path")):
                continue
            candidate = (output_dir / value).resolve()
            try:
                candidate.relative_to(output_dir)
            except ValueError:
                result["status"] = "partial"
                break
            if not candidate.is_file() or candidate.stat().st_size == 0:
                result["status"] = "partial"
                break
    return result


def write_result(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")

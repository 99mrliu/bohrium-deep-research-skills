#!/usr/bin/env python3
"""Adapt actual artifacts to a case's dynamic output_contract, including honest partials."""
from __future__ import annotations

import argparse
import os
import re
import shutil
from pathlib import Path
from typing import Any

from PIL import Image

from raster_common import PlanError, dump_json, load_json


FILE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".json", ".csv", ".txt", ".md", ".svg", ".tif", ".tiff"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".svg", ".tif", ".tiff"}


def _looks_file(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and Path(value.strip()).suffix.lower() in FILE_EXTENSIONS


def infer_role(name: str, declared: str = "") -> str:
    key = re.sub(r"[^a-z0-9]+", "_", name.lower())
    extension = Path(declared).suffix.lower()
    if key == "case_id" or "case_identifier" in key:
        return "case_id"
    if key in ("complete", "success"):
        return "complete"
    if key in ("status", "state", "run_status") or key.endswith("_status"):
        return "status"
    if any(word in key for word in ("error", "limitation", "warning", "message", "reason")):
        return "errors"
    if any(word in key for word in ("pixel", "preservation", "non_target", "nontarget", "unchanged")):
        return "pixel_preservation"
    if any(word in key for word in ("audit", "label_check", "label_report", "verification", "labels_json", "text_check")):
        return "label_audit"
    if any(word in key for word in ("layout", "rendered_plan", "draw_plan")):
        return "plan"
    if "result" in key and extension == ".json":
        return "result"
    if extension in IMAGE_EXTENSIONS or any(word in key for word in ("image", "figure", "corrected_png", "output_png", "final_png")):
        return "image"
    return "unknown"


def _fallback_filename(role: str, name: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_") or "output"
    return {"image": "corrected.png", "label_audit": "label_audit.json", "pixel_preservation": "pixel_preservation.json", "plan": "plan.rendered.json"}.get(role, safe + ".json")


def _field(name: str, schema: Any = None, declared: Any = None, required: bool = True) -> dict[str, Any]:
    schema_dict = schema if isinstance(schema, dict) else {}
    declared_string = declared.strip() if _looks_file(declared) else ""
    if not declared_string:
        for candidate_key in ("path", "filename", "file", "output", "const", "default"):
            if _looks_file(schema_dict.get(candidate_key)):
                declared_string = schema_dict[candidate_key].strip()
                break
    role = infer_role(name, declared_string)
    if role == "unknown" and _looks_file(declared_string):
        role = "label_audit" if Path(declared_string).suffix.lower() == ".json" else "unknown"
    return {
        "name": name, "role": role, "required": required,
        "filename": declared_string or (_fallback_filename(role, name) if role in ("image", "label_audit", "pixel_preservation", "plan") else ""),
        "schema": schema_dict,
    }


def contract_fields(contract: Any) -> list[dict[str, Any]]:
    """Support direct filename maps, required-output lists, and JSON-Schema-like objects."""
    if not contract:
        return [_field(name, declared=filename) for name, filename in (
            ("corrected_image", "corrected.png"), ("label_audit", "label_audit.json"),
            ("pixel_preservation", "pixel_preservation.json"),
        )]
    fields: dict[str, dict[str, Any]] = {}

    def add(item: dict[str, Any]) -> None:
        if item["name"] not in fields or item["required"]:
            fields[item["name"]] = item

    def walk_list(items: list[Any], parent_required: bool = True) -> None:
        for index, entry in enumerate(items):
            if _looks_file(entry):
                name = Path(entry).stem
                add(_field(name, declared=entry, required=parent_required))
            elif isinstance(entry, dict):
                declared = next((entry[key] for key in ("path", "filename", "file", "output") if _looks_file(entry.get(key))), "")
                name = str(entry.get("name", entry.get("id", entry.get("key", Path(declared).stem if declared else f"output_{index}"))))
                add(_field(name, entry, declared, bool(entry.get("required", parent_required))))

    if isinstance(contract, list):
        walk_list(contract)
    elif isinstance(contract, dict):
        required_names = set(contract.get("required", [])) if isinstance(contract.get("required"), list) else set()
        if isinstance(contract.get("properties"), dict):
            for name, schema in contract["properties"].items():
                role = infer_role(name)
                required = name in required_names or role in ("image", "label_audit", "pixel_preservation")
                add(_field(name, schema, required=required))
        for special in ("required_outputs", "outputs", "files", "artifacts"):
            value = contract.get(special)
            if isinstance(value, list):
                walk_list(value)
            elif isinstance(value, dict):
                for name, entry in value.items():
                    if isinstance(entry, dict):
                        declared = next((entry[key] for key in ("path", "filename", "file", "output") if _looks_file(entry.get(key))), "")
                        add(_field(name, entry, declared, bool(entry.get("required", True))))
                    elif _looks_file(entry):
                        add(_field(name, declared=entry))
        if not fields:
            for name, entry in contract.items():
                if name in ("required", "additionalProperties", "$schema", "title", "description", "type"):
                    continue
                if _looks_file(entry):
                    add(_field(name, declared=entry, required=not required_names or name in required_names))
                elif isinstance(entry, dict) and (infer_role(name) != "unknown" or any(_looks_file(entry.get(key)) for key in ("path", "filename", "file", "output"))):
                    add(_field(name, entry, required=not required_names or name in required_names))
                elif isinstance(entry, str) and infer_role(name) != "unknown":
                    add(_field(name, entry, required=not required_names or name in required_names))
                elif name in required_names:
                    add(_field(name, entry, required=True))
    return list(fields.values())


def safe_destination(output_dir: str | Path, declared: str, fallback: str) -> tuple[Path, str]:
    value = declared or fallback
    path = Path(value)
    if path.is_absolute():
        path = Path(path.name)
        value = str(path)
    if ".." in path.parts or not path.name:
        raise PlanError(f"unsafe output path in output_contract: {declared!r}")
    root = Path(output_dir).resolve()
    destination = (root / path).resolve()
    if root != destination and root not in destination.parents:
        raise PlanError(f"output escapes result directory: {declared!r}")
    return destination, value


def _status_value(field: dict[str, Any] | None, complete: bool) -> str:
    desired = "complete" if complete else "partial"
    enum = field.get("schema", {}).get("enum", []) if field else []
    if isinstance(enum, list) and enum:
        if desired in enum:
            return desired
        if not complete:
            alternatives = ("failed", "incomplete", "error", "partial")
            honest = next((value for value in alternatives if value in enum), None)
            # An enum containing only success values cannot truthfully represent a
            # partial run. Keep the string type but never claim success.
            return honest if honest is not None else ""
        alternatives = ("success", "completed", "ok") if complete else ("failed", "incomplete", "error")
        return next((value for value in alternatives if value in enum), str(enum[0]))
    return desired


def _empty_for_schema(schema: dict[str, Any]) -> Any:
    if "const" in schema:
        return schema["const"]
    if "default" in schema:
        return schema["default"]
    return None


def _export_artifact(source: Path, destination: Path, role: str, artifacts: dict[str, str | Path]) -> None:
    """Copy or encode an artifact according to its declared extension."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    suffix = destination.suffix.lower()
    temporary = destination.with_name(destination.name + ".tmp")
    try:
        if role == "image" and suffix == ".svg":
            plan = artifacts.get("plan")
            pretext = artifacts.get("pretext")
            if not plan or not pretext:
                raise PlanError("editable SVG output requires rendered plan and pre-text image artifacts")
            from editable_svg import write_editable_svg
            write_editable_svg(plan, pretext, temporary)
        elif role == "image" and suffix in {".jpg", ".jpeg", ".webp", ".tif", ".tiff"}:
            with Image.open(source) as opened:
                opened.load()
                image = opened.copy()
                if suffix in {".jpg", ".jpeg"}:
                    if image.mode in {"RGBA", "LA"} or (image.mode == "P" and "transparency" in image.info):
                        rgba = image.convert("RGBA")
                        flattened = Image.new("RGB", rgba.size, "white")
                        flattened.paste(rgba, mask=rgba.getchannel("A"))
                        image = flattened
                    else:
                        image = image.convert("RGB")
                    image.save(temporary, format="JPEG", quality=95, subsampling=0, optimize=True)
                elif suffix == ".webp":
                    image.save(temporary, format="WEBP", lossless=True, quality=100)
                else:
                    image.save(temporary, format="TIFF", compression="tiff_lzw")
        else:
            if source.resolve() != destination.resolve():
                shutil.copyfile(source, temporary)
            else:
                return
        os.replace(temporary, destination)
    finally:
        if temporary.exists():
            temporary.unlink()


def write_result(
    case: dict[str, Any], output_dir: str | Path, artifacts: dict[str, str | Path],
    complete: bool, errors: list[str] | None = None,
) -> dict[str, Any]:
    messages = list(errors or [])
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    fields = contract_fields(case.get("output_contract"))
    by_name = {field["name"]: field for field in fields}
    result: dict[str, Any] = {}
    for field in fields:
        name, role = field["name"], field["role"]
        if role == "result":
            continue
        if role == "case_id":
            result[name] = str(case.get("case_id", "unknown"))
            continue
        if role in ("status", "complete", "errors"):
            continue  # Fill these after all missing-artifact errors are known.
        if role == "unknown":
            if field["required"]:
                result[name] = _empty_for_schema(field["schema"])
                messages.append(f"required output_contract field {name!r} has no honest automatic artifact mapping")
            continue
        source_value = artifacts.get(role)
        source = Path(source_value) if source_value else None
        if source and source.is_file():
            destination, result_value = safe_destination(output, field["filename"], _fallback_filename(role, name))
            try:
                _export_artifact(source, destination, role, artifacts)
                result[name] = result_value
            except (PlanError, OSError, ValueError) as error:
                destination.unlink(missing_ok=True)
                result[name] = "" if field["schema"].get("type") == "string" else None
                messages.append(f"required artifact {name!r} could not be exported as {result_value!r}: {error}")
        else:
            result[name] = "" if field["schema"].get("type") == "string" else None
            if field["required"]:
                messages.append(f"required artifact {name!r} ({role}) was not generated")
    effective_complete = bool(complete and not messages)
    for field in fields:
        name, role = field["name"], field["role"]
        if role == "status":
            result[name] = _status_value(field, effective_complete)
        elif role == "complete":
            result[name] = effective_complete
        elif role == "errors":
            result[name] = messages if field["schema"].get("type") != "string" else "; ".join(messages)
    # The challenge always requires case_id; preserve strict schemas when requested.
    result["case_id"] = str(case.get("case_id", "unknown"))
    if "status" not in by_name:
        result["status"] = "complete" if effective_complete else "partial"
    if not any(field["role"] == "errors" for field in fields):
        result["errors"] = messages
    if isinstance(case.get("output_contract"), dict) and case["output_contract"].get("additionalProperties") is False:
        allowed = set(case["output_contract"].get("properties", {})) | {"case_id"}
        result = {key: value for key, value in result.items() if key in allowed}
        result["case_id"] = str(case.get("case_id", "unknown"))
    dump_json(output / "result.json", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--image")
    parser.add_argument("--label-audit")
    parser.add_argument("--pixel-preservation")
    parser.add_argument("--pretext")
    parser.add_argument("--plan")
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--error", action="append", default=[])
    args = parser.parse_args()
    artifacts = {"image": args.image, "label_audit": args.label_audit, "pixel_preservation": args.pixel_preservation, "plan": args.plan, "pretext": args.pretext}
    artifacts = {key: value for key, value in artifacts.items() if value}
    result = write_result(load_json(args.case), args.output_dir, artifacts, not args.partial and not args.error, args.error)
    dump_json(Path(args.output_dir) / "result.json", result)
    print(f"Wrote {Path(args.output_dir) / 'result.json'} ({result.get('status', 'unknown')})")
    status_values = [value for key, value in result.items() if key in ("status", "state") or key.endswith("_status")]
    return 0 if any(value in ("complete", "success", "completed", "ok") for value in status_values) else 2


if __name__ == "__main__":
    raise SystemExit(main())

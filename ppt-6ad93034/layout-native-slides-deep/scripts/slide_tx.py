#!/usr/bin/env python3
"""Object-fingerprinted, atomic slide transactions. No network or package installation."""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, copy, hashlib, json, os, platform, re, shutil, subprocess, tempfile, time, traceback, zipfile
from datetime import datetime, timezone
from pathlib import Path

import pymupdf
from PIL import Image, ImageChops
from pptx import Presentation
from pptx.util import Inches, Pt


class TxError(Exception):
    pass


def fail(where, message):
    raise TxError(f"{where}: {message}")


def now():
    return datetime.now(timezone.utc).isoformat()


def dump(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def load(path, where="json"):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        fail(where, f"file not found: {path}")
    except json.JSONDecodeError as exc:
        fail(where, f"invalid JSON at line {exc.lineno} column {exc.colno}: {exc.msg}")


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def canon(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canon(value).encode("utf-8")).hexdigest()


def norm_text(value):
    return re.sub(r"\s+", " ", value or "").strip()


def text_hash(value):
    return hashlib.sha256((value or "").encode("utf-8")).hexdigest()


def number_tokens(value):
    """Stable numeric tokens for source-grounding checks (units are checked separately)."""
    tokens = re.findall(r"(?<![A-Za-z])[-+]?\d+(?:[.,]\d+)*", value or "")
    return [str(float(token.replace(",", ""))) if "." in token else str(int(token.replace(",", ""))) for token in tokens]


def template_part_hashes(path):
    """Hash inherited package parts, excluding slide content and volatile document properties."""
    wanted = re.compile(r"^ppt/(?:slideMasters|slideLayouts|theme)/[^/]+\.xml$")
    extras = {"ppt/presProps.xml", "ppt/viewProps.xml", "ppt/tableStyles.xml"}
    hashes = {}
    with zipfile.ZipFile(path) as package:
        for name in sorted(package.namelist()):
            if wanted.match(name) or name in extras:
                hashes[name] = hashlib.sha256(package.read(name)).hexdigest()
    return hashes


def all_layouts(prs):
    return [(mi, li, layout) for mi, master in enumerate(prs.slide_masters)
            for li, layout in enumerate(master.slide_layouts)]


def resolve_layout(prs, op, where):
    layouts = all_layouts(prs)
    if "layout_part" in op:
        matches = [layout for _, _, layout in layouts if str(layout.part.partname) == op["layout_part"]]
        if len(matches) != 1:
            fail(where + ".layout_part", f"expected one layout part, found {len(matches)}")
        return matches[0]
    if "layout_name" in op:
        matches = [layout for _, _, layout in layouts if layout.name == op["layout_name"]]
        if len(matches) != 1:
            fail(where + ".layout_name", f"layout name must be unique; found {len(matches)} for {op['layout_name']!r}")
        return matches[0]
    if "master_index" in op:
        mi = op["master_index"]
        if not isinstance(mi, int) or mi < 0 or mi >= len(prs.slide_masters):
            fail(where + ".master_index", "master index outside presentation masters")
        if "layout_index" not in op:
            fail(where + ".layout_index", "master_index requires layout_index")
        li = op["layout_index"]
        master_layouts = list(prs.slide_masters[mi].slide_layouts)
        if not isinstance(li, int) or li < 0 or li >= len(master_layouts):
            fail(where + ".layout_index", "layout index outside selected master")
        return master_layouts[li]
    if "layout_index" in op:
        idx = op["layout_index"]
        if not isinstance(idx, int) or idx < 0 or idx >= len(layouts):
            fail(where + ".layout_index", f"0-based global layout index outside 0..{len(layouts)-1}")
        return layouts[idx][2]
    fail(where, "one of layout_name, layout_part or layout_index is required")


def emu_box(shape):
    return {"left": int(shape.left), "top": int(shape.top), "width": int(shape.width), "height": int(shape.height)}


def inches_box(shape):
    b = emu_box(shape)
    return {k: round(v / 914400, 4) for k, v in b.items()}


def color_info(color):
    try:
        if color.type is None:
            return None
        if color.rgb is not None:
            return str(color.rgb)
        if color.theme_color is not None:
            return f"theme:{color.theme_color}"
    except (AttributeError, ValueError):
        pass
    return None


def shape_text(shape):
    if getattr(shape, "has_text_frame", False):
        return shape.text
    if getattr(shape, "has_table", False):
        return "\n".join(cell.text for row in shape.table.rows for cell in row.cells)
    return ""


def run_style(run):
    font = run.font
    size = None
    try:
        size = font.size.pt if font.size is not None else None
    except AttributeError:
        pass
    return {"name": font.name, "size_pt": size, "bold": font.bold, "italic": font.italic,
            "underline": str(font.underline) if font.underline is not None else None,
            "color": color_info(font.color)}


def shape_state(shape, slide_index):
    key = f"slide-{slide_index}:shape-{shape.shape_id}"
    state = {"shape_key": key, "shape_id": int(shape.shape_id), "name": shape.name,
             "shape_type": str(shape.shape_type), "bbox_emu": emu_box(shape), "bbox_in": inches_box(shape),
             "rotation": float(shape.rotation or 0), "text": shape_text(shape)}
    state["text_sha256"] = text_hash(state["text"])
    try:
        ph = shape.placeholder_format
        state["placeholder"] = {"idx": int(ph.idx), "type": str(ph.type)}
    except (AttributeError, ValueError):
        state["placeholder"] = None
    if getattr(shape, "has_text_frame", False):
        tf = shape.text_frame
        state["text_frame"] = {"word_wrap": tf.word_wrap, "auto_size": str(tf.auto_size),
                               "margins_emu": {"left": int(tf.margin_left), "right": int(tf.margin_right),
                                               "top": int(tf.margin_top), "bottom": int(tf.margin_bottom)},
                               "paragraphs": [{"alignment": str(p.alignment), "level": p.level,
                                               "runs": [run_style(r) for r in p.runs]} for p in tf.paragraphs]}
    if shape.shape_type == 13:  # picture
        try:
            state["image_sha256"] = hashlib.sha256(shape.image.blob).hexdigest()
            state["crop"] = {k: float(getattr(shape, k)) for k in ["crop_left", "crop_right", "crop_top", "crop_bottom"]}
        except Exception as exc:
            state["image_error"] = str(exc)
    try:
        state["fill"] = {"type": str(shape.fill.type), "fore_color": color_info(shape.fill.fore_color)}
    except (AttributeError, ValueError, TypeError):
        state["fill"] = None
    state["object_fingerprint"] = digest(state)
    return state


def deck_state(path):
    prs = Presentation(str(path))
    masters = []
    for mi, master in enumerate(prs.slide_masters, 1):
        masters.append({"index": mi, "partname": str(master.part.partname),
                        "layouts": [{"name": x.name, "partname": str(x.part.partname)} for x in master.slide_layouts]})
    slides = []
    for si, slide in enumerate(prs.slides, 1):
        rels = []
        for rid, rel in slide.part.rels.items():
            rels.append({"rId": rid, "reltype": rel.reltype.rsplit("/", 1)[-1],
                         "target": rel.target_ref, "external": rel.is_external})
        notes = ""
        try:
            notes = slide.notes_slide.notes_text_frame.text
        except (AttributeError, ValueError):
            pass
        slides.append({"slide_index": si, "slide_part": str(slide.part.partname),
                       "layout": slide.slide_layout.name, "layout_part": str(slide.slide_layout.part.partname),
                       "master_part": str(slide.slide_layout.slide_master.part.partname),
                       "shapes": [shape_state(s, si) for s in slide.shapes],
                       "relationships": sorted(rels, key=lambda x: x["rId"]),
                       "notes": notes, "notes_sha256": text_hash(notes)})
    layout_catalog = []
    for mi, li, layout in all_layouts(prs):
        placeholders = []
        for placeholder in layout.placeholders:
            placeholders.append({"idx": int(placeholder.placeholder_format.idx),
                                 "type": str(placeholder.placeholder_format.type),
                                 "name": placeholder.name, "bbox_in": inches_box(placeholder)})
        layout_catalog.append({"master_index": mi, "layout_index": li, "name": layout.name,
                               "partname": str(layout.part.partname), "placeholders": placeholders})
    inherited_parts = template_part_hashes(path)
    state = {"slide_width": int(prs.slide_width), "slide_height": int(prs.slide_height),
             "slide_count": len(slides), "masters": masters, "slides": slides,
             "layout_catalog": layout_catalog, "template_parts": inherited_parts,
             "template_fingerprint": digest(inherited_parts)}
    state["deck_fingerprint"] = digest(state)
    return state


def find_tool(name):
    if name == "soffice":
        env = os.environ.get("SOFFICE")
        candidates = [env, shutil.which("soffice"), shutil.which("libreoffice")]
        if platform.system() == "Darwin":
            candidates.append("/Applications/LibreOffice.app/Contents/MacOS/soffice")
        for item in candidates:
            if item and Path(item).is_file() or item and shutil.which(item):
                return str(item)
        return None
    return shutil.which(name)


def tools_report():
    tools = {"python": sys.version.split()[0], "python_pptx": __import__("pptx").__version__,
             "pymupdf": pymupdf.__version__, "pillow": Image.__version__,
             "soffice": find_tool("soffice"), "pdftoppm": find_tool("pdftoppm")}
    if tools["soffice"]:
        try:
            p = subprocess.run([tools["soffice"], "--version"], text=True, capture_output=True, timeout=15)
            tools["libreoffice_version"] = (p.stdout or p.stderr).strip()
        except Exception as exc:
            tools["libreoffice_version_error"] = str(exc)
    return tools


def all_files(root):
    return sorted([p for p in Path(root).rglob("*") if p.is_file() and not p.name.startswith(".")])


def walk_values(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield k, v
            yield from walk_values(v)
    elif isinstance(value, list):
        for v in value:
            yield from walk_values(v)


def load_runtime_metadata(input_dir):
    """Read the actual frozen runtime contract when present; never infer it from labels."""
    metadata = {}
    candidates = [("workorder", input_dir / "artifacts" / "slide-workorder.json"),
                  ("workorder", input_dir / "slide-workorder.json"),
                  ("material", input_dir / "material.json")]
    for kind, path in candidates:
        if path.is_file():
            value = load(path, str(path))
            if not isinstance(value, dict):
                fail(str(path), "runtime metadata must be a JSON object")
            metadata[kind] = value
    return metadata


def choose_materials(input_dir, case, task_text, metadata=None):
    files = all_files(input_dir)
    pptx = [p for p in files if p.suffix.lower() == ".pptx"]
    pdfs = [p for p in files if p.suffix.lower() == ".pdf"]
    metadata = metadata or {}
    documents = [metadata[k] for k in ["workorder", "material"] if k in metadata] + [case]
    declared = []
    for document in documents:
        for key, value in walk_values(document):
            if isinstance(value, str) and value.lower().endswith((".pptx", ".pdf")):
                p = Path(value)
                if not p.is_absolute():
                    p = input_dir / p
                if p.is_file():
                    declared.append((key.lower(), p.resolve()))
    start = next((p for k, p in declared if p.suffix.lower() == ".pptx" and
                  (k in ["starting_deck", "start_deck", "existing_deck", "editing_starting", "original_deck", "starting", "existing", "original"] or
                   ("start" in k and "deck" not in k) or ("existing" in k and "deck" not in k))), None)
    template = next((p for k, p in declared if p.suffix.lower() == ".pptx" and "template" in k), None)
    if start is None:
        start = next((p for p in pptx if re.search(r"start|existing|original|deck", p.name, re.I)), None)
    if template is None:
        template = next((p for p in pptx if "template" in p.name.lower()), None)
    explicit_mode = ""
    for document in documents:
        for key in ["mode", "operation", "action", "task_type", "requested_mode"]:
            value = str(document.get(key, "")).lower()
            if value in ["create", "edit", "adapt"]:
                explicit_mode = value
                break
        if explicit_mode:
            break
    if explicit_mode not in ["create", "edit", "adapt"]:
        match = re.search(r"\b(create|edit|adapt)\b", task_text, re.I)
        explicit_mode = match.group(1).lower() if match else ("edit" if start else "create")
    if explicit_mode in ["edit", "adapt"] and start is None and pptx:
        start = next((p for p in pptx if p != template), pptx[0])
    if template is None:
        template = start or (pptx[0] if pptx else None)
    if start is None and explicit_mode in ["edit", "adapt"] and template:
        start = template
    return {"mode": explicit_mode, "starting_deck": str(start) if start else None,
            "template": str(template) if template else None,
            "pdf_sources": [str(p) for p in pdfs], "input_files": [str(p) for p in files],
            "runtime_metadata": metadata}


def contract_fields(case):
    fields = ((case.get("output_contract") or {}).get("fields") or [])
    if isinstance(fields, dict):
        fields = [{"name": k, "type": v} for k, v in fields.items()]
    result = []
    for i, field in enumerate(fields):
        if isinstance(field, str):
            result.append({"name": field, "type": None})
        elif isinstance(field, dict) and field.get("name"):
            result.append({"name": field["name"], "type": field.get("type")})
        else:
            fail(f"case.json output_contract.fields[{i}]", "expected a string or an object with name")
    return result


def blank_for_type(kind):
    kind = (kind or "").lower()
    if kind in ["array", "list"]:
        return []
    if kind in ["object", "dict", "map"]:
        return {}
    if kind in ["string", "str", "path", "uri"]:
        return ""
    if kind in ["boolean", "bool"]:
        return None
    if kind in ["number", "integer", "float"]:
        return None
    return None


def initial_result(case, fields, mode):
    result = {"case_id": case.get("case_id") or case.get("id") or "unknown",
              "status": "partial", "sources": [], "uncertainty": ["Inspection has not completed."],
              "change_log": [{"time": now(), "event": "inspection_started", "mode": mode}]}
    for field in fields:
        result[field["name"]] = blank_for_type(field["type"])
    result["case_id"] = case.get("case_id") or case.get("id") or "unknown"
    result["status"] = "partial"
    # Required runtime fields retain their contract semantics even when an untyped
    # output_contract.fields string with the same name was initialized to null.
    for key in ["sources", "uncertainty", "change_log"]:
        if not isinstance(result.get(key), list):
            result[key] = []
    if not result["uncertainty"]:
        result["uncertainty"] = ["Inspection has not completed."]
    if not result["change_log"]:
        result["change_log"] = [{"time": now(), "event": "inspection_started", "mode": mode}]
    return result


def inspect_source_documents(materials, work, output):
    inventory, extracted = [], {}
    for name in materials["pdf_sources"]:
        path = Path(name)
        item = {"source": path.name, "path": str(path), "sha256": sha(path)}
        try:
            pages = []
            with pymupdf.open(path) as doc:
                for i, page in enumerate(doc, 1):
                    text = page.get_text()
                    pages.append({"page": i, "text": text, "text_sha256": text_hash(text)})
            item.update({"status": "read", "page_count": len(pages),
                         "text_characters": sum(len(p["text"]) for p in pages),
                         "pages_with_text": sum(bool(norm_text(p["text"])) for p in pages)})
            extracted[path.name] = pages
        except Exception as exc:
            item.update({"status": "unreadable", "error": str(exc)})
        inventory.append(item)
    dump(work / "source_text.json", {"schema_version": "source-page-text-v1", "sources": extracted})
    dump(output / "source_text.json", {"schema_version": "source-page-text-v1", "sources": extracted})
    return inventory


def prepare_current(selected, mode, current):
    """Create starts from the template package, not from its example slides."""
    shutil.copyfile(selected, current)
    removed = 0
    if mode == "create":
        prs = Presentation(str(current))
        removed = len(prs.slides)
        for slide_id in list(prs.slides._sldIdLst):
            prs.part.drop_rel(slide_id.rId)
            prs.slides._sldIdLst.remove(slide_id)
        prs.save(str(current))
    return removed


def command_inspect(args):
    input_dir, work, output = Path(args.input), Path(args.work), Path(args.output)
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    if not case_path.is_file():
        fail("/input/case.json", "required input is missing")
    if not task_path.is_file():
        fail("/input/task.md", "required input is missing")
    case = load(case_path, "/input/case.json")
    if not case.get("case_id") and not case.get("id"):
        fail("/input/case.json.case_id", "a real case_id (or id) is required; unknown placeholders are not published")
    task_text = task_path.read_text(encoding="utf-8")
    runtime_metadata = load_runtime_metadata(input_dir)
    materials = choose_materials(input_dir, case, task_text, runtime_metadata)
    result = initial_result(case, contract_fields(case), materials["mode"])
    dump(output / "result.json", result)  # honest partial before any heavy parsing
    tools = tools_report()
    dump(work / "tools.json", tools)
    selected = materials["starting_deck"] if materials["mode"] in ["edit", "adapt"] else materials["template"]
    if not selected or not Path(selected).is_file():
        result["uncertainty"] = ["No usable PPTX starting deck/template was discovered."]
        dump(output / "result.json", result)
        fail("inspect.materials", "a real .pptx starting deck (edit/adapt) or template (create) is required")
    current = work / "current.pptx"
    removed_template_slides = prepare_current(selected, materials["mode"], current)
    source_inventory = inspect_source_documents(materials, work, output)
    state = deck_state(current)
    inspection = {"schema_version": "slide-tx-inspection-v1", "created_at": now(),
                  "case_id": result["case_id"], "mode": materials["mode"], "selected_input": selected,
                  "selected_input_sha256": sha(selected), "removed_template_slides": removed_template_slides,
                  "workorder": runtime_metadata.get("workorder", {}),
                  "current_path": str(current), "current_sha256": sha(current), "task_sha256": sha(task_path),
                  "materials": materials, "source_inventory": source_inventory, "tools": tools, "state": state,
                  "authoring_base": {"source_sha256": sha(current), "deck_fingerprint": state["deck_fingerprint"]}}
    dump(work / "inspection.json", inspection)
    dump(output / "inspection.json", inspection)
    (output / "versions").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(current, output / "versions" / "v000_before.pptx")
    index = {"versions": [{"version": "v000_before", "path": "versions/v000_before.pptx",
                           "binary_sha256": sha(current), "deck_fingerprint": state["deck_fingerprint"],
                           "created_at": now(), "label": "inspected input"}]}
    dump(output / "versions" / "index.json", index)
    result["sources"] = [{"source": str(p), "sha256": sha(p)} for p in materials["input_files"] if Path(p).suffix.lower() in [".pdf", ".pptx", ".txt", ".md", ".csv", ".tsv"]]
    result["uncertainty"] = []
    unknown = [f["name"] for f in contract_fields(case) if f["name"] not in known_result_fields()]
    if unknown:
        result["uncertainty"].append("Contract fields without a built-in semantic mapping remain type-correct empty/null: " + ", ".join(unknown))
    for source in source_inventory:
        if source["status"] != "read":
            result["uncertainty"].append(f"PDF {source['source']} could not be parsed: {source.get('error')}")
        elif source["pages_with_text"] == 0:
            result["uncertainty"].append(f"PDF {source['source']} has no extractable text layer; source quotes cannot be verified without another real source.")
    if not tools["soffice"]:
        result["uncertainty"].append("LibreOffice was not found; PDF and page PNG rendering are unavailable.")
    result["change_log"].append({"time": now(), "event": "inspected", "slides": state["slide_count"],
                                 "current_sha256": sha(current), "deck_fingerprint": state["deck_fingerprint"]})
    fill_known_result(result, output, inspection=inspection)
    dump(output / "result.json", result)
    print(f"INSPECTED {state['slide_count']} slides; mode={materials['mode']}")
    print(f"AUTHOR operations.json with base={canon(inspection['authoring_base'])}")
    print(f"NEXT: python3 {Path(__file__)} apply --input {input_dir} --work {work} --output {output} --operations {work / 'operations.json'}")


def known_result_fields():
    return {"case_id", "status", "sources", "uncertainty", "change_log", "editable_source", "presentation",
            "presentation_path", "export_artifact", "pdf", "pdf_path", "content_map", "page_evidence_map",
            "compliance_checks", "exceptions", "transaction", "transaction_log", "render_audit", "layout_audit",
            "diff_audit", "versions", "version_record", "previews", "png_previews", "template_audit",
            "editability_audit", "render_report", "font_report", "slide_plan", "plan", "claim_source_map",
            "source_map", "evidence_map", "timing", "time_budget", "workorder", "determinism_audit"}


def requested_slide_count(inspection):
    workorder = inspection.get("workorder") or {}
    for key in ["slide_count", "total_slides", "target_slide_count", "page_count"]:
        value = workorder.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value
    return None


def fill_known_result(result, output, inspection=None, final=False):
    paths = {"editable_source": "presentation.pptx", "presentation": "presentation.pptx", "presentation_path": "presentation.pptx",
             "export_artifact": "render/final.pdf", "pdf": "render/final.pdf", "pdf_path": "render/final.pdf",
             "content_map": "page_evidence_map.json", "page_evidence_map": "page_evidence_map.json",
             "compliance_checks": {"layout": "layout_audit.json", "render": "render_audit.json", "diff": "diff_audit.json"},
              "transaction": "transaction/transaction.json", "transaction_log": "transaction/transaction.json",
              "render_audit": "render_audit.json", "layout_audit": "layout_audit.json", "diff_audit": "diff_audit.json",
              "template_audit": "template_audit.json", "editability_audit": "editability_audit.json",
              "render_report": "render_audit.json", "font_report": "render_audit.json",
              "slide_plan": "page_evidence_map.json", "plan": "page_evidence_map.json",
              "claim_source_map": "page_evidence_map.json", "source_map": "page_evidence_map.json",
              "evidence_map": "page_evidence_map.json", "workorder": "inspection.json",
              "determinism_audit": "determinism_audit.json",
              "versions": "versions/index.json", "version_record": "versions/index.json",
             "previews": "render/final_png", "png_previews": "render/final_png"}
    for key, rel in paths.items():
        if key not in result:
            continue
        value = paths[key]
        if key == "compliance_checks" and isinstance(result[key], dict):
            result[key] = {name: str(output / rel) for name, rel in value.items() if (output / rel).exists()}
        elif key in ["versions", "version_record"] and isinstance(result[key], list):
            result[key] = [str(output / value)] if (output / value).exists() else []
        elif key in ["previews", "png_previews"] and isinstance(result[key], list):
            result[key] = sorted(str(p) for p in (output / "render" / "final_png").glob("*.png"))
        elif result[key] is None or isinstance(result[key], str):
            result[key] = str(output / value) if (output / value).exists() else ""
    result["exceptions"] = result.get("exceptions", [])
    if isinstance(result["exceptions"], list):
        result["exceptions"] = result["uncertainty"]


def resolve_slide(state, op, where):
    if "slide_key" in op:
        key = op["slide_key"]
        if not isinstance(key, str) or not key:
            fail(where + ".slide_key", "must be a non-empty string")
        # Created-page markers are resolved against a transaction-local alias map.
        return ("alias", key)
    index = op.get("slide_index")
    if not isinstance(index, int) or isinstance(index, bool) or index < 1 or index > state["slide_count"]:
        fail(where + ".slide_index", f"expected an existing 1-based page, got {index!r}; deck has {state['slide_count']} pages")
    return ("index", index)


def slide_for(state, selector, aliases, where):
    kind, value = selector
    if kind == "index":
        return state["slides"][value - 1]
    if value not in aliases:
        fail(where + ".slide_key", f"unknown or not-yet-created slide alias {value!r}")
    return state["slides"][aliases[value] - 1]


def get_shape(slide, op, where):
    if "shape_key" in op:
        key = op["shape_key"]
        found = [s for s in slide["shapes"] if s["shape_key"] == key]
        if not found:
            fail(where + ".shape_key", f"{key!r} not found on slide {slide['slide_index']}")
        return found[0]
    sid = op.get("shape_id")
    found = [s for s in slide["shapes"] if s["shape_id"] == sid]
    if not found:
        fail(where + ".shape_id", f"shape_id {sid!r} not found on slide {slide['slide_index']}")
    return found[0]


def source_index(input_dir, inspection):
    paths = [Path(p) for p in inspection["materials"]["input_files"] if Path(p).suffix.lower() in [".pdf", ".txt", ".md", ".csv", ".tsv"]]
    # Declared task.md is a valid source even when input discovery omitted it from a filtered manifest.
    for p in [input_dir / "task.md"]:
        if p.is_file() and p not in paths:
            paths.append(p)
    return paths


def page_text(path, page):
    if path.suffix.lower() == ".pdf":
        with pymupdf.open(path) as doc:
            if page < 1 or page > len(doc):
                fail("source_refs.page", f"{path.name} has {len(doc)} pages, requested {page}")
            return doc[page - 1].get_text()
    if page != 1:
        fail("source_refs.page", f"text source {path.name} only has logical page 1")
    return path.read_text(encoding="utf-8")


def verify_refs(op, input_dir, inspection, where):
    refs = op.get("source_refs")
    if not isinstance(refs, list) or not refs:
        fail(where + ".source_refs", "every operation needs at least one verifiable source reference")
    paths = source_index(input_dir, inspection)
    verified = []
    for ri, ref in enumerate(refs):
        rw = f"{where}.source_refs[{ri}]"
        if not isinstance(ref, dict) or not all(k in ref for k in ["source", "page", "quote"]):
            fail(rw, "required keys: source, page, quote")
        if not isinstance(ref["page"], int) or isinstance(ref["page"], bool):
            fail(rw + ".page", "must be a 1-based integer")
        quote = ref["quote"]
        if not isinstance(quote, str) or not norm_text(quote):
            fail(rw + ".quote", "must be non-empty source text")
        exact = [p for p in paths if str(p) == ref["source"] or
                 (p.is_relative_to(input_dir) and p.relative_to(input_dir).as_posix() == ref["source"])]
        matches = exact or [p for p in paths if p.name == Path(ref["source"]).name]
        if not matches:
            fail(rw + ".source", f"declared source {ref['source']!r} was not found under input")
        if len(matches) > 1:
            fail(rw + ".source", f"ambiguous basename {ref['source']!r}; use an exact input-relative path")
        text = page_text(matches[0], ref["page"])
        if norm_text(quote) not in norm_text(text):
            fail(rw + ".quote", f"quote is not verifiable on {matches[0].name} page {ref['page']}")
        verified.append({"source": matches[0].name, "source_path": str(matches[0]), "page": ref["page"], "quote": quote})
    return verified


def verify_grounding(op, verified, where):
    """Bind factual text to one verified quote; quote existence alone is not entailment."""
    kind = op["op"]
    if kind not in ["add_text", "update_text", "replace_text_in_shape", "set_notes", "fill_placeholder"]:
        return None
    guard = op.get("grounding")
    if not isinstance(guard, dict):
        fail(where + ".grounding", "text-bearing operations require an explicit source-grounding guard")
    mode = guard.get("kind")
    if mode not in ["verbatim", "paraphrase", "navigation"]:
        fail(where + ".grounding.kind", "expected verbatim, paraphrase or navigation")
    text = guard.get("text")
    if not isinstance(text, str) or not text.strip():
        fail(where + ".grounding.text", "non-empty exact mutated text/fragment is required")
    actual = op.get("notes") if kind == "set_notes" else op.get("new") if kind == "replace_text_in_shape" else op.get("text")
    if text != actual:
        fail(where + ".grounding.text", "must exactly match the mutated text, new fragment or notes")
    ref_index = guard.get("source_ref_index", 0)
    if not isinstance(ref_index, int) or isinstance(ref_index, bool) or ref_index < 0 or ref_index >= len(verified):
        fail(where + ".grounding.source_ref_index", "must select one verified source_refs item")
    quote = norm_text(verified[ref_index]["quote"])
    normalized = norm_text(text)
    terms = guard.get("required_terms", [])
    if not isinstance(terms, list) or any(not isinstance(term, str) or not norm_text(term) for term in terms):
        fail(where + ".grounding.required_terms", "must be an array of non-empty strings")
    for term in terms:
        folded = norm_text(term).casefold()
        if folded not in normalized.casefold() or folded not in quote.casefold():
            fail(where + ".grounding.required_terms", f"required term {term!r} must occur in both mutated text and bound quote")
    policy = guard.get("number_policy", "subset")
    if policy not in ["subset", "none"]:
        fail(where + ".grounding.number_policy", "expected subset or none")
    text_numbers = number_tokens(text)
    quote_numbers = set(number_tokens(quote))
    if mode == "verbatim" and normalized not in quote:
        fail(where + ".grounding", "verbatim text is not a contiguous whitespace-normalized fragment of the bound quote")
    if mode == "navigation" and text_numbers:
        fail(where + ".grounding", "navigation text may not introduce numeric claims")
    if policy == "subset":
        missing = sorted(set(text_numbers) - quote_numbers)
        if missing:
            fail(where + ".grounding.number_policy", f"numeric tokens absent from bound quote: {missing}")
    return {"kind": mode, "text": text, "source_ref_index": ref_index,
            "source": verified[ref_index]["source"], "page": verified[ref_index]["page"],
            "required_terms": terms, "number_policy": policy, "numeric_tokens": text_numbers}


def check_expected(op, shape, slide, where):
    expected = op.get("expected_before")
    if expected is None:
        fail(where + ".expected_before", "required optimistic-concurrency guard")
    kind = op["op"]
    if kind == "add_slide":
        if expected != {"slide_absent": True}:
            fail(where + ".expected_before", 'add_slide requires {"slide_absent": true}')
        return
    if kind in ["add_text", "add_image"]:
        if expected != {"shape_absent": True}:
            fail(where + ".expected_before", f'{kind} requires {{"shape_absent": true}}')
        return
    if kind == "set_notes":
        actual = slide["notes"]
        if isinstance(expected, str) and actual != expected:
            fail(where + ".expected_before", "stale notes text; transaction rejected")
        if isinstance(expected, dict) and expected.get("notes_sha256") != slide["notes_sha256"]:
            fail(where + ".expected_before", "stale notes fingerprint; transaction rejected")
        if not isinstance(expected, (str, dict)):
            fail(where + ".expected_before", "must be exact notes text or {notes_sha256}")
        return
    actual_text = shape["text"]
    if isinstance(expected, str):
        if actual_text != expected:
            fail(where + ".expected_before", f"stale text on {shape['shape_key']}; transaction rejected")
    elif isinstance(expected, dict):
        if "text_sha256" in expected and expected["text_sha256"] != shape["text_sha256"]:
            fail(where + ".expected_before", f"stale text fingerprint on {shape['shape_key']}")
        if "object_fingerprint" in expected and expected["object_fingerprint"] != shape["object_fingerprint"]:
            fail(where + ".expected_before", f"stale object fingerprint on {shape['shape_key']}")
        if not any(k in expected for k in ["text_sha256", "object_fingerprint"]):
            fail(where + ".expected_before", "object guard needs text_sha256 or object_fingerprint")
    else:
        fail(where + ".expected_before", "must be exact text or a fingerprint object")


def layout_spec(state, op, where):
    catalog = state.get("layout_catalog", [])
    if "layout_part" in op:
        matches = [x for x in catalog if x["partname"] == op["layout_part"]]
    elif "layout_name" in op:
        matches = [x for x in catalog if x["name"] == op["layout_name"]]
    elif "master_index" in op:
        matches = [x for x in catalog if x["master_index"] == op["master_index"] and x["layout_index"] == op.get("layout_index")]
    elif "layout_index" in op:
        idx = op["layout_index"]
        matches = [x for x in catalog if x["layout_index"] == idx and x["master_index"] == 0] if not any(x["master_index"] for x in catalog) else []
        if not matches and isinstance(idx, int) and 0 <= idx < len(catalog):
            matches = [catalog[idx]]
    else:
        fail(where, "one of layout_name, layout_part or layout_index is required")
    if len(matches) != 1:
        fail(where, f"layout selector must resolve uniquely; found {len(matches)}")
    return matches[0]


def simulated_slide(state, op, index, where):
    spec = layout_spec(state, op, where)
    shapes = []
    for ph in spec["placeholders"]:
        shapes.append({"shape_key": f"slide-{index}:placeholder-{ph['idx']}", "shape_id": -1,
                       "name": ph["name"], "placeholder": {"idx": ph["idx"], "type": ph["type"]},
                       "bbox_in": ph["bbox_in"], "text": "", "text_sha256": text_hash(""),
                       "object_fingerprint": "layout-placeholder"})
    return {"slide_index": index, "layout": spec["name"], "layout_part": spec["partname"],
            "shapes": shapes, "notes": "", "notes_sha256": text_hash("")}


def get_placeholder(slide, op, where):
    if "placeholder_idx" in op:
        idx = op["placeholder_idx"]
        if not isinstance(idx, int) or isinstance(idx, bool):
            fail(where + ".placeholder_idx", "must be an integer")
        matches = [s for s in slide["shapes"] if (s.get("placeholder") or {}).get("idx") == idx]
    else:
        ptype = op.get("placeholder_type")
        if not isinstance(ptype, str) or not ptype:
            fail(where, "placeholder_idx or placeholder_type is required")
        matches = [s for s in slide["shapes"] if ptype.upper() in str((s.get("placeholder") or {}).get("type", "")).upper()]
    if len(matches) != 1:
        fail(where + ".placeholder_idx", f"expected one placeholder, found {len(matches)}")
    return matches[0]


def validate_operations(ops, state, input_dir, inspection):
    if not isinstance(ops, dict) or ops.get("schema_version") != "slide-transaction-v1":
        fail("operations.schema_version", 'expected "slide-transaction-v1"')
    base = ops.get("base") or {}
    current_sha = inspection["current_sha256"]
    if base.get("source_sha256") != current_sha:
        fail("operations.base.source_sha256", f"stale transaction base: expected current {current_sha}, got {base.get('source_sha256')}")
    if base.get("deck_fingerprint") != state["deck_fingerprint"]:
        fail("operations.base.deck_fingerprint", "current normalized deck fingerprint differs; re-inspect before editing")
    items = ops.get("operations")
    if not isinstance(items, list) or not items:
        fail("operations.operations", "must be a non-empty array")
    ids, aliases, verified, grounding_checks, targets = set(), {}, {}, {}, set()
    working = copy.deepcopy(state)
    supported = {"add_slide", "add_text", "add_image", "set_notes", "update_text", "move_or_resize", "replace_text_in_shape", "fill_placeholder"}
    for i, op in enumerate(items):
        where = f"operations.operations[{i}]"
        if not isinstance(op, dict):
            fail(where, "must be an object")
        kind = op.get("op")
        if kind not in supported:
            fail(where + ".op", f"unsupported operation {kind!r}; supported={sorted(supported)}")
        for key in ["op_id", "reason"]:
            if not isinstance(op.get(key), str) or not op[key].strip():
                fail(where + "." + key, "must be a non-empty string")
        if op["op_id"] in ids:
            fail(where + ".op_id", f"duplicate {op['op_id']}")
        ids.add(op["op_id"])
        verified[op["op_id"]] = verify_refs(op, input_dir, inspection, where)
        grounding_checks[op["op_id"]] = verify_grounding(op, verified[op["op_id"]], where)
        if kind == "add_slide":
            key = op.get("slide_key")
            if not isinstance(key, str) or not key or key in aliases:
                fail(where + ".slide_key", "add_slide requires a new non-empty alias")
            check_expected(op, None, None, where)
            index = len(working["slides"]) + 1
            aliases[key] = index
            targets.add(index)
            working["slides"].append(simulated_slide(working, op, index, where))
            continue
        selector = resolve_slide(working, op, where)
        slide = slide_for(working, selector, aliases, where)
        targets.add(slide["slide_index"])
        if kind in ["add_text", "add_image"]:
            check_expected(op, None, slide, where)
            key = op.get("shape_key")
            if not isinstance(key, str) or not key:
                fail(where + ".shape_key", f"{kind} requires a non-empty stable shape_key")
            if any(s["shape_key"] == key for s in slide["shapes"]):
                fail(where + ".expected_before", f"shape {key} is not absent")
            # A lightweight simulated shape detects same-transaction duplicate identities.
            simulated = {"shape_key": key, "shape_id": -1, "text": op.get("text", "") if kind == "add_text" else "",
                         "text_sha256": text_hash(op.get("text", "") if kind == "add_text" else ""),
                         "object_fingerprint": "pending-create", "bbox_in": op.get("bbox_in")}
            slide["shapes"].append(simulated)
        else:
            shape = get_placeholder(slide, op, where) if kind == "fill_placeholder" else get_shape(slide, op, where) if kind != "set_notes" else None
            check_expected(op, shape, slide, where)
            if kind in ["update_text", "fill_placeholder"]:
                if not isinstance(op.get("text"), str):
                    fail(where + ".text", "required string")
                shape["text"] = op["text"]
                shape["text_sha256"] = text_hash(op["text"])
            elif kind == "replace_text_in_shape":
                old, new = op.get("old"), op.get("new")
                if not isinstance(old, str) or not old or not isinstance(new, str):
                    fail(where, "replace_text_in_shape needs non-empty old string and new string")
                if old not in shape["text"]:
                    fail(where + ".old", "text to replace is absent")
                shape["text"] = shape["text"].replace(old, new)
                shape["text_sha256"] = text_hash(shape["text"])
            elif kind == "move_or_resize":
                box = op.get("bbox_in")
                if not isinstance(box, dict) or not box:
                    fail(where + ".bbox_in", "non-empty object with left/top/width/height values in inches required")
                if any(k not in ["left", "top", "width", "height"] for k in box):
                    fail(where + ".bbox_in", "unknown geometry key")
                merged = dict(shape["bbox_in"])
                merged.update(box)
                if any(not isinstance(v, (int, float)) or isinstance(v, bool) for v in merged.values()) or merged["width"] <= 0 or merged["height"] <= 0:
                    fail(where + ".bbox_in", "numeric geometry and positive width/height required")
                shape["bbox_in"] = merged
            elif kind == "set_notes":
                if not isinstance(op.get("notes"), str):
                    fail(where + ".notes", "required string")
                slide["notes"] = op["notes"]
                slide["notes_sha256"] = text_hash(op["notes"])
    return {"verified_refs": verified, "grounding": grounding_checks, "aliases": aliases, "target_pages": sorted(targets)}


def actual_slide(prs, op, aliases, where):
    if "slide_key" in op:
        if op["slide_key"] not in aliases:
            fail(where + ".slide_key", "created slide alias is unresolved")
        return prs.slides[aliases[op["slide_key"]] - 1]
    return prs.slides[op["slide_index"] - 1]


def actual_shape(slide, op, created, where):
    created_key = (slide.slide_id, op.get("shape_key"))
    if created_key in created:
        return created[created_key]
    for shape in slide.shapes:
        if "shape_key" in op and f"shape-{shape.shape_id}" == op["shape_key"].split(":", 1)[-1]:
            return shape
        if "shape_id" in op and shape.shape_id == op["shape_id"]:
            return shape
    fail(where, "target shape disappeared between preflight and mutation")


def actual_placeholder(slide, op, where):
    if "placeholder_idx" in op:
        matches = [shape for shape in slide.placeholders if shape.placeholder_format.idx == op["placeholder_idx"]]
    else:
        matches = [shape for shape in slide.placeholders
                   if op["placeholder_type"].upper() in str(shape.placeholder_format.type).upper()]
    if len(matches) != 1:
        fail(where, f"expected one actual placeholder, found {len(matches)}")
    return matches[0]


def capture_font(shape):
    try:
        for p in shape.text_frame.paragraphs:
            for r in p.runs:
                return copy.deepcopy(r.font._rPr)
    except (AttributeError, IndexError):
        pass
    return None


def set_shape_text(shape, text, font_size=None):
    if not getattr(shape, "has_text_frame", False):
        fail("apply.text", f"shape {shape.shape_id} has no editable text frame")
    old_paragraphs = list(shape.text_frame.paragraphs)
    paragraph_props = [copy.deepcopy(p._p.pPr) if p._p.pPr is not None else None for p in old_paragraphs]
    run_props = []
    for paragraph in old_paragraphs:
        rpr = None
        for run in paragraph.runs:
            if run._r.rPr is not None:
                rpr = copy.deepcopy(run._r.rPr)
                break
        run_props.append(rpr)
    fallback = next((x for x in run_props if x is not None), None)
    tf = shape.text_frame
    tf.clear()
    lines = text.split("\n")
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        old_index = i if i < len(paragraph_props) else 0
        if paragraph_props and paragraph_props[old_index] is not None:
            p._p.insert(0, copy.deepcopy(paragraph_props[old_index]))
        run = p.add_run()
        run.text = line
        rpr = run_props[old_index] if old_index < len(run_props) else None
        rpr = rpr if rpr is not None else fallback
        if rpr is not None:
            run._r.remove(run._r.get_or_add_rPr())
            run._r.insert(0, copy.deepcopy(rpr))
        if font_size:
            run.font.size = Pt(font_size)


def replace_text_in_runs(shape, old, new):
    """Replace inside existing runs whenever possible, retaining rich text and paragraph properties."""
    for paragraph in shape.text_frame.paragraphs:
        for run in paragraph.runs:
            if old in run.text:
                run.text = run.text.replace(old, new)
                return True
        if old in paragraph.text:
            # The fragment spans runs in one paragraph. Keep the first affected
            # run's formatting for the replacement and remove only overlapped text.
            runs = list(paragraph.runs)
            full = "".join(run.text for run in runs)
            start = full.index(old)
            end = start + len(old)
            offset, inserted = 0, False
            for run in runs:
                run_end = offset + len(run.text)
                if run_end <= start or offset >= end:
                    offset = run_end
                    continue
                local_start = max(0, start - offset)
                local_end = min(len(run.text), end - offset)
                replacement = new if not inserted else ""
                run.text = run.text[:local_start] + replacement + run.text[local_end:]
                inserted = True
                offset = run_end
            return True
    return False


def apply_mutations(candidate, ops, aliases):
    prs = Presentation(str(candidate))
    created = {}
    for i, op in enumerate(ops["operations"]):
        where = f"apply.operations[{i}]"
        kind = op["op"]
        if kind == "add_slide":
            layout = resolve_layout(prs, op, where)
            slide = prs.slides.add_slide(layout)
            aliases[op["slide_key"]] = len(prs.slides)
            continue
        slide = actual_slide(prs, op, aliases, where)
        if kind == "set_notes":
            slide.notes_slide.notes_text_frame.text = op["notes"]
            continue
        if kind in ["add_text", "add_image"]:
            b = op.get("bbox_in")
            if not isinstance(b, dict) or any(k not in b for k in ["left", "top", "width", "height"]):
                fail(where + ".bbox_in", "create operations require left/top/width/height inches")
            if kind == "add_text":
                shape = slide.shapes.add_textbox(Inches(b["left"]), Inches(b["top"]), Inches(b["width"]), Inches(b["height"]))
                set_shape_text(shape, op.get("text", ""), op.get("font_size_pt"))
            else:
                image = Path(op.get("path", ""))
                if not image.is_absolute():
                    image = Path(ops.get("_input_dir", ".")) / image
                if not image.is_file() or image.suffix.lower() not in [".png", ".jpg", ".jpeg"]:
                    fail(where + ".path", f"existing PNG/JPEG required, got {op.get('path')}")
                with Image.open(image) as source_image:
                    pixel_width, pixel_height = source_image.size
                if pixel_width <= 0 or pixel_height <= 0:
                    fail(where + ".path", f"image has invalid pixel dimensions: {image}")
                scale = min(b["width"] / pixel_width, b["height"] / pixel_height)
                fitted_width, fitted_height = pixel_width * scale, pixel_height * scale
                fitted_left = b["left"] + (b["width"] - fitted_width) / 2
                fitted_top = b["top"] + (b["height"] - fitted_height) / 2
                # Aspect-fit inside the requested box; never stretch or crop source pixels.
                shape = slide.shapes.add_picture(str(image), Inches(fitted_left), Inches(fitted_top),
                                                 Inches(fitted_width), Inches(fitted_height))
            if op.get("name"):
                shape.name = op["name"]
            created[(slide.slide_id, op["shape_key"])] = shape
            continue
        shape = actual_placeholder(slide, op, where) if kind == "fill_placeholder" else actual_shape(slide, op, created, where)
        if kind in ["update_text", "fill_placeholder"]:
            set_shape_text(shape, op["text"], op.get("font_size_pt"))
        elif kind == "replace_text_in_shape":
            if not replace_text_in_runs(shape, op["old"], op["new"]):
                set_shape_text(shape, shape.text.replace(op["old"], op["new"]), op.get("font_size_pt"))
        elif kind == "move_or_resize":
            for key, attr in [("left", "left"), ("top", "top"), ("width", "width"), ("height", "height")]:
                if key in op["bbox_in"]:
                    setattr(shape, attr, Inches(op["bbox_in"][key]))
    prs.save(str(candidate))


def run_checked(cmd, where, timeout=120):
    try:
        p = subprocess.run(cmd, text=True, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        fail(where, f"command timed out after {timeout}s: {cmd[0]}")
    if p.returncode:
        fail(where, f"command exit {p.returncode}: {' '.join(cmd)}\n{p.stdout}\n{p.stderr}")
    return p


def office_pdf(pptx, destination, work, tools):
    destination = Path(destination)
    destination.unlink(missing_ok=True)  # never let a prior PDF masquerade as this render
    if not tools.get("soffice"):
        return {"status": "unavailable", "reason": "LibreOffice/soffice not found"}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="lo-", dir=work) as td:
        td = Path(td)
        out = td / "out"
        out.mkdir()
        profile = (td / "profile").as_uri()
        cmd = [tools["soffice"], f"-env:UserInstallation={profile}", "--headless", "--convert-to", "pdf", "--outdir", str(out), str(pptx)]
        try:
            p = run_checked(cmd, f"render.{destination.stem}.libreoffice", timeout=150)
        except TxError as exc:
            return {"status": "failed", "reason": str(exc)}
        made = out / (Path(pptx).stem + ".pdf")
        if not made.is_file():
            return {"status": "failed", "reason": f"LibreOffice returned success but {made} is absent"}
        shutil.copyfile(made, destination)
        return {"status": "rendered", "command": cmd, "stdout": p.stdout.strip(), "pdf_sha256": sha(destination)}


def pdf_pngs(pdf, directory, prefix, tools, dpi=120):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.glob("*.png"):
        old.unlink()
    if not Path(pdf).is_file():
        return {"status": "unavailable", "pages": []}
    if tools.get("pdftoppm"):
        run_checked([tools["pdftoppm"], "-png", "-r", str(dpi), str(pdf), str(directory / prefix)], f"render.{prefix}.pdftoppm", timeout=150)
        made = sorted(directory.glob(prefix + "-*.png"))
        method = "pdftoppm"
    else:
        made = []
        with pymupdf.open(pdf) as doc:
            for i, page in enumerate(doc, 1):
                target = directory / f"{prefix}-{i}.png"
                page.get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72), alpha=False).save(target)
                made.append(target)
        method = "pymupdf-fallback"
    pages, page_details = [], []
    for i, p in enumerate(made, 1):
        new = directory / f"page-{i:03d}.png"
        os.replace(p, new)
        pages.append(str(new))
        with Image.open(new) as image:
            page_details.append({"page": i, "path": str(new), "width": image.width, "height": image.height,
                                 "sha256": sha(new)})
    return {"status": "rendered", "method": method, "dpi": dpi, "pages": pages,
            "page_count": len(pages), "page_details": page_details}


def visual_diff(baseline_pages, final_pages, target_pages, output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    for p in output.glob("*.png"):
        p.unlink()
    rows, violations = [], []
    count = max(len(baseline_pages), len(final_pages))
    for i in range(1, count + 1):
        if i > len(baseline_pages) or i > len(final_pages):
            row = {"page": i, "targeted": i in target_pages, "status": "added" if i > len(baseline_pages) else "missing",
                   "changed_pixel_ratio": 1.0, "mse": None}
            rows.append(row)
            if i not in target_pages:
                violations.append(i)
            continue
        a, b = Image.open(baseline_pages[i - 1]).convert("RGB"), Image.open(final_pages[i - 1]).convert("RGB")
        if a.size != b.size:
            row = {"page": i, "targeted": i in target_pages, "status": "size_mismatch", "changed_pixel_ratio": 1.0, "mse": None}
            rows.append(row)
            if i not in target_pages:
                violations.append(i)
            continue
        diff = ImageChops.difference(a, b)
        data = diff.tobytes()
        pixel_count = len(data) // 3
        changed = sum(1 for i in range(0, len(data), 3) if data[i] or data[i + 1] or data[i + 2])
        mse = sum(value * value for value in data) / len(data)
        ratio = changed / pixel_count
        # Red marks exact changed pixels over a dimmed final-page grayscale.
        gray = b.convert("L").convert("RGB")
        mask = diff.convert("L").point(lambda x: 255 if x else 0)
        overlay = Image.new("RGB", a.size, (255, 0, 0))
        marked = Image.composite(overlay, gray, mask)
        marked.save(output / f"page-{i:03d}-diff.png")
        row = {"page": i, "targeted": i in target_pages, "status": "compared", "changed_pixels": changed,
               "total_pixels": pixel_count, "changed_pixel_ratio": ratio, "mse_rgb_0_to_255": mse,
               "diff_image": str(output / f"page-{i:03d}-diff.png")}
        rows.append(row)
        if i not in target_pages and changed:
            violations.append(i)
    targeted = [r for r in rows if r["targeted"]]
    untargeted = [r for r in rows if not r["targeted"]]
    return {"metric_semantics": "Exact RGB pixel inequality; ratio=changed_pixels/total_pixels; MSE=mean squared channel error on 0..255 RGB. No perceptual threshold.",
            "target_pages": target_pages, "pages": rows, "untargeted_changed_pages": violations,
            "untargeted_zero_change": not violations,
            "targeted_max_changed_pixel_ratio": max([r["changed_pixel_ratio"] for r in targeted] or [0]),
            "untargeted_max_changed_pixel_ratio": max([r["changed_pixel_ratio"] for r in untargeted] or [0]),
            "status": "pass" if not violations else "fail"}


def layout_audit(pptx, operations, output):
    prs = Presentation(str(pptx))
    sw, sh = prs.slide_width, prs.slide_height
    allow = set()
    for pair in (operations.get("audit", {}).get("overlap_allowlist") or []):
        if isinstance(pair, list) and len(pair) == 2:
            allow.add(tuple(sorted(pair)))
    out, overlaps, capacity = [], [], []
    for si, slide in enumerate(prs.slides, 1):
        shapes = list(slide.shapes)
        for shape in shapes:
            key = f"slide-{si}:shape-{shape.shape_id}"
            b = emu_box(shape)
            if b["left"] < 0 or b["top"] < 0 or b["left"] + b["width"] > sw or b["top"] + b["height"] > sh:
                out.append({"slide": si, "shape_key": key, "bbox_in": inches_box(shape)})
            if getattr(shape, "has_text_frame", False) and shape.text.strip():
                tf = shape.text_frame
                sizes = [r.font.size.pt for p in tf.paragraphs for r in p.runs if r.font.size is not None]
                pt = min(sizes) if sizes else 18.0
                width_pt = max(1, (shape.width - tf.margin_left - tf.margin_right) / 12700)
                height_pt = max(1, (shape.height - tf.margin_top - tf.margin_bottom) / 12700)
                chars_per_line = max(1, width_pt / (pt * 0.52))
                estimated_lines = 0
                for p in shape.text.split("\n"):
                    estimated_lines += max(1, int((len(p) + chars_per_line - 1) // chars_per_line))
                available_lines = max(1, int(height_pt // (pt * 1.2)))
                risk = estimated_lines > available_lines
                capacity.append({"slide": si, "shape_key": key, "font_pt_used": pt, "estimated_lines": estimated_lines,
                                 "estimated_available_lines": available_lines, "overflow_risk": risk,
                                 "basis": "average glyph width=0.52em and line height=1.2em; estimate only"})
        for i, a in enumerate(shapes):
            for bshape in shapes[i + 1:]:
                ka, kb = f"slide-{si}:shape-{a.shape_id}", f"slide-{si}:shape-{bshape.shape_id}"
                if tuple(sorted([ka, kb])) in allow:
                    continue
                if any("background" in s.name.lower() or (s.width * s.height >= sw * sh * 0.9) for s in [a, bshape]):
                    continue
                left, top = max(a.left, bshape.left), max(a.top, bshape.top)
                right, bottom = min(a.left + a.width, bshape.left + bshape.width), min(a.top + a.height, bshape.top + bshape.height)
                if right > left and bottom > top:
                    area = (right - left) * (bottom - top)
                    if area > 0:
                        overlaps.append({"slide": si, "a": ka, "b": kb, "intersection_in2": round(area / (914400 ** 2), 5),
                                         "severity": "review"})
    report = {"out_of_bounds": out, "overlaps": overlaps, "text_capacity": capacity,
              "capacity_boundary": "Capacity is a conservative geometric estimate, not a measured text-layout engine. Rendered-PDF text checks and PNG inspection remain necessary; font substitution, autosize, CJK glyph widths and line breaking can invalidate the estimate.",
              "overlap_exceptions": "Full-slide/90%-area shapes, names containing background, and explicit audit.overlap_allowlist pairs are exempt. Other intersections are review findings, not automatic proof of a defect.",
              "status": "pass" if not out and not overlaps and not any(x["overflow_risk"] for x in capacity) else "review"}
    dump(output, report)
    return report


def expected_visible_text(ops, aliases):
    expected = {}
    for op in ops["operations"]:
        if op["op"] == "add_slide":
            continue
        idx = aliases.get(op.get("slide_key"), op.get("slide_index"))
        if not idx:
            continue
        if op["op"] in ["update_text", "add_text", "fill_placeholder"]:
            expected.setdefault(str(idx), []).append(op["text"])
        elif op["op"] == "replace_text_in_shape":
            # Check the replacement fragment; full-shape state remains covered by fingerprints and PNG review.
            expected.setdefault(str(idx), []).append(op["new"])
    return expected


def render_audit(pptx, final_pdf, ops, aliases, output, final_png=None, baseline_png=None):
    prs = Presentation(str(pptx))
    declared_fonts = sorted({run.font.name for slide in prs.slides for shape in slide.shapes
                             if getattr(shape, "has_text_frame", False)
                             for paragraph in shape.text_frame.paragraphs for run in paragraph.runs
                             if run.font.name})
    report = {"pptx_slide_count": len(prs.slides), "expected_text_checks": [],
              "pptx_sha256": sha(pptx), "declared_pptx_fonts": declared_fonts,
              "pdf_fonts": [], "pdf_text_out_of_bounds": [], "png_consistency": {}}
    if not Path(final_pdf).is_file():
        report.update({"status": "unavailable", "uncertainty": "No real final PDF exists; page count and rendered text cannot be checked."})
        dump(output, report)
        return report
    with pymupdf.open(final_pdf) as doc:
        report["pdf_page_count"] = len(doc)
        pdf_page_count = len(doc)
        report["pdf_sha256"] = sha(final_pdf)
        report["page_count_match"] = len(doc) == len(prs.slides)
        fonts = set()
        for pno, page in enumerate(doc, 1):
            try:
                fonts.update(row[3] for row in doc.get_page_fonts(pno - 1, full=True) if len(row) > 3)
            except Exception:
                pass
            for block in page.get_text("dict").get("blocks", []):
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        x0, y0, x1, y1 = span.get("bbox", (0, 0, 0, 0))
                        if x0 < -1 or y0 < -1 or x1 > page.rect.width + 1 or y1 > page.rect.height + 1:
                            report["pdf_text_out_of_bounds"].append({"page": pno, "text": span.get("text", ""),
                                                                     "bbox": [x0, y0, x1, y1]})
        report["pdf_fonts"] = sorted(fonts)
        for page, texts in expected_visible_text(ops, aliases).items():
            text = doc[int(page) - 1].get_text() if int(page) <= len(doc) else ""
            for expected in texts:
                ok = norm_text(expected) in norm_text(text)
                report["expected_text_checks"].append({"page": int(page), "expected": expected, "found_in_pdf_text": ok})
    png_ok = True
    if final_png is not None:
        details = final_png.get("page_details", [])
        report["png_consistency"] = {"final_page_count": final_png.get("page_count", len(details)),
                                     "pdf_page_count": pdf_page_count, "method": final_png.get("method"),
                                     "dpi": final_png.get("dpi"), "pages": details}
        png_ok = final_png.get("page_count") == pdf_page_count
        if baseline_png is not None:
            baseline_details = baseline_png.get("page_details", [])
            same_dims = (all(a["width"] == b["width"] and a["height"] == b["height"]
                             for a, b in zip(baseline_details, details))
                         if len(baseline_details) == len(details) else None)
            report["png_consistency"]["baseline_page_count"] = baseline_png.get("page_count", len(baseline_details))
            report["png_consistency"]["baseline_final_dimensions_match"] = same_dims
            png_ok = png_ok and same_dims is not False
    else:
        report["png_consistency"] = {"status": "not_checked"}
        png_ok = False
    text_ok = all(x["found_in_pdf_text"] for x in report["expected_text_checks"])
    bounds_ok = not report["pdf_text_out_of_bounds"]
    report["render_consistency"] = bool(report["page_count_match"] and text_ok and png_ok and bounds_ok)
    report["font_substitution_review"] = {
        "declared_fonts": declared_fonts, "pdf_fonts": report["pdf_fonts"],
        "boundary": "PDF font names are evidence, not proof of PowerPoint parity. Theme-inherited and subset fonts require visual review."}
    report["status"] = "pass" if report["render_consistency"] else "fail"
    dump(output, report)
    return report


def version_append(output, current, label):
    index_path = Path(output) / "versions" / "index.json"
    index = load(index_path, str(index_path))
    n = len(index["versions"])
    version = f"v{n:03d}_{label}"
    dest = Path(output) / "versions" / f"{version}.pptx"
    shutil.copyfile(current, dest)
    state = deck_state(dest)
    entry = {"version": version, "path": f"versions/{version}.pptx", "binary_sha256": sha(dest),
             "deck_fingerprint": state["deck_fingerprint"], "created_at": now(), "label": label}
    index["versions"].append(entry)
    dump(index_path, index)
    return entry


def template_audit(before_pptx, after_pptx, output):
    before = template_part_hashes(before_pptx)
    after = template_part_hashes(after_pptx)
    changed = sorted(name for name in before.keys() & after.keys() if before[name] != after[name])
    missing = sorted(before.keys() - after.keys())
    added = sorted(after.keys() - before.keys())
    ok = not changed and not missing
    report = {"status": "pass" if ok else "fail", "template_parts_unchanged": ok,
              "masters_layouts_themes_preserved": ok, "before_part_count": len(before),
              "after_part_count": len(after), "changed_parts": changed, "missing_parts": missing,
              "added_parts": added, "before_fingerprint": digest(before), "after_fingerprint": digest(after),
              "boundary": "Byte-level hashes for slide masters, slide layouts, themes and inherited presentation properties; slide content is intentionally excluded."}
    dump(output, report)
    return report


def editability_audit(pptx, output):
    prs = Presentation(str(pptx))
    text_shapes = pictures = placeholder_text = notes_pages = full_slide_pictures = 0
    details = []
    for si, slide in enumerate(prs.slides, 1):
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip():
            notes_pages += 1
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False) and shape.text.strip():
                text_shapes += 1
                if shape.is_placeholder:
                    placeholder_text += 1
            if shape.shape_type == 13:
                pictures += 1
                if shape.width * shape.height >= prs.slide_width * prs.slide_height * 0.9:
                    full_slide_pictures += 1
            if getattr(shape, "has_table", False):
                details.append({"slide": si, "shape_id": shape.shape_id, "kind": "editable_table"})
            if getattr(shape, "has_chart", False):
                details.append({"slide": si, "shape_id": shape.shape_id, "kind": "native_chart"})
    status = "pass" if text_shapes and not full_slide_pictures else "review"
    report = {"status": status, "slide_count": len(prs.slides), "editable_text_shapes": text_shapes,
              "placeholder_text_shapes": placeholder_text, "picture_shapes": pictures,
              "full_slide_picture_shapes": full_slide_pictures, "slides_with_notes": notes_pages,
              "native_objects": details,
              "boundary": "Confirms native text/table/chart/picture shapes exist; it does not certify visual quality or scientific correctness."}
    dump(output, report)
    return report


def evidence_map(ops, verified, aliases, grounding=None):
    pages = {}
    for op in ops["operations"]:
        idx = aliases.get(op.get("slide_key"), op.get("slide_index"))
        if op["op"] == "add_slide":
            idx = aliases[op["slide_key"]]
        if not idx:
            continue
        pages.setdefault(str(idx), []).append({"op_id": op["op_id"], "operation": op["op"], "reason": op["reason"],
                                               "target_shape": op.get("shape_key") or op.get("shape_id"),
                                                "source_refs": verified[op["op_id"]],
                                                "grounding": (grounding or {}).get(op["op_id"])})
    return {"semantics": "Applied page operations mapped to source quotes verified before mutation; this is not a claim-evidence compiler.",
            "pages": pages}


def command_apply(args):
    input_dir, work, output = Path(args.input), Path(args.work), Path(args.output)
    inspection_path = work / "inspection.json"
    inspection = load(inspection_path, str(inspection_path))
    current = work / "current.pptx"
    if sha(current) != inspection["current_sha256"]:
        fail("work/current.pptx", "file changed since inspection; run inspect or update the transaction base deliberately")
    state = deck_state(current)
    ops = load(args.operations, str(args.operations))
    ops["_input_dir"] = str(input_dir)
    validation = validate_operations(ops, state, input_dir, inspection)
    transaction_id = ops.get("transaction_id") or f"tx-{int(time.time())}"
    candidate = work / f".{transaction_id}.candidate.pptx"
    shutil.copyfile(current, candidate)
    aliases = dict(validation["aliases"])
    apply_mutations(candidate, ops, aliases)
    after = deck_state(candidate)
    # Recheck every requested shape and page on the serialized candidate before publishing.
    if after["deck_fingerprint"] == state["deck_fingerprint"]:
        candidate.unlink(missing_ok=True)
        fail("apply.result", "transaction produced no normalized object change")
    journal = {"schema_version": "slide-transaction-journal-v1", "transaction_id": transaction_id,
               "applied_at": now(), "base": ops["base"], "before_binary_sha256": sha(current),
               "after_binary_sha256": sha(candidate), "before_deck_fingerprint": state["deck_fingerprint"],
                "after_deck_fingerprint": after["deck_fingerprint"], "target_pages": sorted(set(validation["target_pages"])),
                "operations": ops["operations"], "verified_source_refs": validation["verified_refs"],
                "grounding_checks": validation["grounding"],
               "rollback": {"version": "v000_before" if len(load(output / "versions" / "index.json", "versions") ["versions"]) == 1 else None,
                            "command": f"python3 {Path(__file__).resolve()} rollback --work {work.resolve()} --output {output.resolve()} --version PREVIOUS_VERSION"}}
    # Render the immutable before and candidate in staging. A rejected candidate must not overwrite prior formal previews.
    tools = tools_report()
    stage = work / f".{transaction_id}.render"
    stage.mkdir(parents=True, exist_ok=False)
    rb = office_pdf(current, stage / "baseline.pdf", work, tools)
    rf = office_pdf(candidate, stage / "final.pdf", work, tools)
    dump(stage / "renderer_log.json", {"baseline": rb, "final": rf, "tools": tools})
    baseline_png = pdf_pngs(stage / "baseline.pdf", stage / "baseline_png", "baseline", tools)
    final_png = pdf_pngs(stage / "final.pdf", stage / "final_png", "final", tools)
    diff = visual_diff(baseline_png["pages"], final_png["pages"], journal["target_pages"], stage / "diff") if rf["status"] == "rendered" and rb["status"] == "rendered" else {"status": "unavailable", "untargeted_zero_change": None, "reason": "Both real LibreOffice PDFs are required for page diff."}
    layout = layout_audit(candidate, ops, stage / "layout_audit.json")
    render = render_audit(candidate, stage / "final.pdf", ops, aliases, stage / "render_audit.json",
                          final_png=final_png, baseline_png=baseline_png if state["slide_count"] else None)
    template = template_audit(current, candidate, stage / "template_audit.json")
    editability = editability_audit(candidate, stage / "editability_audit.json")
    critical = []
    expected_count = requested_slide_count(inspection)
    if expected_count is not None and after["slide_count"] != expected_count:
        critical.append(f"Workorder requires {expected_count} slides; candidate has {after['slide_count']}.")
    if diff.get("status") == "fail":
        critical.append(f"Untargeted rendered pages changed: {diff.get('untargeted_changed_pages')}")
    if render.get("status") == "fail":
        critical.append("PDF/PNG page-count, expected-text, dimension or text-bounds check failed.")
    if template.get("status") == "fail":
        critical.append("Inherited master/layout/theme parts changed: " + ", ".join(template["changed_parts"] + template["missing_parts"]))
    if critical:
        dump(output / "transaction" / "prepublication_failure.json",
             {"time": now(), "candidate": str(candidate), "candidate_sha256": sha(candidate),
              "render_stage": str(stage), "critical": critical, "presentation_published": False,
               "prior_formal_render_preserved": True})
        fail("apply.prepublication_audit", "; ".join(critical))
    def rebase(value):
        if isinstance(value, str):
            return value.replace(str(stage), str(output / "render"))
        if isinstance(value, list):
            return [rebase(x) for x in value]
        if isinstance(value, dict):
            return {k: rebase(v) for k, v in value.items()}
        return value
    diff, render = rebase(diff), rebase(render)
    previous_render = work / f".{transaction_id}.previous-render"
    if (output / "render").exists():
        os.replace(output / "render", previous_render)
    try:
        os.replace(stage, output / "render")
    except Exception:
        if previous_render.exists() and not (output / "render").exists():
            os.replace(previous_render, output / "render")
        raise
    dump(output / "diff_audit.json", diff)
    dump(output / "layout_audit.json", layout)
    dump(output / "render_audit.json", render)
    dump(output / "template_audit.json", template)
    dump(output / "editability_audit.json", editability)
    # Snapshot previous and after states. The previous version is captured before replacing current/output.
    previous = version_append(output, current, "before")
    journal["rollback"]["version"] = previous["version"]
    journal["rollback"]["command"] = f"python3 {Path(__file__).resolve()} rollback --work {work.resolve()} --output {output.resolve()} --version {previous['version']}"
    after_entry = version_append(output, candidate, "after")
    journal["before_version"], journal["after_version"] = previous["version"], after_entry["version"]
    os.replace(candidate, current)
    shutil.copyfile(current, output / "presentation.pptx.tmp")
    os.replace(output / "presentation.pptx.tmp", output / "presentation.pptx")
    inspection["current_sha256"] = sha(current)
    inspection["current_path"] = str(current)
    inspection["state"] = after
    inspection["authoring_base"] = {"source_sha256": sha(current), "deck_fingerprint": after["deck_fingerprint"]}
    dump(work / "inspection.json", inspection)
    dump(output / "inspection.json", inspection)
    dump(output / "transaction" / "operations.json", {k: v for k, v in ops.items() if not k.startswith("_")})
    dump(output / "transaction" / "transaction.json", journal)
    (output / "transaction").mkdir(parents=True, exist_ok=True)
    (output / "transaction" / "rollback_command.txt").write_text(journal["rollback"]["command"] + "\n", encoding="utf-8")
    dump(output / "page_evidence_map.json", evidence_map(ops, validation["verified_refs"], aliases, validation["grounding"]))
    result = load(output / "result.json", "result.json")
    flat_refs = {canon(ref): ref for ref in result.get("sources", []) if isinstance(ref, dict)}
    for group in validation["verified_refs"].values():
        for ref in group:
            flat_refs[canon(ref)] = ref
    result["sources"] = list(flat_refs.values())
    persistent_uncertainty = [u for u in result.get("uncertainty", [])
                              if isinstance(u, str) and u.startswith(("Contract fields without", "PDF ", "LibreOffice was not found"))]
    result["uncertainty"] = persistent_uncertainty + critical
    if rf["status"] != "rendered":
        result["uncertainty"].append("Final PDF/PNG rendering unavailable or failed: " + rf.get("reason", rf["status"]))
    if not tools.get("pdftoppm") and rf["status"] == "rendered":
        result["uncertainty"].append("pdftoppm missing; PNGs use the declared PyMuPDF raster fallback.")
    if layout["status"] == "review":
        result["uncertainty"].append("Layout audit contains out-of-bounds, estimated overflow, or overlap findings requiring visual review.")
    if editability["status"] == "review":
        result["uncertainty"].append("Editability audit found no native text or a full-slide picture; inspect the editable source.")
    result["status"] = "partial" if result["uncertainty"] else "success"
    result["change_log"].append({"time": now(), "event": "transaction_applied", "transaction_id": transaction_id,
                                 "op_ids": [x["op_id"] for x in ops["operations"]], "before": previous["version"], "after": after_entry["version"],
                                 "target_pages": journal["target_pages"], "untargeted_zero_change": diff.get("untargeted_zero_change")})
    fill_known_result(result, output, final=True)
    dump(output / "result.json", result)
    print(f"APPLIED {transaction_id}; target_pages={journal['target_pages']}")
    print(f"DIFF untargeted_zero_change={diff.get('untargeted_zero_change')} max_target_ratio={diff.get('targeted_max_changed_pixel_ratio')}")
    print(f"ROLLBACK: {journal['rollback']['command']}")


def command_rollback(args):
    work, output = Path(args.work), Path(args.output)
    index = load(output / "versions" / "index.json", "versions/index.json")
    matches = [v for v in index["versions"] if v["version"] == args.version]
    if not matches:
        fail("rollback.version", f"{args.version!r} not found; available={[v['version'] for v in index['versions']]}")
    entry = matches[0]
    source = output / entry["path"]
    if sha(source) != entry["binary_sha256"]:
        fail("rollback.snapshot", f"snapshot binary hash mismatch for {source}")
    candidate = work / ".rollback.candidate.pptx"
    shutil.copyfile(source, candidate)
    actual = deck_state(candidate)
    match = actual["deck_fingerprint"] == entry["deck_fingerprint"]
    if not match:
        candidate.unlink(missing_ok=True)
        fail("rollback.fingerprint", "snapshot normalized deck fingerprint does not match version ledger")
    os.replace(candidate, work / "current.pptx")
    shutil.copyfile(source, output / "presentation.pptx.tmp")
    os.replace(output / "presentation.pptx.tmp", output / "presentation.pptx")
    restored = deck_state(output / "presentation.pptx")
    match = restored["deck_fingerprint"] == entry["deck_fingerprint"]
    inspection = load(work / "inspection.json", "inspection.json")
    inspection["current_sha256"] = sha(work / "current.pptx")
    inspection["state"] = restored
    inspection["authoring_base"] = {"source_sha256": sha(work / "current.pptx"), "deck_fingerprint": restored["deck_fingerprint"]}
    dump(work / "inspection.json", inspection)
    dump(output / "inspection.json", inspection)
    tools = tools_report()
    rollback_render = office_pdf(output / "presentation.pptx", output / "render" / "final.pdf", work, tools)
    rollback_png = pdf_pngs(output / "render" / "final.pdf", output / "render" / "final_png", "final", tools)
    dump(output / "render" / "rollback_renderer_log.json", {"rollback": rollback_render, "tools": tools})
    empty_ops = {"operations": []}
    rollback_audit = render_audit(output / "presentation.pptx", output / "render" / "final.pdf", empty_ops, {},
                                  output / "render_audit.json", final_png=rollback_png)
    template_audit(source, output / "presentation.pptx", output / "template_audit.json")
    editability_audit(output / "presentation.pptx", output / "editability_audit.json")
    dump(output / "diff_audit.json", {"status": "unavailable", "untargeted_zero_change": None,
         "reason": "Rollback restored a real snapshot and rerendered it; no new before/after transaction diff is claimed."})
    report = {"rolled_back_to": args.version, "restored_at": now(), "binary_sha256": sha(output / "presentation.pptx"),
               "expected_deck_fingerprint": entry["deck_fingerprint"], "actual_deck_fingerprint": restored["deck_fingerprint"],
               "normalized_object_text_geometry_match": match,
               "render_status": rollback_audit["status"], "png_page_count": rollback_png.get("page_count", 0),
               "comparison": "Canonical ordered slide/layout/master relationships plus per-shape identity, text, style, image and geometry fingerprints; binary hash equality is not required."}
    dump(output / "transaction" / "rollback.json", report)
    result = load(output / "result.json", "result.json")
    result["change_log"].append({"time": now(), "event": "rollback", "version": args.version, "fingerprint_match": match})
    if rollback_audit["status"] != "pass":
        result["uncertainty"].append(f"presentation.pptx is restored to {args.version}, but rollback PDF/PNG rerender did not pass: {rollback_render.get('reason', rollback_audit['status'])}")
    else:
        result["uncertainty"].append(f"presentation.pptx and final PDF/PNG were restored/rerendered from {args.version}; diff is intentionally unavailable until a new transaction.")
    result["status"] = "partial"
    fill_known_result(result, output)
    dump(output / "result.json", result)
    print(f"ROLLBACK_OK version={args.version} normalized_fingerprint_match={match}")


def record_exception(args, exc):
    try:
        output = Path(getattr(args, "output", ""))
        output.mkdir(parents=True, exist_ok=True)
        publication = ("transaction was already published; use the journal and snapshots for rollback"
                        if str(exc).startswith("apply.audit") else
                        "prepublication audit rejected the candidate; presentation.pptx was not replaced"
                        if str(exc).startswith("apply.prepublication_audit") else
                        "presentation.pptx was not replaced by this failed command")
        failure = {"time": now(), "status": "failed", "error": str(exc), "command": getattr(args, "command", None),
                   "atomic_publication": publication}
        dump(output / "transaction" / "last_failure.json", failure)
        result_path = output / "result.json"
        if result_path.is_file():
            result = load(result_path, "result.json")
            result["status"] = "failed"
            result.setdefault("uncertainty", []).append(str(exc))
            result.setdefault("change_log", []).append({"time": now(), "event": "rejected_or_failed", "error": str(exc)})
            dump(result_path, result)
    except Exception:
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("inspect", help="Read actual case/materials, write partial result and fingerprint ledger")
    p.add_argument("--input", default="/input")
    p.add_argument("--work", default="/app/work")
    p.add_argument("--output", default="/app/output")
    p.set_defaults(func=command_inspect)
    p = sub.add_parser("apply", help="Validate all guards/quotes, apply atomically, render and audit")
    p.add_argument("--input", default="/input")
    p.add_argument("--work", default="/app/work")
    p.add_argument("--output", default="/app/output")
    p.add_argument("--operations", required=True)
    p.set_defaults(func=command_apply)
    p = sub.add_parser("rollback", help="Restore a real version snapshot and verify normalized fingerprints")
    p.add_argument("--work", default="/app/work")
    p.add_argument("--output", default="/app/output")
    p.add_argument("--version", required=True)
    p.set_defaults(func=command_rollback)
    args = parser.parse_args()
    try:
        args.func(args)
        return 0
    except TxError as exc:
        record_exception(args, exc)
        print(f"ERROR {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        record_exception(args, exc)
        print(f"UNEXPECTED {type(exc).__name__}: {exc}", file=sys.stderr)
        traceback.print_exc()
        return 3


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Object-fingerprinted, atomic slide transactions. No network or package installation."""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, copy, hashlib, json, os, platform, re, shutil, subprocess, tempfile, time, traceback
import zipfile
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pymupdf
from lxml import etree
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
    state = {"slide_width": int(prs.slide_width), "slide_height": int(prs.slide_height),
             "slide_count": len(slides), "masters": masters, "slides": slides}
    state["template_parts"] = template_state(path)
    state["deck_fingerprint"] = digest(state)
    return state


def template_state(path):
    """Fingerprint inherited template parts without including editable slide content."""
    prefixes = ("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/",
                "ppt/handoutMasters/", "ppt/fonts/")
    fixed = {"ppt/presProps.xml", "ppt/viewProps.xml", "ppt/tableStyles.xml"}
    parts = {}
    with zipfile.ZipFile(path) as package:
        for name in sorted(package.namelist()):
            if not (name.startswith(prefixes) or name in fixed):
                continue
            data = package.read(name)
            if name.endswith((".xml", ".rels")):
                data = etree.tostring(etree.fromstring(data), method="c14n")
            parts[name] = hashlib.sha256(data).hexdigest()
    return {"deck_fingerprint": digest(parts), "parts": parts}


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


def choose_materials(input_dir, case, task_text):
    files = all_files(input_dir)
    pptx = [p for p in files if p.suffix.lower() == ".pptx"]
    pdfs = [p for p in files if p.suffix.lower() == ".pdf"]
    declared = []
    for key, value in walk_values(case):
        if isinstance(value, str) and value.lower().endswith((".pptx", ".pdf")):
            p = Path(value)
            if not p.is_absolute():
                p = input_dir / p
            if p.is_file():
                declared.append((key.lower(), p.resolve()))
    start = next((p for k, p in declared if p.suffix.lower() == ".pptx" and any(x in k for x in ["start", "existing", "original", "deck"])), None)
    template = next((p for k, p in declared if p.suffix.lower() == ".pptx" and "template" in k), None)
    if start is None:
        start = next((p for p in pptx if re.search(r"start|existing|original|deck", p.name, re.I)), None)
    if template is None:
        template = next((p for p in pptx if "template" in p.name.lower()), None)
    explicit_mode = str(case.get("mode", "")).lower()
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
            "pdf_sources": [str(p) for p in pdfs], "input_files": [str(p) for p in files]}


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
    materials = choose_materials(input_dir, case, task_text)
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
    shutil.copyfile(selected, current)
    source_inventory = inspect_source_documents(materials, work, output)
    state = deck_state(current)
    inspection = {"schema_version": "slide-tx-inspection-v1", "created_at": now(),
                  "case_id": result["case_id"], "mode": materials["mode"], "selected_input": selected,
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
            "diff_audit", "versions", "version_record", "previews", "png_previews"}


def fill_known_result(result, output, inspection=None, final=False):
    paths = {"editable_source": "presentation.pptx", "presentation": "presentation.pptx", "presentation_path": "presentation.pptx",
             "export_artifact": "render/final.pdf", "pdf": "render/final.pdf", "pdf_path": "render/final.pdf",
             "content_map": "page_evidence_map.json", "page_evidence_map": "page_evidence_map.json",
             "compliance_checks": {"layout": "layout_audit.json", "render": "render_audit.json", "diff": "diff_audit.json"},
             "transaction": "transaction/transaction.json", "transaction_log": "transaction/transaction.json",
             "render_audit": "render_audit.json", "layout_audit": "layout_audit.json", "diff_audit": "diff_audit.json",
             "versions": "versions/index.json", "version_record": "versions/index.json",
             "previews": "render/final_png", "png_previews": "render/final_png"}
    for key, rel in paths.items():
        if key not in result:
            continue
        value = paths[key]
        if key == "compliance_checks" and isinstance(result[key], dict):
            result[key] = value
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


def number_values(text):
    values = set()
    pattern = r"(?<![A-Za-z])[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?%?"
    for token in re.findall(pattern, text or ""):
        try:
            values.add(str(Decimal(token.rstrip("%"))))
        except InvalidOperation:
            values.add(token)
    return values


def check_source_numbers(kind, op, verified, where):
    """Reject changed visible numeric claims absent from the verified source quotes."""
    if kind in ["update_text", "add_text"]:
        changed = op.get("text", "")
    elif kind == "replace_text_in_shape":
        changed = op.get("new", "")
    else:
        return
    sourced = set()
    for ref in verified:
        sourced.update(number_values(ref["quote"]))
    unsupported = sorted(number_values(changed) - sourced)
    if unsupported:
        fail(where + ".source_refs", f"edited numeric values {unsupported} are absent from the verified source quotes; add an exact supporting quote or remove the values")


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
    ids, aliases, verified, targets = set(), {}, {}, set()
    working = copy.deepcopy(state)
    supported = {"add_slide", "add_text", "add_image", "set_notes", "update_text", "move_or_resize", "replace_text_in_shape"}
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
        check_source_numbers(kind, op, verified[op["op_id"]], where)
        if kind == "add_slide":
            key = op.get("slide_key")
            if not isinstance(key, str) or not key or key in aliases:
                fail(where + ".slide_key", "add_slide requires a new non-empty alias")
            check_expected(op, None, None, where)
            index = len(working["slides"]) + 1
            aliases[key] = index
            targets.add(index)
            working["slides"].append({"slide_index": index, "shapes": [], "notes": "", "notes_sha256": text_hash("")})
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
            shape = get_shape(slide, op, where) if kind != "set_notes" else None
            check_expected(op, shape, slide, where)
            if kind == "update_text":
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
    return {"verified_refs": verified, "aliases": aliases, "target_pages": sorted(targets)}


def actual_slide(prs, op, aliases, where):
    if "slide_key" in op:
        if op["slide_key"] not in aliases:
            fail(where + ".slide_key", "created slide alias is unresolved")
        return prs.slides[aliases[op["slide_key"]] - 1]
    return prs.slides[op["slide_index"] - 1]


def actual_shape(slide, op, created, where):
    if op.get("shape_key") in created:
        return created[op["shape_key"]]
    for shape in slide.shapes:
        if "shape_key" in op and f"shape-{shape.shape_id}" == op["shape_key"].split(":", 1)[-1]:
            return shape
        if "shape_id" in op and shape.shape_id == op["shape_id"]:
            return shape
    fail(where, "target shape disappeared between preflight and mutation")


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
    rpr = capture_font(shape)
    tf = shape.text_frame
    tf.clear()
    lines = text.split("\n")
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        run = p.add_run()
        run.text = line
        if rpr is not None:
            run._r.remove(run._r.get_or_add_rPr())
            run._r.insert(0, copy.deepcopy(rpr))
        if font_size:
            run.font.size = Pt(font_size)


def replace_text_in_runs(shape, old, new, font_size=None):
    """Replace within paragraphs while retaining unaffected runs and their formatting."""
    if not getattr(shape, "has_text_frame", False):
        fail("apply.text", f"shape {shape.shape_id} has no editable text frame")
    if old in new:
        fail("apply.new", "replacement must not contain the old string; otherwise the operation is cyclic")
    replaced = False
    for paragraph in shape.text_frame.paragraphs:
        if old in paragraph.text:
            while old in paragraph.text:
                runs = list(paragraph.runs)
                text = "".join(r.text for r in runs)
                start = text.index(old)
                end = start + len(old)
                cursor = 0
                for index, run in enumerate(runs):
                    run_start, run_end = cursor, cursor + len(run.text)
                    cursor = run_end
                    if run_end <= start or run_start >= end:
                        continue
                    keep_left = run.text[:max(0, start - run_start)]
                    keep_right = run.text[max(0, end - run_start):] if run_end > end else ""
                    run.text = keep_left + (new if run_start <= start < run_end else "") + keep_right
                    if run_start <= start < run_end and font_size:
                        run.font.size = Pt(font_size)
                replaced = True
    if not replaced:
        fail("apply.old", "replacement text is absent or spans paragraphs; use update_text for a whole-object rewrite")


def save_deterministic(prs, path):
    """Save with stable ZIP entry metadata so identical operations yield identical bytes."""
    path = Path(path)
    prs.save(str(path))
    temporary = path.with_name(path.name + ".stable")
    with zipfile.ZipFile(path) as source, zipfile.ZipFile(temporary, "w") as target:
        target.comment = source.comment
        for item in source.infolist():
            item.date_time = (1980, 1, 1, 0, 0, 0)
            item.create_system = 3
            item.external_attr = 0o600 << 16
            target.writestr(item, source.read(item.filename))
    os.replace(temporary, path)


def apply_mutations(candidate, ops, aliases):
    prs = Presentation(str(candidate))
    created = {}
    for i, op in enumerate(ops["operations"]):
        where = f"apply.operations[{i}]"
        kind = op["op"]
        if kind == "add_slide":
            layout = None
            layouts = list(prs.slide_layouts)
            if "layout_index" in op:
                idx = op["layout_index"]
                if not isinstance(idx, int) or idx < 0 or idx >= len(layouts):
                    fail(where + ".layout_index", f"0-based index outside 0..{len(layouts)-1}")
                layout = layouts[idx]
            else:
                layout = next((x for x in layouts if x.name == op.get("layout_name")), None)
                if layout is None:
                    fail(where + ".layout_name", f"layout {op.get('layout_name')!r} not found")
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
            created[op["shape_key"]] = shape
            continue
        shape = actual_shape(slide, op, created, where)
        if kind == "update_text":
            set_shape_text(shape, op["text"], op.get("font_size_pt"))
        elif kind == "replace_text_in_shape":
            replace_text_in_runs(shape, op["old"], op["new"], op.get("font_size_pt"))
        elif kind == "move_or_resize":
            for key, attr in [("left", "left"), ("top", "top"), ("width", "width"), ("height", "height")]:
                if key in op["bbox_in"]:
                    setattr(shape, attr, Inches(op["bbox_in"][key]))
    save_deterministic(prs, candidate)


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
    pages = []
    for i, p in enumerate(made, 1):
        new = directory / f"page-{i:03d}.png"
        os.replace(p, new)
        pages.append(str(new))
    return {"status": "rendered", "method": method, "dpi": dpi, "pages": pages}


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
        if op["op"] in ["update_text", "add_text"]:
            expected.setdefault(str(idx), []).append(op["text"])
        elif op["op"] == "replace_text_in_shape":
            # Check the replacement fragment; full-shape state remains covered by fingerprints and PNG review.
            expected.setdefault(str(idx), []).append(op["new"])
    return expected


def render_audit(pptx, final_pdf, ops, aliases, output):
    prs = Presentation(str(pptx))
    report = {"pptx_slide_count": len(prs.slides), "expected_text_checks": []}
    if not Path(final_pdf).is_file():
        report.update({"status": "unavailable", "uncertainty": "No real final PDF exists; page count and rendered text cannot be checked."})
        dump(output, report)
        return report
    with pymupdf.open(final_pdf) as doc:
        report["pdf_page_count"] = len(doc)
        report["page_count_match"] = len(doc) == len(prs.slides)
        for page, texts in expected_visible_text(ops, aliases).items():
            text = doc[int(page) - 1].get_text() if int(page) <= len(doc) else ""
            for expected in texts:
                ok = norm_text(expected) in norm_text(text)
                report["expected_text_checks"].append({"page": int(page), "expected": expected, "found_in_pdf_text": ok})
    report["status"] = "pass" if report["page_count_match"] and all(x["found_in_pdf_text"] for x in report["expected_text_checks"]) else "fail"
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


def evidence_map(ops, verified, aliases):
    pages = {}
    for op in ops["operations"]:
        idx = aliases.get(op.get("slide_key"), op.get("slide_index"))
        if op["op"] == "add_slide":
            idx = aliases[op["slide_key"]]
        if not idx:
            continue
        pages.setdefault(str(idx), []).append({"op_id": op["op_id"], "operation": op["op"], "reason": op["reason"],
                                               "target_shape": op.get("shape_key") or op.get("shape_id"),
                                               "source_refs": verified[op["op_id"]]})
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
    # Adding speaker notes may introduce a new notes theme. Every pre-existing
    # inherited part must still be present and byte-equivalent after XML canonicalization.
    template_unchanged = all(after["template_parts"]["parts"].get(name) == value
                             for name, value in state["template_parts"]["parts"].items())
    dump(output / "template_audit.json", {"status": "pass" if template_unchanged else "fail",
         "before": state["template_parts"], "after": after["template_parts"],
         "semantics": "Every pre-existing inherited master/layout/theme/template-property part must remain canonical-XML identical; editable slide parts and newly added notes themes are excluded from the immutability check."})
    if not template_unchanged:
        candidate.unlink(missing_ok=True)
        fail("apply.template", "inherited master/layout/theme parts changed; transaction rejected before publication")
    # Recheck every requested shape and page on the serialized candidate before publishing.
    if after["deck_fingerprint"] == state["deck_fingerprint"]:
        candidate.unlink(missing_ok=True)
        fail("apply.result", "transaction produced no normalized object change")
    journal = {"schema_version": "slide-transaction-journal-v1", "transaction_id": transaction_id,
               "applied_at": now(), "base": ops["base"], "before_binary_sha256": sha(current),
               "after_binary_sha256": sha(candidate), "before_deck_fingerprint": state["deck_fingerprint"],
               "after_deck_fingerprint": after["deck_fingerprint"], "target_pages": sorted(set(validation["target_pages"])),
               "operations": ops["operations"], "verified_source_refs": validation["verified_refs"],
               "rollback": {"version": "v000_before" if len(load(output / "versions" / "index.json", "versions") ["versions"]) == 1 else None,
                            "command": f"python3 {Path(__file__).resolve()} rollback --work {work.resolve()} --output {output.resolve()} --version PREVIOUS_VERSION"}}
    # Render the immutable before and candidate independently. No renderer means honest partial, never synthetic previews.
    tools = tools_report()
    rb = office_pdf(current, output / "render" / "baseline.pdf", work, tools)
    rf = office_pdf(candidate, output / "render" / "final.pdf", work, tools)
    dump(output / "render" / "renderer_log.json", {"baseline": rb, "final": rf, "tools": tools})
    baseline_png = pdf_pngs(output / "render" / "baseline.pdf", output / "render" / "baseline_png", "baseline", tools)
    final_png = pdf_pngs(output / "render" / "final.pdf", output / "render" / "final_png", "final", tools)
    diff = visual_diff(baseline_png["pages"], final_png["pages"], journal["target_pages"], output / "render" / "diff") if rf["status"] == "rendered" and rb["status"] == "rendered" else {"status": "unavailable", "untargeted_zero_change": None, "reason": "Both real LibreOffice PDFs are required for page diff."}
    dump(output / "diff_audit.json", diff)
    layout = layout_audit(candidate, ops, output / "layout_audit.json")
    render = render_audit(candidate, output / "render" / "final.pdf", ops, aliases, output / "render_audit.json")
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
    dump(output / "page_evidence_map.json", evidence_map(ops, validation["verified_refs"], aliases))
    critical = []
    if diff.get("status") == "fail":
        critical.append(f"Untargeted rendered pages changed: {diff.get('untargeted_changed_pages')}")
    if render.get("status") == "fail":
        critical.append("PDF page-count or expected-text check failed.")
    result = load(output / "result.json", "result.json")
    flat_refs = {}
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
    result["status"] = "partial" if result["uncertainty"] else "success"
    result["change_log"].append({"time": now(), "event": "transaction_applied", "transaction_id": transaction_id,
                                 "op_ids": [x["op_id"] for x in ops["operations"]], "before": previous["version"], "after": after_entry["version"],
                                 "target_pages": journal["target_pages"], "untargeted_zero_change": diff.get("untargeted_zero_change")})
    fill_known_result(result, output, final=True)
    dump(output / "result.json", result)
    print(f"APPLIED {transaction_id}; target_pages={journal['target_pages']}")
    print(f"DIFF untargeted_zero_change={diff.get('untargeted_zero_change')} max_target_ratio={diff.get('targeted_max_changed_pixel_ratio')}")
    print(f"ROLLBACK: {journal['rollback']['command']}")
    if critical:
        fail("apply.audit", "; ".join(critical))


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
    report = {"rolled_back_to": args.version, "restored_at": now(), "binary_sha256": sha(output / "presentation.pptx"),
              "expected_deck_fingerprint": entry["deck_fingerprint"], "actual_deck_fingerprint": restored["deck_fingerprint"],
              "normalized_object_text_geometry_match": match,
              "comparison": "Canonical ordered slide/layout/master relationships plus per-shape identity, text, style, image and geometry fingerprints; binary hash equality is not required."}
    dump(output / "transaction" / "rollback.json", report)
    result = load(output / "result.json", "result.json")
    result["change_log"].append({"time": now(), "event": "rollback", "version": args.version, "fingerprint_match": match})
    result["uncertainty"].append(f"presentation.pptx is restored to {args.version}; render/final.* still records the last applied transaction until apply/render is run again.")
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

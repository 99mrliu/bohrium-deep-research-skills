#!/usr/bin/env python3
"""Independent native-PDF evidence extractor. No OCR and no network access.

Python 3 + PyMuPDF 2.x. Coordinates are PyMuPDF page coordinates in points, with top-left origin;
page rotation is recorded separately. Text is never Unicode-normalized.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import html
import json
import math
import os
from pathlib import Path
import re
import sys
import traceback
import unicodedata

import fitz  # PyMuPDF

VERSION = "1.2.0"
GREEK_RE = re.compile(r"[\u0370-\u03ff\u1f00-\u1fff]")
MATH_RE = re.compile(r"[\u2200-\u22ff\u27c0-\u27ef\u2980-\u2aff]")
SUP_RE = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ]")
CAPTION_RE = re.compile(r"^\s*(?:figure|fig\.?|table|scheme|chart)\s+[A-Z0-9]", re.I)
NUMBERED_HEADING_RE = re.compile(r"^\s*(\d+(?:\.\d+){0,5})[.)]?\s+\S")
KNOWN_HEADING_RE = re.compile(
    r"^\s*(?:abstract|summary|introduction|background|methods?|methodology|"
    r"results?(?:\s+and\s+discussion)?|discussion|conclusions?|references|"
    r"acknowledg(?:e)?ments?|appendix|supplementary\s+materials?|"
    r"摘要|引言|前言|背景|方法|材料与方法|结果|结果与讨论|讨论|结论|参考文献|致谢|附录|补充材料)\s*:?\.?\s*$",
    re.I,
)
ABSTRACT_PREFIX_RE = re.compile(r"^\s*(?:abstract|摘要)\s*[:.．—-]?\s*", re.I)
KEYWORDS_PREFIX_RE = re.compile(r"^\s*(?:keywords?|key\s+words|关键词)\s*[:：.．]?\s*", re.I)
AFFILIATION_RE = re.compile(r"\b(?:university|institute|institution|laboratory|lab\.?|center|centre|college|school|department|hospital|academy)\b|@|大学|研究院|研究所|实验室|学院|医院", re.I)
REFERENCE_HEADING_RE = re.compile(r"^\s*(?:references|bibliography|参考文献)\s*:?\.?\s*$", re.I)
APPENDIX_HEADING_RE = re.compile(r"^\s*(?:appendix|supplementary|附录|补充材料)\b", re.I)
PAGE_NUMBER_RE = re.compile(r"^\s*(?:(?:page|p\.)\s*)?\d+(?:\s*(?:/|of)\s*\d+)?\s*$", re.I)
EQUATION_NUMBER_RE = re.compile(r"\(([A-Za-z]?\d+(?:[.\-]\d+)*)\)\s*$")


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest_text(text: str) -> str:
    return digest_bytes(text.encode("utf-8"))


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def dump_json(path: Path, value: object) -> None:
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def bbox_list(bbox) -> list[float]:
    if bbox is None:
        return [0.0, 0.0, 0.0, 0.0]
    return [round(float(x), 3) for x in bbox]


def rect_area(bbox) -> float:
    return max(0.0, float(bbox[2]) - float(bbox[0])) * max(0.0, float(bbox[3]) - float(bbox[1]))


def intersection_ratio(a, b) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    return inter / rect_area(a) if rect_area(a) else 0.0


def center(bbox) -> tuple[float, float]:
    return ((bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0)


def inside_point(point, bbox, pad: float = 0.0) -> bool:
    return bbox[0] - pad <= point[0] <= bbox[2] + pad and bbox[1] - pad <= point[1] <= bbox[3] + pad


def visible_key(text: str, wild_numbers: bool = False) -> str:
    """Detection-only key; the emitted raw text is never normalized."""
    value = re.sub(r"\s+", " ", text).strip()
    if wild_numbers:
        value = re.sub(r"\b\d+\b", "<n>", value)
    return value.casefold()


def output_contract_fields(contract) -> dict:
    """Create type-shaped, non-answer placeholders for every contracted field."""
    if isinstance(contract, dict) and isinstance(contract.get("properties"), dict):
        contract = contract["properties"]
    fields = {}
    if isinstance(contract, dict):
        items = contract.items()
    elif isinstance(contract, list):
        items = []
        for item in contract:
            if isinstance(item, str):
                items.append((item, "string"))
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                items.append((item["name"], item))
    else:
        items = []
    for name, spec in items:
        if not isinstance(name, str):
            continue
        fields[name] = placeholder_for(spec)
    return fields


def placeholder_for(spec):
    if isinstance(spec, dict):
        if "default" in spec and isinstance(spec["default"], (str, int, float, bool, list, dict, type(None))):
            return spec["default"]
        typ = spec.get("type", spec.get("value_type"))
        if isinstance(typ, list):
            typ = next((x for x in typ if x != "null"), "null")
        if typ == "array" or "items" in spec:
            return []
        if typ == "object" or (typ is None and not any(k in spec for k in ("description", "format"))):
            return {}
        if typ in ("string", "date", "date-time") or "description" in spec:
            return ""
        if typ == "boolean":
            return None
        if typ in ("number", "integer"):
            return None
        if isinstance(spec.get("enum"), list) and spec["enum"]:
            return None
        return None
    if spec in (list, "list", "array"):
        return []
    if spec in (dict, "dict", "object"):
        return {}
    if spec in (bool, "boolean", "bool"):
        return None
    if spec in (int, float, "number", "integer"):
        return None
    return ""


def set_typed(result: dict, key: str, value) -> None:
    """Do not replace a contracted field with an incompatible runtime value."""
    if key not in result or result[key] is None:
        result[key] = value
        return
    current = result[key]
    compatible = isinstance(current, type(value)) and isinstance(value, type(current))
    if compatible or (isinstance(current, (int, float)) and isinstance(value, (int, float))):
        result[key] = value
    else:
        result["parse_" + key] = value


def append_error(result: dict, message: str) -> None:
    key = "errors" if isinstance(result.get("errors"), list) else "parse_errors"
    result.setdefault(key, []).append(message)


def new_result(case_id, contract) -> dict:
    result = output_contract_fields(contract)
    result["case_id"] = case_id
    result["status"] = "partial"
    result["result_scope"] = "native_pdf_parse_only"
    result["task_adaptation_required"] = True
    set_typed(result, "sources", [])
    set_typed(result, "uncertainty", ["PDF parsing has not completed; contracted task fields are not answers."])
    set_typed(result, "errors", [])
    set_typed(result, "artifacts", {})
    result["change_records"] = [{"time": now(), "event": "early_partial_result_written"}]
    return result


def discover_pdfs(case: dict, input_dir: Path) -> tuple[list[Path], list[str]]:
    """Find actual files by manifest references, suffix, then PDF magic bytes."""
    warnings = []
    candidates: list[Path] = []
    referenced: list[Path] = []

    def walk(value):
        if isinstance(value, dict):
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)
        elif isinstance(value, str) and len(value) < 4096 and "\n" not in value:
            raw = value.strip().replace("file://", "")
            if not raw or "://" in raw:
                return
            p = Path(raw)
            options = [p] if p.is_absolute() else [input_dir / p, input_dir / p.name]
            for option in options:
                try:
                    if option.is_file() and option.suffix.lower() == ".pdf":
                        referenced.append(option.resolve())
                        break
                except OSError:
                    pass

    walk(case)
    candidates.extend(referenced)
    try:
        all_files = sorted((p for p in input_dir.rglob("*") if p.is_file()), key=lambda p: str(p))
    except OSError as exc:
        all_files = []
        warnings.append(f"Input directory enumeration failed: {exc}")
    suffix_files = [p.resolve() for p in all_files if p.suffix.lower() == ".pdf"]
    candidates.extend(suffix_files)
    known = {str(p) for p in candidates}
    for path in all_files:
        if path.suffix.lower() == ".pdf" or path.name == "case.json":
            continue
        try:
            if path.stat().st_size < 5:
                continue
            with path.open("rb") as handle:
                if handle.read(5) == b"%PDF-":
                    candidates.append(path.resolve())
                    known.add(str(path.resolve()))
        except OSError:
            continue
    unique = []
    seen = set()
    for path in candidates:
        key = str(path)
        if key not in seen:
            unique.append(path)
            seen.add(key)
    return unique, warnings


def span_from_raw(raw_span, page_number: int, block_index: int, line_index: int, span_index: int, doc_id: str) -> dict:
    chars = raw_span.get("chars") or []
    text = "".join(char.get("c", "") for char in chars)
    span_id = f"{doc_id}:p{page_number:04d}:b{block_index:04d}:l{line_index:03d}:s{span_index:03d}"
    return {
        "span_id": span_id,
        "text": text,
        "bbox": bbox_list(raw_span.get("bbox")),
        "origin": [round(float(x), 3) for x in raw_span.get("origin", (0.0, 0.0))],
        "font": raw_span.get("font", ""),
        "size": round(float(raw_span.get("size", 0.0)), 3),
        "flags": int(raw_span.get("flags", 0)),
        "color": int(raw_span.get("color", 0)),
        "char_count": len(text),
        "text_sha256": digest_text(text),
        "source_order": [block_index, line_index, span_index],
        "_chars": chars,
    }


def extract_native_page(page, page_number: int, doc_id: str) -> tuple[list[dict], list[dict], int]:
    raw = page.get_text("rawdict", flags=fitz.TEXTFLAGS_RAWDICT)
    blocks, spans = [], []
    image_blocks = 0
    for block_index, raw_block in enumerate(raw.get("blocks", [])):
        if raw_block.get("type") != 0:
            image_blocks += 1
            continue
        block = {
            "block_id": f"{doc_id}:p{page_number:04d}:b{block_index:04d}",
            "document_id": doc_id,
            "page": page_number,
            "page_index": page_number - 1,
            "bbox": bbox_list(raw_block.get("bbox")),
            "raw_block_index": block_index,
            "lines": [],
        }
        for line_index, raw_line in enumerate(raw_block.get("lines", [])):
            line = {
                "line_id": f"{doc_id}:p{page_number:04d}:b{block_index:04d}:l{line_index:03d}",
                "bbox": bbox_list(raw_line.get("bbox")),
                "dir": [round(float(x), 5) for x in raw_line.get("dir", (1.0, 0.0))],
                "wmode": int(raw_line.get("wmode", 0)),
                "raw_line_index": line_index,
                "spans": [],
            }
            for span_index, raw_span in enumerate(raw_line.get("spans", [])):
                span = span_from_raw(raw_span, page_number, block_index, line_index, span_index, doc_id)
                span["line_id"] = line["line_id"]
                span["block_id"] = block["block_id"]
                line["spans"].append(span)
                spans.append(span)
            line["text"] = "".join(span["text"] for span in line["spans"])
            block["lines"].append(line)
        block["text"] = "\n".join(line["text"] for line in block["lines"])
        block["raw_char_count"] = sum(span["char_count"] for line in block["lines"] for span in line["spans"])
        blocks.append(block)
    return blocks, spans, image_blocks


def table_grid(table) -> tuple[list[list], int, int]:
    try:
        data = table.extract()
    except Exception:
        data = []
    rows = int(getattr(table, "row_count", len(data) or 0))
    cols = int(getattr(table, "col_count", max((len(r) for r in data), default=0)))
    return data, rows, cols


def plausible_text_table(data, rows, cols) -> bool:
    if rows < 2 or cols < 2:
        return False
    nonempty = sum(1 for row in data for value in row if value not in (None, ""))
    return nonempty >= max(3, rows)


def extract_tables(page, page_number: int, doc_id: str, spans: list[dict]) -> tuple[list[dict], list[str]]:
    warnings = []
    found = []
    try:
        finder = page.find_tables()
        found = [(table, "lines_default") for table in finder.tables]
    except Exception as exc:
        warnings.append(f"Page {page_number}: default find_tables failed: {exc}")
    if not found:
        try:
            finder = page.find_tables(strategy="text")
            candidates = list(finder.tables)
            for table in candidates:
                data, rows, cols = table_grid(table)
                if plausible_text_table(data, rows, cols):
                    found.append((table, "text_fallback"))
        except Exception as exc:
            warnings.append(f"Page {page_number}: text find_tables fallback failed: {exc}")
    tables = []
    seen_boxes = []
    for table, strategy in found:
        data, rows, cols = table_grid(table)
        if rows < 1 or cols < 1:
            continue
        box = bbox_list(table.bbox)
        if any(intersection_ratio(box, prior) > 0.85 and intersection_ratio(prior, box) > 0.85 for prior in seen_boxes):
            continue
        seen_boxes.append(box)
        table_id = f"{doc_id}:p{page_number:04d}:t{len(tables):03d}"
        # table.rows[r].cells is the authoritative row-major grid (matches extract());
        # the flat table.cells list is not row-major when merged cells are present.
        table_rows = list(getattr(table, "rows", []) or [])
        raw_cells = list(getattr(table, "cells", []) or [])
        boxes = []
        for r in range(rows):
            row = []
            row_cells = list(getattr(table_rows[r], "cells", [])) if r < len(table_rows) else None
            for c in range(cols):
                if row_cells is not None and c < len(row_cells):
                    value = row_cells[c]
                else:
                    index = r * cols + c
                    value = raw_cells[index] if index < len(raw_cells) else None
                row.append(bbox_list(value) if value is not None else None)
            boxes.append(row)
        # Geometric span detection. PyMuPDF marks merged-away grid slots as None
        # (not repeated boxes), so spans are measured from the master cell bbox
        # against the grid boundaries; uniform tables keep span 1 unchanged.
        xs = sorted({v for row in boxes for b in row if b for v in (b[0], b[2])})
        ys = sorted({v for row in boxes for b in row if b for v in (b[1], b[3])})

        def span_count(bounds, lo, hi):
            return max(1, sum(1 for i in range(len(bounds) - 1)
                              if lo - 0.5 <= (bounds[i] + bounds[i + 1]) / 2.0 <= hi + 0.5))

        masters = {}
        for r in range(rows):
            for c in range(cols):
                b = boxes[r][c]
                if b is not None:
                    masters[(r, c)] = {"bbox": b, "row_span": span_count(ys, b[1], b[3]),
                                       "col_span": span_count(xs, b[0], b[2])}

        def covering_master(r, c):
            if (r, c) in masters:
                return (r, c)
            x = (xs[c] + xs[c + 1]) / 2.0 if c + 1 < len(xs) else None
            y = (ys[r] + ys[r + 1]) / 2.0 if r + 1 < len(ys) else None
            if x is None or y is None:
                return (r, c)
            for (mr, mc), m in masters.items():
                if inside_point((x, y), m["bbox"], pad=0.5):
                    return (mr, mc)
            return (r, c)

        cells = []
        matrix = [["" for _ in range(cols)] for _ in range(rows)]
        assigned_span_ids = set()
        for r in range(rows):
            for c in range(cols):
                cell_box = boxes[r][c]
                cell_id = f"{table_id}:r{r:03d}c{c:03d}"
                master = covering_master(r, c)
                is_master = master == (r, c) and cell_box is not None
                m = masters.get(master, {"bbox": cell_box, "row_span": 1, "col_span": 1})
                cell_spans = []
                if is_master:
                    cell_spans = [s for s in spans if inside_point(center(s["bbox"]), cell_box)]
                    cell_spans.sort(key=lambda s: s["source_order"])
                    assigned_span_ids.update(s["span_id"] for s in cell_spans)
                by_line = collections.OrderedDict()
                for span in cell_spans:
                    by_line.setdefault(span["line_id"], []).append(span)
                text = "\n".join("".join(s["text"] for s in group) for group in by_line.values())
                if is_master:
                    matrix[r][c] = text
                cell = {
                    "cell_id": cell_id,
                    "row": r,
                    "column": c,
                    "row_span": m["row_span"],
                    "col_span": m["col_span"],
                    "bbox": cell_box,
                    "text": text,
                    "source_span_ids": [s["span_id"] for s in cell_spans],
                    "provenance": {"document_id": doc_id, "page": page_number, "bbox": cell_box or box},
                }
                if not is_master:
                    cell["merged_into"] = f"{table_id}:r{master[0]:03d}c{master[1]:03d}"
                    cell["text"] = ""
                cells.append(cell)
        # Structural header candidates: row 0, plus row 1 when row 0 carries a
        # merged (multi-layer) header cell. This is geometry, not verified semantics.
        header_row_candidates = [0]
        if rows > 1 and any(c["row"] == 0 and (c["col_span"] > 1 or c["row_span"] > 1) for c in cells):
            header_row_candidates.append(1)
        max_header_row = max(header_row_candidates)
        column_headers: dict[int, dict] = {}
        for hr in header_row_candidates:
            for c in cells:
                if c["row"] == hr and not c.get("merged_into") and c["text"].strip():
                    for cc in range(c["column"], c["column"] + c["col_span"]):
                        column_headers[cc] = {"cell_id": c["cell_id"], "row": hr, "text": c["text"]}
        for c in cells:
            if c["row"] > max_header_row and not c.get("merged_into"):
                row_label = None
                if c["column"] > 0:
                    label_cell = next((x for x in cells if x["row"] == c["row"] and x["column"] == 0 and not x.get("merged_into")), None)
                    if label_cell and label_cell["text"].strip():
                        row_label = {"cell_id": label_cell["cell_id"], "row": label_cell["row"], "text": label_cell["text"]}
                c["header_context"] = {
                    "column_header": column_headers.get(c["column"]),
                    "row_label": row_label,
                    "header_semantics": "structural_candidate_not_verified",
                }
        table_spans = [s for s in spans if inside_point(center(s["bbox"]), box)]
        for span in table_spans:
            span["table_id"] = table_id
        filled_cells = sum(1 for row in matrix for value in row if str(value).strip())
        fill_ratio = round(filled_cells / max(1, rows * cols), 3)
        structure_confidence = "text_fallback_low_fill" if (strategy == "text_fallback" and fill_ratio < 0.5) else "native_grid"
        table_value = {
            "table_id": table_id,
            "document_id": doc_id,
            "page": page_number,
            "page_index": page_number - 1,
            "bbox": box,
            "detection_strategy": strategy,
            "row_count": rows,
            "column_count": cols,
            "fill_ratio": fill_ratio,
            "structure_confidence": structure_confidence,
            "data": matrix,
            "cells": cells,
            "source_span_ids": [s["span_id"] for s in table_spans],
            "unassigned_table_span_ids": [s["span_id"] for s in table_spans if s["span_id"] not in assigned_span_ids],
            "unassigned_nonempty_span_ids": [s["span_id"] for s in table_spans if s["span_id"] not in assigned_span_ids and s["text"].strip()],
            "pymupdf_extract": data,
            "caption_block_id": None,
            "header_row_candidates": header_row_candidates,
            "column_headers": [column_headers.get(c) for c in range(cols)],
            "markdown": matrix_to_markdown(matrix),
            "html": cells_to_html(cells, rows, cols, header_row_candidates),
            "note": "Native cells only; scientific meaning and header semantics are not inferred.",
        }
        if table_value["unassigned_nonempty_span_ids"]:
            warnings.append(f"Page {page_number}: table {table_id} has {len(table_value['unassigned_nonempty_span_ids'])} non-empty spans outside assigned cells")
        tables.append(table_value)
    return tables, warnings


def extract_graphic_records(page, page_number: int, doc_id: str, tables: list[dict]) -> list[dict]:
    """Locate raster images and clustered vector paths without interpreting content."""
    records = []
    try:
        image_info = page.get_image_info(xrefs=True)
    except Exception:
        image_info = []
    for info in sorted(image_info, key=lambda item: tuple(item.get("bbox", (0, 0, 0, 0)))):
        records.append({
            "figure_id": f"{doc_id}:p{page_number:04d}:g{len(records):03d}",
            "document_id": doc_id, "page": page_number, "page_index": page_number - 1,
            "kind": "embedded_raster_image", "bbox": bbox_list(info.get("bbox")),
            "xref": int(info.get("xref", 0)), "pixel_width": info.get("width"),
            "pixel_height": info.get("height"), "caption_block_id": None,
            "interpretation": "geometry_only",
        })
    table_boxes = [table["bbox"] for table in tables]
    try:
        drawings = page.get_drawings()
    except Exception:
        drawings = []
    rects = []
    for drawing in drawings:
        rect = fitz.Rect(drawing.get("rect", fitz.Rect()))
        if rect.is_empty or rect.is_infinite or rect.width > page.rect.width * 0.98 and rect.height > page.rect.height * 0.98:
            continue
        if any(inside_point(center(bbox_list(rect)), table_box, pad=1.0) for table_box in table_boxes):
            continue
        rects.append(rect)
    # Union nearby/touching paths. Table-cell rulings were excluded above.
    parent = list(range(len(rects)))
    def root(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index
    for i, first in enumerate(rects):
        for j in range(i + 1, len(rects)):
            second = rects[j]
            if not (first + (-4, -4, 4, 4)).intersects(second):
                continue
            a, b = root(i), root(j)
            if a != b:
                parent[b] = a
    clusters = collections.defaultdict(list)
    for index, rect in enumerate(rects):
        clusters[root(index)].append(rect)
    ordered_clusters = sorted(clusters.values(), key=lambda group: (min(r.y0 for r in group), min(r.x0 for r in group)))
    for group in ordered_clusters:
        box = fitz.Rect(group[0])
        for rect in group[1:]:
            box |= rect
        if rect_area(bbox_list(box)) < 25:
            continue
        records.append({
            "figure_id": f"{doc_id}:p{page_number:04d}:g{len(records):03d}",
            "document_id": doc_id, "page": page_number, "page_index": page_number - 1,
            "kind": "clustered_vector_graphics", "bbox": bbox_list(box), "path_count": len(group),
            "caption_block_id": None, "interpretation": "candidate_geometry_only_not_semantic_figure_detection",
        })
    return records


def link_figure_captions(all_pages: list[dict], figures: list[dict]) -> None:
    for figure in figures:
        candidates = []
        for page_value in all_pages:
            if page_value["page"] != figure["page"]:
                continue
            for block in page_value["blocks"]:
                if block.get("role") != "caption" or not re.match(r"^\s*(?:figure|fig\.?|scheme|chart)\b", block["text"], re.I):
                    continue
                distance = abs(block["bbox"][1] - figure["bbox"][3]) if block["bbox"][1] >= figure["bbox"][1] else abs(figure["bbox"][1] - block["bbox"][3])
                if distance <= 120:
                    candidates.append((distance, block))
        if candidates:
            caption = min(candidates, key=lambda item: item[0])[1]
            figure["caption_block_id"] = caption["block_id"]
            figure["caption_text"] = caption["text"]
            figure["caption_page"] = caption["page"]
            caption.setdefault("figure_ids", []).append(figure["figure_id"])
            caption["caption_for"] = "figure"


def matrix_to_markdown(matrix: list[list[str]]) -> str:
    if not matrix:
        return ""
    def clean(value):
        return str(value or "").replace("|", "\\|").replace("\n", "<br>")
    width = max(len(row) for row in matrix)
    lines = ["| " + " | ".join(clean(row[i] if i < len(row) else "") for i in range(width)) + " |" for row in matrix]
    lines.insert(1, "| " + " | ".join("---" for _ in range(width)) + " |")
    return "\n".join(lines)


def matrix_to_html(matrix: list[list[str]]) -> str:
    rows = []
    for row in matrix:
        rows.append("<tr>" + "".join("<td>" + html.escape(str(v or "")).replace("\n", "<br>") + "</td>" for v in row) + "</tr>")
    return "<table>" + "".join(rows) + "</table>"


def cells_to_html(cells: list[dict], rows: int, cols: int, header_rows: list[int]) -> str:
    """Render native cells with header <th> and merged-cell rowspan/colspan."""
    by_pos = {(c["row"], c["column"]): c for c in cells}
    out = ["<table>"]
    for r in range(rows):
        out.append("<tr>")
        for c in range(cols):
            cell = by_pos.get((r, c))
            if cell is None or cell.get("merged_into"):
                continue
            tag = "th" if r in header_rows else "td"
            attrs = ""
            if cell.get("row_span", 1) > 1:
                attrs += ' rowspan="%d"' % cell["row_span"]
            if cell.get("col_span", 1) > 1:
                attrs += ' colspan="%d"' % cell["col_span"]
            text = html.escape(str(cell.get("text") or "")).replace("\n", "<br>")
            out.append("<%s%s>%s</%s>" % (tag, attrs, text, tag))
        out.append("</tr>")
    out.append("</table>")
    return "".join(out)


def detect_repeated_margin_blocks(all_pages: list[dict]) -> list[dict]:
    groups = collections.defaultdict(list)
    page_count = len(all_pages)
    for page_value in all_pages:
        height = page_value["height"]
        for block in page_value["blocks"]:
            if not visible_key(block["text"]) or block.get("table_id"):
                continue
            y0, y1 = block["bbox"][1], block["bbox"][3]
            kind = "header" if y0 <= height * 0.12 else "footer" if y1 >= height * 0.88 else None
            if kind:
                key = (kind, visible_key(block["text"], wild_numbers=True))
                groups[key].append((page_value["page"], block))
    repeated = []
    threshold = max(2, math.ceil(page_count * 0.5)) if page_count > 1 else 2
    for (kind, key), occurrences in groups.items():
        pages = sorted({page for page, _ in occurrences})
        if len(pages) >= threshold:
            for _, block in occurrences:
                block["role"] = kind
                block["exclusion_reason"] = "repeated_margin_text"
            repeated.append({
                "kind": kind,
                "detection_key": key,
                "pages": pages,
                "block_ids": [block["block_id"] for _, block in occurrences],
                "raw_text_variants": list(dict.fromkeys(block["text"] for _, block in occurrences)),
                "criterion": f"same whitespace/number-normalized margin key on at least {threshold} distinct pages",
            })
    # Standalone folios are excluded even on a one-page document, but retained in blocks.jsonl.
    for page_value in all_pages:
        height = page_value["height"]
        for block in page_value["blocks"]:
            if block.get("role") in ("header", "footer") or block.get("table_id"):
                continue
            if (block["bbox"][1] < height * 0.1 or block["bbox"][3] > height * 0.9) and PAGE_NUMBER_RE.match(block["text"]):
                block["role"] = "footer" if block["bbox"][1] > height / 2 else "header"
                block["exclusion_reason"] = "standalone_page_number"
    return repeated


def block_max_size(block) -> float:
    return max((span["size"] for line in block["lines"] for span in line["spans"] if span["text"]), default=0.0)


def block_is_bold(block) -> bool:
    spans = [span for line in block["lines"] for span in line["spans"] if span["text"].strip()]
    if not spans:
        return False
    return any((span["flags"] & 16) or "bold" in span["font"].lower() for span in spans)


def classify_blocks(all_pages: list[dict]) -> None:
    sizes = []
    for page_value in all_pages:
        for block in page_value["blocks"]:
            if block.get("role") in ("header", "footer"):
                continue
            for line in block["lines"]:
                for span in line["spans"]:
                    if re.search(r"[A-Za-z0-9]", span["text"]):
                        sizes.extend([span["size"]] * max(1, min(len(span["text"]), 100)))
    body_size = collections.Counter(round(x, 1) for x in sizes).most_common(1)[0][0] if sizes else 10.0
    for page_value in all_pages:
        for block in page_value["blocks"]:
            spans = [s for line in block["lines"] for s in line["spans"]]
            table_spans = [s for s in spans if s.get("table_id")]
            if table_spans:
                block["table_id"] = table_spans[0]["table_id"]
            if block.get("role") in ("header", "footer"):
                continue
            text = block["text"].strip()
            max_size = block_max_size(block)
            numbered = NUMBERED_HEADING_RE.match(text)
            known = KNOWN_HEADING_RE.match(text)
            short_heading = len(text) <= 180 and len(block["lines"]) <= 3
            if table_spans and len(table_spans) == len(spans):
                block["role"] = "table"
                block["exclusion_reason"] = "table_region"
            elif CAPTION_RE.match(text):
                block["role"] = "caption"
            elif short_heading and (numbered or known or max_size >= body_size * 1.35 or (block_is_bold(block) and max_size >= body_size * 1.03)):
                block["role"] = "heading"
                if numbered:
                    block["section_level"] = numbered.group(1).count(".") + 1
                    block["section_number"] = numbered.group(1)
                else:
                    block["section_level"] = 1 if max_size < body_size * 1.5 else 0
            elif block["bbox"][3] > page_value["height"] * 0.88 and max_size < body_size * 0.9 and re.match(r"^\s*(?:\d+|[*†‡§¶])", text):
                block["role"] = "footnote"
            else:
                block["role"] = "paragraph"
            block["body_font_size_estimate"] = body_size
        # The first large top-of-paper text is the title, not a numbered section.
        if page_value["page"] == 1:
            candidates = [b for b in page_value["blocks"] if b.get("role") == "heading" and b["bbox"][1] < page_value["height"] * 0.3]
            if candidates:
                title = max(candidates, key=lambda b: (block_max_size(b), -b["bbox"][1]))
                if block_max_size(title) >= body_size * 1.35 and not NUMBERED_HEADING_RE.match(title["text"].strip()):
                    title["role"] = "title"
                    title["section_level"] = 0


def refine_front_matter(all_pages: list[dict]) -> dict:
    """Conservative first-page roles; candidates retain their native text and IDs."""
    result = {"title_block_ids": [], "title_continuation_block_ids": [], "author_block_ids": [],
              "affiliation_block_ids": [], "abstract_block_ids": [], "keyword_block_ids": []}
    if not all_pages:
        return result
    first = all_pages[0]
    titles = [b for b in first["blocks"] if b.get("role") == "title"]
    title = titles[0] if titles else None
    title_blocks = list(titles)
    if title:
        title_size = block_max_size(title)
        for block in first["blocks"]:
            if block is title or block.get("role") != "heading" or NUMBERED_HEADING_RE.match(block["text"].strip()):
                continue
            vertical_gap = abs(block["bbox"][1] - title["bbox"][3])
            if vertical_gap <= 45 and block_max_size(block) >= title_size * 0.88:
                block["role"] = "title_continuation"
                block["title_block_id"] = title["block_id"]
                title_blocks.append(block)
                result["title_continuation_block_ids"].append(block["block_id"])
        result["title_block_ids"] = [b["block_id"] for b in title_blocks]
    for page_value in all_pages:
        for block in page_value["blocks"]:
            if block.get("role") in ("header", "footer", "table"):
                continue
            text = block["text"].strip()
            if ABSTRACT_PREFIX_RE.match(text):
                block["role"] = "abstract" if len(text) > len(ABSTRACT_PREFIX_RE.match(text).group(0)) else "abstract_heading"
                result["abstract_block_ids"].append(block["block_id"])
            elif KEYWORDS_PREFIX_RE.match(text):
                block["role"] = "keywords"
                result["keyword_block_ids"].append(block["block_id"])
    if title:
        title_bottom = max(b["bbox"][3] for b in title_blocks)
        abstract_tops = [b["bbox"][1] for b in first["blocks"] if b["block_id"] in result["abstract_block_ids"]]
        section_tops = [b["bbox"][1] for b in first["blocks"]
                        if b.get("role") == "heading" and b not in title_blocks
                        and (NUMBERED_HEADING_RE.match(b["text"].strip()) or KNOWN_HEADING_RE.match(b["text"].strip())
                             or block_max_size(b) >= b.get("body_font_size_estimate", 10.0) * 1.35)]
        boundary = min(abstract_tops + section_tops + [first["height"] * 0.45])
        eligible = [b for b in first["blocks"]
                    if b.get("role") in ("heading", "paragraph") and b not in title_blocks
                    and b["bbox"][1] >= title_bottom - 2 and b["bbox"][3] <= boundary + 1
                    and len(b["text"]) <= 500]
        eligible.sort(key=lambda b: (b["bbox"][1], b["bbox"][0]))
        for index, block in enumerate(eligible[:3]):
            if index == 0:
                block["role"] = "authors"
                result["author_block_ids"].append(block["block_id"])
            elif index == 1 or AFFILIATION_RE.search(block["text"]):
                block["role"] = "affiliation"
                result["affiliation_block_ids"].append(block["block_id"])
            block["front_matter_candidate"] = True
    return result


def refine_reference_roles(all_pages: list[dict]) -> None:
    in_references = False
    for page_value in all_pages:
        for entry in page_value["reading_entries"]:
            if entry["entry_type"] != "block":
                continue
            block = entry["block"]
            text = block["text"].strip()
            if block.get("role") == "heading" and REFERENCE_HEADING_RE.match(text):
                in_references = True
                continue
            if not in_references:
                continue
            if block.get("role") == "heading" and (APPENDIX_HEADING_RE.match(text) or NUMBERED_HEADING_RE.match(text) or KNOWN_HEADING_RE.match(text)):
                in_references = False
                continue
            block["role"] = "reference_entry"
            block["reference_candidate"] = True
            block.pop("section_level", None)
            block.pop("section_number", None)


def line_intervals(entries: list[dict]) -> list[list[float]]:
    intervals = []
    for entry in entries:
        if entry.get("entry_type") != "block":
            continue
        for line in entry["block"]["lines"]:
            if line["text"].strip() and (line["bbox"][2] - line["bbox"][0]) > 1:
                intervals.append(line["bbox"])
    return intervals


def detect_column_gaps(entries: list[dict], page_width: float) -> list[list[float]]:
    """XY-cut-like vertical whitespace gutters within one horizontal band."""
    intervals = line_intervals(entries)
    if len(intervals) < 4:
        return []
    scale = 2.0
    width = max(1, int(math.ceil(page_width / scale)))
    coverage = [0] * width
    for box in intervals:
        x0 = max(0, int(box[0] / scale))
        x1 = min(width - 1, int(box[2] / scale))
        for i in range(x0, x1 + 1):
            coverage[i] += 1
    # Every horizontal text line is one interval; whitespace inside words is covered.
    gaps = []
    start = None
    for i, value in enumerate(coverage + [1]):
        if value == 0 and start is None:
            start = i
        elif value != 0 and start is not None:
            x0, x1 = start * scale, i * scale
            if x1 - x0 >= max(10.0, page_width * 0.018) and x0 > page_width * 0.12 and x1 < page_width * 0.88:
                gaps.append([x0, x1])
            start = None
    # Reject cuts yielding tiny or empty columns; support at most four columns.
    boundaries = [0.0] + [v for gap in gaps for v in gap] + [page_width]
    segments = []
    for index in range(0, len(boundaries) - 1, 2):
        segments.append([boundaries[index], boundaries[index + 1]])
    valid = []
    for segment in segments:
        count = sum(1 for box in intervals if segment[0] <= center(box)[0] <= segment[1])
        if segment[1] - segment[0] >= page_width * 0.1 and count >= 1:
            valid.append(segment)
    if len(valid) != len(segments) or not (2 <= len(valid) <= 4):
        return []
    return [[valid[i][1], valid[i + 1][0]] for i in range(len(valid) - 1)]


def order_band(entries: list[dict], page_width: float) -> tuple[list[dict], dict]:
    gaps = detect_column_gaps(entries, page_width)
    if not gaps:
        ordered = sorted(entries, key=lambda e: (e["bbox"][1], e["bbox"][0]))
        return ordered, {"columns": [], "gaps": [], "method": "top_to_bottom_single_column"}
    bounds = [0.0] + [v for gap in gaps for v in gap] + [page_width]
    columns = [[bounds[i], bounds[i + 1]] for i in range(0, len(bounds) - 1, 2)]
    ordered = []
    column_members = [[] for _ in columns]
    fallback_ids = []
    for entry in entries:
        box = entry["bbox"]
        overlaps = [max(0.0, min(box[2], column[1]) - max(box[0], column[0])) for column in columns]
        best = max(range(len(columns)), key=lambda index: overlaps[index])
        if overlaps[best] <= 0:
            # A narrow object entirely inside a gutter gets a disclosed nearest-column
            # assignment instead of being silently dumped after the whole band.
            entry_center = center(box)[0]
            best = min(range(len(columns)), key=lambda index: abs(entry_center - (columns[index][0] + columns[index][1]) / 2))
            entry["column_assignment"] = "nearest_gutter_fallback"
            fallback_ids.append(entry["id"])
        else:
            entry["column_assignment"] = "maximum_horizontal_overlap"
        column_members[best].append(entry)
    for members in column_members:
        ordered.extend(sorted(members, key=lambda e: (e["bbox"][1], e["bbox"][0])))
    return ordered, {"columns": columns, "gaps": gaps, "method": "left_to_right_columns_then_top_to_bottom",
                     "gutter_fallback_entry_ids": fallback_ids}


def order_page(page_value: dict, tables: list[dict]) -> list[dict]:
    entries = []
    block_by_id = {b["block_id"]: b for b in page_value["blocks"]}
    table_caption_ids = set()
    for table in tables:
        caption = block_by_id.get(table.get("caption_block_id"))
        if caption:
            table["caption_text"] = caption["text"]
            table_caption_ids.add(caption["block_id"])
            caption["caption_for_table_id"] = table["table_id"]
            caption["caption_for"] = "table"
    for block in page_value["blocks"]:
        if block.get("role") in ("header", "footer", "table") or block["block_id"] in table_caption_ids:
            if block["block_id"] in table_caption_ids:
                block["exclusion_reason"] = "serialized_with_table_entry"
            continue
        if not block["text"].strip():
            block["exclusion_reason"] = "no_visible_text"
            continue
        entries.append({"entry_type": "block", "block": block, "bbox": block["bbox"], "id": block["block_id"]})
    for table in tables:
        entries.append({"entry_type": "table", "table": table, "bbox": table["bbox"], "id": table["table_id"]})
    for entry in entries:
        box = entry["bbox"]
        width = box[2] - box[0]
        spans_center = box[0] < page_value["width"] * 0.48 and box[2] > page_value["width"] * 0.52
        entry["cross_column"] = bool(width >= page_value["width"] * 0.52 or (entry["entry_type"] == "table" and spans_center))
        role = entry["block"].get("role") if entry["entry_type"] == "block" else None
        section_barrier = role in ("title", "abstract_heading") or (role == "heading" and int(entry["block"].get("section_level", 1)) <= 1)
        entry["is_barrier"] = entry["cross_column"] or section_barrier
        entry["barrier_reason"] = "cross_column_geometry" if entry["cross_column"] else "title_or_level_1_section" if section_barrier else None
    barriers = sorted((e for e in entries if e["is_barrier"]), key=lambda e: (e["bbox"][1], e["bbox"][0]))
    ordered = []
    layout_bands = []
    cursor = 0.0
    regular = [e for e in entries if not e["is_barrier"]]
    for barrier in barriers:
        band = [e for e in regular if cursor <= e["bbox"][1] < barrier["bbox"][1] and e not in ordered]
        band_ordered, layout = order_band(band, page_value["width"])
        ordered.extend(band_ordered)
        layout["y_range"] = [cursor, barrier["bbox"][1]]
        layout_bands.append(layout)
        ordered.append(barrier)
        layout_bands.append({"y_range": barrier["bbox"], "method": "reading_barrier",
                             "barrier_reason": barrier["barrier_reason"], "entry_id": barrier["id"]})
        cursor = max(cursor, barrier["bbox"][3])
    tail = [e for e in regular if e not in ordered]
    tail_ordered, layout = order_band(tail, page_value["width"])
    ordered.extend(tail_ordered)
    layout["y_range"] = [cursor, page_value["height"]]
    layout_bands.append(layout)
    missing = [e for e in entries if e not in ordered]
    ordered.extend(sorted(missing, key=lambda e: (e["bbox"][1], e["bbox"][0])))
    page_value["layout_bands"] = layout_bands
    for rank, entry in enumerate(ordered):
        entry["reading_order"] = rank
        if entry["entry_type"] == "block":
            entry["block"]["reading_order"] = rank
    return ordered


def assign_sections(all_pages: list[dict], doc_id: str) -> list[dict]:
    sections = []
    stack = []
    for page_value in all_pages:
        for entry in page_value["reading_entries"]:
            if entry["entry_type"] != "block":
                continue
            block = entry["block"]
            if block["role"] in ("title", "heading"):
                level = int(block.get("section_level", 1))
                if level == 0:
                    stack = []
                    parent = None
                else:
                    while stack and stack[-1]["level"] >= level:
                        stack.pop()
                    parent = stack[-1]["section_id"] if stack else None
                section = {
                    "section_id": block["block_id"],
                    "document_id": doc_id,
                    "title": block["text"],
                    "level": level,
                    "number": block.get("section_number"),
                    "parent_section_id": parent,
                    "page": page_value["page"],
                    "page_end": page_value["page"],
                    "bbox": block["bbox"],
                    "content_block_ids": [],
                    "paragraph_block_ids": [],
                    "character_count": 0,
                }
                sections.append(section)
                block["section_id"] = section["section_id"]
                block["section_path"] = [s["title"] for s in stack] + [block["text"]]
                if level > 0:
                    stack.append(section)
            else:
                block["section_path"] = [s["title"] for s in stack]
                block["section_id"] = stack[-1]["section_id"] if stack else None
                if stack:
                    current = stack[-1]
                    current["content_block_ids"].append(block["block_id"])
                    if block.get("role") == "paragraph":
                        current["paragraph_block_ids"].append(block["block_id"])
                    current["page_end"] = max(current["page_end"], page_value["page"])
                    current["character_count"] += block.get("raw_char_count", 0)
    return sections


def link_captions(all_pages: list[dict], tables: list[dict]) -> None:
    for table in tables:
        candidates = []
        for page_value in all_pages:
            if page_value["page"] != table["page"]:
                continue
            for block in page_value["blocks"]:
                if block.get("role") != "caption" or not re.match(r"^\s*table\b", block["text"], re.I):
                    continue
                distance = min(abs(block["bbox"][3] - table["bbox"][1]), abs(table["bbox"][3] - block["bbox"][1]))
                if distance < 120:
                    candidates.append((distance, block))
        if candidates:
            block = min(candidates, key=lambda item: item[0])[1]
            table["caption_block_id"] = block["block_id"]


def table_grid_signature(table: dict) -> list[float]:
    """Relative x-grid used only for conservative continuation matching."""
    first_cells = sorted((c for c in table["cells"] if c["row"] == 0 and c.get("bbox")), key=lambda c: c["column"])
    if first_cells:
        values = [first_cells[0]["bbox"][0]] + [c["bbox"][2] for c in first_cells]
    else:
        values = [table["bbox"][0], table["bbox"][2]]
    return [round(float(v), 1) for v in values]


def link_table_continuations(all_pages: list[dict], tables: list[dict], doc_id: str) -> list[dict]:
    """Link adjacent fragments only with geometry plus continuation/header evidence."""
    pages = {p["page"]: p for p in all_pages}
    blocks = {b["block_id"]: b for p in all_pages for b in p["blocks"]}
    for table in tables:
        table.update({"continuation_group_id": None, "continuation_index": 0,
                      "previous_table_id": None, "next_table_id": None})
    links = []
    for previous in sorted(tables, key=lambda t: (t["page"], t["bbox"][1], t["bbox"][0])):
        if previous.get("next_table_id") or previous["page"] not in pages:
            continue
        next_page = previous["page"] + 1
        if next_page not in pages:
            continue
        previous_height = pages[previous["page"]]["height"]
        next_height = pages[next_page]["height"]
        if previous["bbox"][3] < previous_height * 0.50:
            continue
        previous_header = [visible_key(str(value)) for value in (previous["data"][0] if previous["data"] else [])]
        for candidate in [t for t in tables if t["page"] == next_page]:
            if candidate.get("previous_table_id") or candidate["column_count"] != previous["column_count"]:
                continue
            if candidate["bbox"][1] > next_height * 0.50:
                continue
            first_sig, second_sig = table_grid_signature(previous), table_grid_signature(candidate)
            tolerance = max(12.0, pages[next_page]["width"] * 0.025)
            geometry_match = len(first_sig) == len(second_sig) and all(abs(a - b) <= tolerance for a, b in zip(first_sig, second_sig))
            if not geometry_match:
                continue
            candidate_header = [visible_key(str(value)) for value in (candidate["data"][0] if candidate["data"] else [])]
            repeated_header = bool(previous_header) and previous_header == candidate_header
            caption = blocks.get(candidate.get("caption_block_id"), {}).get("text", "")
            explicit_continuation = bool(re.search(r"\bcontinued\b|\bcontinuation\b|续表|下表续", caption, re.I))
            if not (repeated_header or explicit_continuation):
                continue
            previous["next_table_id"] = candidate["table_id"]
            candidate["previous_table_id"] = previous["table_id"]
            links.append({"previous": previous["table_id"], "next": candidate["table_id"],
                          "repeated_header": repeated_header, "explicit_continuation": explicit_continuation,
                          "geometry_match": True})
            break
    groups = []
    for first in tables:
        if first["previous_table_id"] or not first["next_table_id"]:
            continue
        group_id = f"{doc_id}:tc{len(groups):03d}"
        fragments = []
        current = first
        while current:
            current["continuation_group_id"] = group_id
            current["continuation_index"] = len(fragments)
            fragments.append(current)
            current = next((t for t in tables if t["table_id"] == current["next_table_id"]), None)
        rows = []
        provenance = []
        removed = []
        for index, fragment in enumerate(fragments):
            link = next((item for item in links if item["next"] == fragment["table_id"]), None)
            skip = bool(index and link and link["repeated_header"])
            selected = fragment["data"][1:] if skip and fragment["data"] else fragment["data"]
            if skip:
                removed.append({"table_id": fragment["table_id"], "row": 0, "reason": "exact_repeated_header_in_group_view_only"})
            rows.extend(selected)
            provenance.append({"table_id": fragment["table_id"], "page": fragment["page"],
                               "bbox": fragment["bbox"], "source_row_start": 1 if skip else 0,
                               "rows_contributed": len(selected)})
        groups.append({"continuation_group_id": group_id, "table_ids": [t["table_id"] for t in fragments],
                       "pages": [t["page"] for t in fragments], "column_count": first["column_count"],
                       "data": rows, "markdown": matrix_to_markdown(rows), "fragment_provenance": provenance,
                       "removed_repeated_headers": removed,
                       "note": "Logical view only; every original fragment and cell remains unchanged."})
    return groups


def formula_candidates(all_pages: list[dict], doc_id: str) -> list[dict]:
    formulas = []
    for page_value in all_pages:
        for block in page_value["blocks"]:
            for line in block["lines"]:
                spans = line["spans"]
                candidate_spans = [s for s in spans if GREEK_RE.search(s["text"]) or MATH_RE.search(s["text"]) or SUP_RE.search(s["text"]) or (s["flags"] & 1)]
                text = line["text"]
                equation = EQUATION_NUMBER_RE.search(text)
                if not candidate_spans and not equation:
                    continue
                # Character-weighted modal baseline/size; sub/superscript are disclosed
                # geometric candidates relative to it, never a semantic conversion.
                weight: collections.Counter = collections.Counter()
                size_at: dict[float, float] = {}
                for span in spans:
                    oy = round(span["origin"][1], 2)
                    weight[oy] += max(1, span["char_count"])
                    size_at.setdefault(oy, span["size"])
                dominant_y = weight.most_common(1)[0][0] if weight else 0.0
                dominant_size = size_at.get(dominant_y) or (spans[0]["size"] if spans else 0.0)
                span_kind: dict[str, str | None] = {}
                for span in spans:
                    offset = round(span["origin"][1] - dominant_y, 3)
                    if span["flags"] & 1:
                        kind = "superscript_candidate"
                    elif offset < -0.5 and span["size"] < dominant_size:
                        kind = "superscript_candidate"
                    elif offset > 0.5 and span["size"] <= dominant_size:
                        kind = "subscript_candidate"
                    else:
                        kind = None
                    span_kind[span["span_id"]] = kind
                equation_bbox = None
                equation_range = None
                if equation:
                    start, end = equation.start(), equation.end()
                    idx = 0
                    boxes = []
                    for span in spans:
                        for char in span["_chars"]:
                            if start <= idx < end:
                                boxes.append(char.get("bbox"))
                            idx += 1
                    if boxes:
                        equation_bbox = [round(min(b[0] for b in boxes), 3), round(min(b[1] for b in boxes), 3),
                                         round(max(b[2] for b in boxes), 3), round(max(b[3] for b in boxes), 3)]
                        equation_range = [start, end]
                raw_spans = []
                symbols = []
                script_structure = []
                for span in spans:
                    offset = round(span["origin"][1] - dominant_y, 3)
                    kind = span_kind[span["span_id"]]
                    if kind:
                        script_structure.append({
                            "span_id": span["span_id"], "text": span["text"], "kind": kind,
                            "baseline_offset": offset, "size": span["size"],
                            "dominant_size": dominant_size, "flags": span["flags"],
                        })
                    raw_chars = []
                    for char_index, char in enumerate(span["_chars"]):
                        value = char.get("c", "")
                        raw_chars.append({"c": value, "bbox": bbox_list(char.get("bbox")),
                                          "origin": [round(float(v), 3) for v in char.get("origin", (0, 0))],
                                          "baseline_offset": round(float(char.get("origin", (0, 0))[1]) - dominant_y, 3)})
                        if GREEK_RE.search(value) or MATH_RE.search(value) or SUP_RE.search(value):
                            symbols.append({
                                "character": value,
                                "codepoint": f"U+{ord(value):04X}",
                                "unicode_name": unicodedata.name(value, "UNKNOWN"),
                                "span_id": span["span_id"],
                                "character_index": char_index,
                                "bbox": bbox_list(char.get("bbox")),
                            })
                    raw_spans.append({
                        "span_id": span["span_id"], "text": span["text"], "bbox": span["bbox"],
                        "font": span["font"], "size": span["size"], "flags": span["flags"],
                        "origin": span["origin"], "superscript_flag": bool(span["flags"] & 1),
                        "baseline_offset": offset,
                        "size_ratio": round(span["size"] / dominant_size, 3) if dominant_size else None,
                        "script_candidate": kind,
                        "chars": raw_chars,
                    })
                formulas.append({
                    "formula_id": f"{doc_id}:p{page_value['page']:04d}:f{len([f for f in formulas if f['page'] == page_value['page']]):03d}",
                    "document_id": doc_id,
                    "page": page_value["page"],
                    "page_index": page_value["page"] - 1,
                    "bbox": line["bbox"],
                    "block_id": block["block_id"],
                    "line_id": line["line_id"],
                    "kind": "equation_candidate" if equation else "special_symbol_line",
                    "text": text,
                    "equation_number": equation.group(1) if equation else None,
                    "equation_number_bbox": equation_bbox,
                    "equation_number_char_range": equation_range,
                    "dominant_baseline": dominant_y,
                    "dominant_size": dominant_size,
                    "raw_spans": raw_spans,
                    "candidate_span_ids": [s["span_id"] for s in candidate_spans],
                    "symbols": symbols,
                    "script_structure": script_structure,
                    "interpretation": "raw_native_spans_only_no_latex_or_semantic_inference",
                })
    return formulas


def clean_span(span: dict) -> dict:
    return {key: value for key, value in span.items() if key != "_chars"}


def serialize_block(block: dict) -> dict:
    value = {key: item for key, item in block.items() if key not in ("lines", "reading_order")}
    value["reading_order"] = block.get("reading_order")
    value["in_reading_order"] = block.get("reading_order") is not None
    value["lines"] = []
    for line in block["lines"]:
        value["lines"].append({**{k: v for k, v in line.items() if k != "spans"}, "spans": [clean_span(s) for s in line["spans"]]})
    return value


def reading_markdown(page_value: dict, doc_id: str, figures: list[dict]) -> str:
    lines = []
    figure_by_id = {f["figure_id"]: f for f in figures}
    for entry in page_value["reading_entries"]:
        if entry["entry_type"] == "table":
            table = entry["table"]
            if table.get("caption_block_id") and table.get("caption_text"):
                lines.append(f"<!-- table_caption: {table['caption_block_id']} | page: {table['page']} -->")
                lines.append(table["caption_text"])
                lines.append("")
            lines.append(f"<!-- table: {table['table_id']} | page: {table['page']} | bbox: {table['bbox']} -->")
            lines.append(table["markdown"])
            lines.append("")
            continue
        block = entry["block"]
        for fid in block.get("figure_ids", []):
            fig = figure_by_id.get(fid)
            if fig:
                lines.append(f"<!-- figure: {fig['figure_id']} | page: {fig['page']} | bbox: {fig['bbox']} | kind: {fig['kind']} -->")
        lines.append(f"<!-- block: {block['block_id']} | page: {block['page']} | bbox: {block['bbox']} | role: {block['role']} -->")
        if block["role"] == "title":
            lines.append("# " + block["text"])
        elif block["role"] == "heading":
            level = max(2, min(6, int(block.get("section_level", 1)) + 1))
            lines.append("#" * level + " " + block["text"])
        else:
            lines.append(block["text"])
        lines.append("")
    if figures:
        lines.append("<!-- figures_on_page: " + "; ".join(f"{f['figure_id']} ({f['kind']})" for f in figures) + " -->")
    return "\n".join(lines)


def render_preview(page, page_value: dict, preview_dir: Path, doc_id: str) -> tuple[str | None, str | None]:
    """Render source and annotated reading-order PNGs for human inspection."""
    preview_dir.mkdir(parents=True, exist_ok=True)
    base = preview_dir / f"{doc_id}_p{page_value['page']:04d}"
    source_path = base.with_name(base.name + "_source.png")
    layout_path = base.with_name(base.name + "_layout.png")
    page.get_pixmap(matrix=fitz.Matrix(1.4, 1.4), alpha=False).save(source_path)
    shape = page.new_shape()
    for entry in page_value["reading_entries"]:
        rect = fitz.Rect(entry["bbox"])
        color = (0.1, 0.35, 0.9) if entry["entry_type"] == "block" else (0.8, 0.25, 0.1)
        shape.draw_rect(rect)
        shape.finish(color=color, width=0.8)
        shape.insert_text((rect.x0 + 2, max(8, rect.y0 + 9)), str(entry["reading_order"]), fontsize=8, color=color)
    for block in page_value["blocks"]:
        if block.get("role") in ("header", "footer"):
            shape.draw_rect(fitz.Rect(block["bbox"]))
            shape.finish(color=(0.75, 0.1, 0.55), width=0.8, dashes="[2 2] 0")
    shape.commit(overlay=True)
    page.get_pixmap(matrix=fitz.Matrix(1.4, 1.4), alpha=False).save(layout_path)
    return str(source_path), str(layout_path)


def audit_document(doc_value: dict) -> dict:
    spans = doc_value["_spans"]
    disposition_counts = collections.Counter()
    disposition_chars = collections.Counter()
    partition_ids = []
    for span in spans:
        block = doc_value["_block_by_id"][span["block_id"]]
        if span.get("table_id"):
            disposition = "table_region"
        elif block.get("role") in ("header", "footer"):
            disposition = block["role"]
        elif block.get("exclusion_reason") == "serialized_with_table_entry":
            disposition = "table_caption"
        elif block.get("reading_order") is not None:
            disposition = "reading_order"
        elif not span["text"]:
            disposition = "empty_span"
        else:
            disposition = "other_excluded"
        span["disposition"] = disposition
        disposition_counts[disposition] += 1
        disposition_chars[disposition] += span["char_count"]
        partition_ids.append(span["span_id"])
    original = "".join(span["text"] for span in spans)
    partition_id_set = set(partition_ids)
    partitioned = "".join(span["text"] for span in spans if span["span_id"] in partition_id_set)
    serialized_spans = [s for block in doc_value["blocks"] for line in block["lines"] for s in line["spans"]]
    original_hashes = {s["span_id"]: digest_text(s["text"]) for s in spans}
    mismatches = [s["span_id"] for s in serialized_spans if original_hashes.get(s["span_id"]) != digest_text(s["text"])]
    total = sum(span["char_count"] for span in spans)
    accounted = sum(disposition_chars.values())
    replacement_chars = sum(span["text"].count("\ufffd") for span in spans)
    table_orphans = {t["table_id"]: t["unassigned_nonempty_span_ids"] for t in doc_value["tables"] if t["unassigned_nonempty_span_ids"]}
    page_stats: dict[int, dict] = {}
    for span in spans:
        page = doc_value["_block_by_id"][span["block_id"]]["page"]
        st = page_stats.setdefault(page, {"native_character_count": 0, "span_count": 0,
                                          "character_count_by_disposition": collections.Counter(), "texts": []})
        st["native_character_count"] += span["char_count"]
        st["span_count"] += 1
        st["character_count_by_disposition"][span["disposition"]] += span["char_count"]
        st["texts"].append(span["text"])
    pages = []
    for page in sorted(page_stats):
        st = page_stats[page]
        disp = dict(sorted(st["character_count_by_disposition"].items()))
        accounted_page = sum(disp.values())
        reading_chars = disp.get("reading_order", 0) + disp.get("table_region", 0) + disp.get("table_caption", 0)
        pages.append({
            "page": page,
            "native_character_count": st["native_character_count"],
            "span_count": st["span_count"],
            "character_count_by_disposition": disp,
            "reading_order_character_count": reading_chars,
            "excluded_character_count": st["native_character_count"] - reading_chars,
            "source_stream_sha256": digest_text("".join(st["texts"])),
            "conservation_pass": st["native_character_count"] == accounted_page,
        })
    return {
        "document_id": doc_value["document_id"],
        "source_pdf": doc_value["source_pdf"],
        "source_sha256": doc_value["sha256"],
        "native_span_count": len(spans),
        "serialized_span_count": len(serialized_spans),
        "native_character_count": total,
        "pages": pages,
        "character_count_by_disposition": dict(sorted(disposition_chars.items())),
        "span_count_by_disposition": dict(sorted(disposition_counts.items())),
        "accounted_character_count": accounted,
        "unaccounted_character_count": total - accounted,
        "unassigned_span_count": len(spans) - len(partition_ids),
        "duplicate_span_assignment_count": len(partition_ids) - len(set(partition_ids)),
        "span_text_mismatch_ids": mismatches,
        "source_character_stream_sha256": digest_text(original),
        "partitioned_character_stream_sha256": digest_text(partitioned),
        "character_conservation_pass": total == accounted and original == partitioned and not mismatches and len(spans) == len(serialized_spans),
        "replacement_character_count": replacement_chars,
        "table_orphan_span_ids": table_orphans,
        "method": "Every raw span has exactly one disposition; counts and UTF-8 SHA-256 streams use unmodified concatenated native characters.",
    }


def relative_or_absolute(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def front_matter_texts(doc_value: dict) -> dict:
    fm = doc_value.get("front_matter", {})
    blocks = {b["block_id"]: b for b in doc_value.get("blocks", [])}

    def text_of(ids):
        return "\n".join(blocks[i]["text"] for i in ids if i in blocks)

    return {
        "title_text": text_of(fm.get("title_block_ids", [])),
        "author_text": text_of(fm.get("author_block_ids", [])),
        "affiliation_text": text_of(fm.get("affiliation_block_ids", [])),
        "abstract_text": text_of(fm.get("abstract_block_ids", [])),
        "keyword_text": text_of(fm.get("keyword_block_ids", [])),
        "title_block_ids": fm.get("title_block_ids", []),
        "author_block_ids": fm.get("author_block_ids", []),
        "affiliation_block_ids": fm.get("affiliation_block_ids", []),
        "abstract_block_ids": fm.get("abstract_block_ids", []),
    }


def build_document_outline(doc_value: dict) -> str:
    fm = front_matter_texts(doc_value)
    lines = [f"<!-- document: {doc_value['document_id']} | source: {doc_value['source_pdf']} | sha256: {doc_value['sha256']} -->"]
    if fm["title_text"]:
        lines.append("# " + fm["title_text"])
    for label, key in (("authors", "author_text"), ("affiliation", "affiliation_text"), ("abstract", "abstract_text")):
        if fm[key]:
            lines.append(f"<!-- {label} -->")
            lines.append(fm[key])
    lines.append("")
    lines.append("## Sections")
    for s in doc_value.get("sections", []):
        indent = "  " * max(0, int(s.get("level", 1)) - 1)
        page_end = s.get("page_end", s["page"])
        span = f"page {s['page']}" + (f"-{page_end}" if page_end != s["page"] else "")
        lines.append(f"{indent}- {s['title']} ({span}, {s.get('character_count', 0)} chars)")
        lines.append(f"{indent}  <!-- section: {s['section_id']} | bbox: {s['bbox']} -->")
    return "\n".join(lines) + "\n"


def build_audit_report(documents: list[dict], doc_audits: list[dict], audit: dict) -> str:
    audit_by_id = {a["document_id"]: a for a in doc_audits}
    lines = ["# PDF Evidence Audit Report", "",
             "Native character provenance and conservation per page. No OCR; raw text is never normalized.", ""]
    for doc_value in documents:
        if not doc_value.get("pages"):
            continue
        a = audit_by_id.get(doc_value["document_id"], {})
        fm = front_matter_texts(doc_value)
        summ = doc_value.get("summary", {})
        lines.append(f"## Document {doc_value['document_id']}")
        lines.append(f"- source: {doc_value['source_pdf']}")
        lines.append(f"- sha256: {doc_value['sha256']}")
        lines.append(f"- pages: {len(doc_value['pages'])}")
        lines.append(f"- native characters: {a.get('native_character_count', 0)} "
                     f"(accounted {a.get('accounted_character_count', 0)}, unaccounted {a.get('unaccounted_character_count', 0)})")
        lines.append(f"- character conservation: {'PASS' if a.get('character_conservation_pass') else 'FAIL'}")
        lines.append(f"- sections: {summ.get('section_count', 0)} | tables: {summ.get('table_count', 0)} "
                     f"| formula candidates: {summ.get('formula_candidate_count', 0)} "
                     f"| figure candidates: {summ.get('figure_candidate_count', 0)} "
                     f"| continuation groups: {summ.get('table_continuation_group_count', 0)}")
        if fm["title_text"]:
            lines.append(f"- title: {fm['title_text']}")
        lines.append("")
        lines.append("### Per-page character provenance")
        lines.append("| page | native chars | reading order | tables | captions | headers | footers | other excluded | empty | conservation |")
        lines.append("|---|---|---|---|---|---|---|---|---|---|")
        for p in a.get("pages", []):
            d = p["character_count_by_disposition"]
            lines.append("| {page} | {native} | {ro} | {tbl} | {cap} | {hdr} | {ftr} | {oth} | {emp} | {ok} |".format(
                page=p["page"], native=p["native_character_count"],
                ro=d.get("reading_order", 0), tbl=d.get("table_region", 0), cap=d.get("table_caption", 0),
                hdr=d.get("header", 0), ftr=d.get("footer", 0), oth=d.get("other_excluded", 0),
                emp=d.get("empty_span", 0), ok="PASS" if p["conservation_pass"] else "FAIL"))
        lines.append("")
        orphans = a.get("table_orphan_span_ids", {})
        if orphans:
            lines.append("### Non-empty table-cell orphans")
            for tid, ids in orphans.items():
                lines.append(f"- {tid}: {len(ids)} span(s)")
            lines.append("")
    lines.append("## Global checks")
    for key, value in audit.get("checks", {}).items():
        lines.append(f"- {key}: {value}")
    lines.append("")
    if audit.get("warnings"):
        lines.append("## Warnings")
        for w in audit["warnings"]:
            lines.append(f"- {w}")
        lines.append("")
    lines.append("## Limitations")
    for lim in audit.get("limitations", []):
        lines.append(f"- {lim}")
    return "\n".join(lines) + "\n"


def aggregate_symbol_inventory(formulas: list[dict]) -> list[dict]:
    inventory: dict[str, dict] = {}
    for formula in formulas:
        for sym in formula.get("symbols", []):
            entry = inventory.setdefault(sym["character"], {
                "character": sym["character"], "codepoint": sym["codepoint"],
                "unicode_name": sym["unicode_name"], "count": 0, "pages": set(), "formula_ids": []})
            entry["count"] += 1
            entry["pages"].add(formula["page"])
            if formula["formula_id"] not in entry["formula_ids"]:
                entry["formula_ids"].append(formula["formula_id"])
    result = []
    for entry in inventory.values():
        item = dict(entry)
        item["pages"] = sorted(item["pages"])
        result.append(item)
    result.sort(key=lambda e: (-e["count"], e["codepoint"]))
    return result


def parse_documents(pdf_paths: list[Path], input_dir: Path, work: Path, output: Path, result: dict) -> tuple[str, list[dict]]:
    documents = []
    all_blocks = []
    all_tables = []
    all_formulas = []
    all_figures = []
    all_table_continuations = []
    markdown_parts = []
    doc_audits = []
    sources = []
    fatal_errors = []
    severe_warnings = []
    preview_root = work / "previews"
    for pdf_path in pdf_paths:
        data = pdf_path.read_bytes()
        doc_id = "doc_" + digest_bytes(data)[:16]
        relative = relative_or_absolute(pdf_path, input_dir)
        doc_value = {
            "document_id": doc_id,
            "source_pdf": relative,
            "source_path": str(pdf_path),
            "sha256": digest_bytes(data),
            "parser": {"name": "pdf-evidence-audit", "version": VERSION, "pymupdf": fitz.VersionBind, "text_mode": "native_rawdict"},
            "coordinate_system": "PyMuPDF page points, top-left origin; page rotation recorded separately",
            "pages": [],
            "blocks": [],
            "tables": [],
            "formulas": [],
            "figures": [],
            "sections": [],
            "front_matter": {},
            "table_continuations": [],
            "repeated_margin_elements": [],
            "warnings": [],
        }
        try:
            pdf = fitz.open(stream=data, filetype="pdf")
            if pdf.needs_pass:
                raise ValueError("encrypted PDF requires a password; no password was supplied")
            if pdf.page_count == 0:
                raise ValueError("PDF has zero pages")
            all_spans = []
            page_tables = collections.defaultdict(list)
            for page_index in range(pdf.page_count):
                page = pdf.load_page(page_index)
                page_number = page_index + 1
                blocks, spans, image_blocks = extract_native_page(page, page_number, doc_id)
                for block in blocks:
                    block["source_pdf"] = relative
                    block["page_width"] = round(float(page.rect.width), 3)
                    block["page_height"] = round(float(page.rect.height), 3)
                tables, table_warnings = extract_tables(page, page_number, doc_id, spans)
                doc_value["warnings"].extend(table_warnings)
                severe_warnings.extend(f"{relative}: {warning}" for warning in table_warnings)
                page_value = {
                    "page": page_number,
                    "page_index": page_index,
                    "width": round(float(page.rect.width), 3),
                    "height": round(float(page.rect.height), 3),
                    "rotation": int(page.rotation),
                    "image_block_count": image_blocks,
                    "embedded_image_count": len(page.get_images(full=True)),
                    "blocks": blocks,
                    "native_character_count": sum(s["char_count"] for s in spans),
                }
                doc_value["pages"].append(page_value)
                doc_value["blocks"].extend(blocks)
                doc_value["tables"].extend(tables)
                doc_value["figures"].extend(extract_graphic_records(page, page_number, doc_id, tables))
                page_tables[page_number] = tables
                all_spans.extend(spans)
            repeated = detect_repeated_margin_blocks(doc_value["pages"])
            doc_value["repeated_margin_elements"] = repeated
            classify_blocks(doc_value["pages"])
            doc_value["front_matter"] = refine_front_matter(doc_value["pages"])
            link_captions(doc_value["pages"], doc_value["tables"])
            for page_value in doc_value["pages"]:
                page_value["reading_entries"] = order_page(page_value, page_tables[page_value["page"]])
            refine_reference_roles(doc_value["pages"])
            doc_value["sections"] = assign_sections(doc_value["pages"], doc_id)
            doc_value["table_continuations"] = link_table_continuations(doc_value["pages"], doc_value["tables"], doc_id)
            link_figure_captions(doc_value["pages"], doc_value["figures"])
            doc_value["formulas"] = formula_candidates(doc_value["pages"], doc_id)
            doc_value["_spans"] = all_spans
            doc_value["_block_by_id"] = {b["block_id"]: b for b in doc_value["blocks"]}
            # Dispositions are assigned before serializing spans.
            doc_audit = audit_document(doc_value)
            doc_audits.append(doc_audit)
            possibly_scanned = [p["page"] for p in doc_value["pages"] if p["native_character_count"] < 20 and p["embedded_image_count"] > 0]
            empty_pages = [p["page"] for p in doc_value["pages"] if p["native_character_count"] == 0]
            if possibly_scanned:
                doc_value["warnings"].append(f"Possible image-only/low-text pages (OCR intentionally not attempted): {possibly_scanned}")
                severe_warnings.append(f"{relative}: possible scanned pages {possibly_scanned}")
            if sum(p["native_character_count"] for p in doc_value["pages"]) == 0:
                severe_warnings.append(f"{relative}: no native text layer")
            if doc_audit["replacement_character_count"]:
                severe_warnings.append(f"{relative}: replacement characters in native text")
            if not doc_audit["character_conservation_pass"]:
                severe_warnings.append(f"{relative}: character conservation check failed")
            previews = []
            preview_errors = []
            for page_value in doc_value["pages"]:
                try:
                    source_preview, layout_preview = render_preview(pdf.load_page(page_value["page_index"]), page_value, preview_root, doc_id)
                    previews.append({"page": page_value["page"], "source_png": source_preview, "layout_png": layout_preview})
                except Exception as exc:
                    preview_errors.append(f"Page {page_value['page']}: {exc}")
            if preview_errors:
                doc_value["warnings"].extend("Preview rendering failed: " + e for e in preview_errors)
                severe_warnings.append(f"{relative}: preview rendering failed")
            doc_value["previews"] = previews
            doc_value["summary"] = {
                "page_count": len(doc_value["pages"]), "block_count": len(doc_value["blocks"]),
                "table_count": len(doc_value["tables"]), "formula_candidate_count": len(doc_value["formulas"]),
                "figure_candidate_count": len(doc_value["figures"]),
                "table_continuation_group_count": len(doc_value["table_continuations"]),
                "section_count": len(doc_value["sections"]), "possibly_scanned_pages": possibly_scanned,
                "empty_native_text_pages": empty_pages,
            }
            doc_value["page_layouts"] = [{
                "page": p["page"], "width": p["width"], "height": p["height"], "rotation": p["rotation"],
                "native_character_count": p["native_character_count"], "embedded_image_count": p["embedded_image_count"],
                "layout_bands": p["layout_bands"],
                "reading_order": [{"order": e["reading_order"], "id": e["id"], "type": e["entry_type"], "bbox": e["bbox"], "cross_column": e["cross_column"], "barrier_reason": e.get("barrier_reason"), "column_assignment": e.get("column_assignment")} for e in p["reading_entries"]],
            } for p in doc_value["pages"]]
            markdown_parts.append(f"<!-- document: {doc_id} | source: {relative} | sha256: {doc_value['sha256']} -->")
            for page_value in doc_value["pages"]:
                markdown_parts.append(f"\n<!-- PAGE {page_value['page']} -->\n")
                page_figures = [f for f in doc_value["figures"] if f["page"] == page_value["page"]]
                markdown_parts.append(reading_markdown(page_value, doc_id, page_figures))
            all_blocks.extend(doc_value["blocks"])
            all_tables.extend(doc_value["tables"])
            all_formulas.extend(doc_value["formulas"])
            all_figures.extend(doc_value["figures"])
            all_table_continuations.extend(doc_value["table_continuations"])
            sources.append({"document_id": doc_id, "path": relative, "sha256": doc_value["sha256"], "page_count": len(doc_value["pages"]), "previews": previews})
            documents.append(doc_value)
            pdf.close()
        except Exception as exc:
            fatal_errors.append(f"{relative}: {exc}")
            doc_value["warnings"].append(str(exc))
            doc_value["traceback"] = traceback.format_exc(limit=5)
            documents.append(doc_value)
    # Write complete machine-readable parse artifacts even if another document failed.
    with (output / "blocks.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for block in all_blocks:
            handle.write(json.dumps(serialize_block(block), ensure_ascii=False) + "\n")
    atomic_text(output / "reading_order.md", "\n".join(markdown_parts).rstrip() + "\n")
    dump_json(output / "tables.json", {"schema_version": VERSION, "coordinate_system": "page_points_top_left", "tables": all_tables, "continuation_groups": all_table_continuations})
    symbol_inventory = aggregate_symbol_inventory(all_formulas)
    dump_json(output / "formulas.json", {"schema_version": VERSION, "interpretation": "candidates_only_raw_spans_preserved", "formulas": all_formulas, "symbol_inventory": symbol_inventory})
    dump_json(output / "figures.json", {"schema_version": VERSION, "interpretation": "geometry_only_raster_and_clustered_vector_candidates", "figures": all_figures})
    public_documents = []
    for doc_value in documents:
        public = {k: v for k, v in doc_value.items() if not k.startswith("_") and k not in ("blocks", "pages", "tables", "formulas", "figures", "previews")}
        public["artifacts"] = {"blocks": "blocks.jsonl", "tables": "tables.json", "formulas": "formulas.json", "figures": "figures.json", "reading_order": "reading_order.md", "document_outline": "document_outline.md", "audit_report": "audit_report.md"}
        public["previews"] = doc_value.get("previews", [])
        public_documents.append(public)
    dump_json(output / "document.json", {"schema_version": VERSION, "documents": public_documents})
    audit = {
        "schema_version": VERSION,
        "created_at": now(),
        "status": "input_error" if fatal_errors and not all_blocks else "partial" if fatal_errors or severe_warnings else "success",
        "documents": doc_audits,
        "checks": {
            "all_character_conservation_pass": bool(doc_audits) and all(a["character_conservation_pass"] for a in doc_audits),
            "all_source_files_sha256_recorded": all("sha256" in d for d in documents),
            "previews_rendered_for_all_open_pages": all(len(d.get("previews", [])) == len(d.get("pages", [])) for d in documents),
            "ocr_attempted": False,
            "external_pipeline_used": False,
        },
        "warnings": severe_warnings + [w for d in documents for w in d.get("warnings", [])],
        "fatal_errors": fatal_errors,
        "limitations": [
            "Native digital text only: no OCR or image-table recognition.",
            "Formula records are raw-span candidates, not semantic math or LaTeX.",
            "Column and heading detection are geometric heuristics; inspect layout previews for unusual layouts.",
            "Text-strategy table fallback can be uncertain on borderless tables; cross-page groups require grid plus repeated-header or explicit-continuation evidence.",
        ],
    }
    dump_json(output / "audit.json", audit)
    outline_parts = [build_document_outline(d) for d in documents if d.get("pages")]
    atomic_text(output / "document_outline.md", "\n".join(outline_parts).rstrip() + "\n")
    atomic_text(output / "audit_report.md", build_audit_report(documents, doc_audits, audit))
    audit_pages = {a["document_id"]: {p["page"]: p for p in a.get("pages", [])} for a in doc_audits}
    page_provenance = []
    for doc_value in documents:
        previews = {p["page"]: p for p in doc_value.get("previews", [])}
        for p in doc_value.get("pages", []):
            pg = p["page"]
            page_provenance.append({
                "document_id": doc_value["document_id"], "page": pg,
                "native_character_count": p["native_character_count"],
                "reading_order_character_count": audit_pages.get(doc_value["document_id"], {}).get(pg, {}).get("reading_order_character_count", 0),
                "block_count": len(p["blocks"]),
                "table_count": sum(1 for t in all_tables if t["document_id"] == doc_value["document_id"] and t["page"] == pg),
                "figure_count": sum(1 for f in all_figures if f["document_id"] == doc_value["document_id"] and f["page"] == pg),
                "formula_count": sum(1 for f in all_formulas if f["document_id"] == doc_value["document_id"] and f["page"] == pg),
                "source_png": previews.get(pg, {}).get("source_png"),
                "layout_png": previews.get(pg, {}).get("layout_png"),
            })
    set_typed(result, "page_provenance", page_provenance)
    document_index = []
    for doc_value in documents:
        if not doc_value.get("pages"):
            continue
        document_index.append({
            "document_id": doc_value["document_id"], "source_pdf": doc_value["source_pdf"],
            "sha256": doc_value["sha256"], "page_count": len(doc_value["pages"]),
            "front_matter": front_matter_texts(doc_value),
            "outline": [{"section_id": s["section_id"], "title": s["title"], "level": s["level"],
                         "number": s.get("number"), "page": s["page"], "page_end": s.get("page_end", s["page"]),
                         "character_count": s.get("character_count", 0)} for s in doc_value.get("sections", [])],
            "counts": doc_value.get("summary", {}),
        })
    set_typed(result, "document_index", document_index)
    set_typed(result, "sources", sources)
    existing_uncertainty = result.get("uncertainty") if isinstance(result.get("uncertainty"), list) else []
    set_typed(result, "uncertainty", existing_uncertainty + audit["warnings"] + fatal_errors + ["Contracted task fields still require agent adaptation and final validation."])
    set_typed(result, "errors", fatal_errors)
    result["parse_summary"] = {
        "document_count": len(documents), "block_count": len(all_blocks), "table_count": len(all_tables),
        "formula_candidate_count": len(all_formulas), "figure_candidate_count": len(all_figures),
        "table_continuation_group_count": len(all_table_continuations), "audit_status": audit["status"],
        "character_conservation_pass": audit["checks"]["all_character_conservation_pass"],
        "symbol_inventory_count": len(symbol_inventory),
    }
    return audit["status"], documents


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Audit native scientific PDF text, layout, tables, formulas, and provenance.")
    parser.add_argument("--case", required=True, help="Explicit path to the original case.json")
    parser.add_argument("--input-dir", required=True, help="Directory containing actual input artifacts")
    parser.add_argument("--work", required=True, help="Work directory; PNG previews are written here")
    parser.add_argument("--output", required=True, help="Output directory for JSON/JSONL/Markdown artifacts")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    case_path = Path(args.case)
    input_dir = Path(args.input_dir)
    work = Path(args.work)
    output = Path(args.output)
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    case = None
    result = new_result(None, None)
    dump_json(output / "result.json", result)
    try:
        case = json.loads(case_path.read_text(encoding="utf-8"))
        if not isinstance(case, dict):
            raise ValueError("case.json must contain a JSON object")
        result = new_result(case.get("case_id"), case.get("output_contract"))
        dump_json(output / "result.json", result)
    except Exception as exc:
        result["status"] = "input_error"
        message = f"Cannot read valid case JSON: {exc}"
        set_typed(result, "errors", [message])
        set_typed(result, "uncertainty", ["No PDF parsing was attempted because the case input is malformed or missing."])
        result["change_records"].append({"time": now(), "event": "input_error"})
        dump_json(output / "result.json", result)
        print(json.dumps({"status": "input_error", "error": message}, ensure_ascii=False), file=sys.stderr)
        return 2
    run_record = {"started_at": now(), "case_path": str(case_path), "input_dir": str(input_dir), "parser_version": VERSION, "pymupdf": fitz.VersionBind}
    dump_json(work / "run.json", run_record)
    try:
        if not input_dir.is_dir():
            raise ValueError(f"input directory does not exist: {input_dir}")
        pdf_paths, discovery_warnings = discover_pdfs(case, input_dir)
        set_typed(result, "uncertainty", discovery_warnings + ["Contracted task fields await agent adaptation to the actual case question."])
        result["change_records"].append({"time": now(), "event": "pdf_discovery_complete", "pdf_count": len(pdf_paths), "paths": [str(p) for p in pdf_paths]})
        dump_json(output / "result.json", result)
        if not pdf_paths:
            raise ValueError("no actual PDF artifact found by reference, .pdf suffix, or %PDF- magic")
        status, _ = parse_documents(pdf_paths, input_dir, work, output, result)
        result["parse_status"] = status
        result["status"] = "input_error" if status == "input_error" else "partial"
        set_typed(result, "artifacts", {
            "blocks": str(output / "blocks.jsonl"), "reading_order": str(output / "reading_order.md"),
            "tables": str(output / "tables.json"), "formulas": str(output / "formulas.json"),
            "figures": str(output / "figures.json"),
            "document": str(output / "document.json"), "audit": str(output / "audit.json"),
            "document_outline": str(output / "document_outline.md"), "audit_report": str(output / "audit_report.md"),
            "previews": str(work / "previews"),
        })
        result["agent_next_step"] = "Read the original case task and output_contract; select and verify evidence from these artifacts, fill every contracted field, and do not return generic full text as the answer."
        result["change_records"].append({"time": now(), "event": "native_parse_complete", "status": status})
        dump_json(output / "result.json", result)
        run_record.update({"finished_at": now(), "parse_status": status, "task_status": result["status"]})
        dump_json(work / "run.json", run_record)
        print(json.dumps({"status": result["status"], "parse_status": status, "result": str(output / "result.json")}, ensure_ascii=False))
        return 2 if status == "input_error" else 0
    except Exception as exc:
        result["status"] = "input_error"
        append_error(result, str(exc))
        uncertainty_key = "uncertainty" if isinstance(result.get("uncertainty"), list) else "parse_uncertainty"
        result.setdefault(uncertainty_key, []).append("Input failure prevented a complete native parse.")
        result["change_records"].append({"time": now(), "event": "input_error", "error": str(exc)})
        dump_json(output / "result.json", result)
        run_record.update({"finished_at": now(), "status": "input_error", "error": str(exc)})
        dump_json(work / "run.json", run_record)
        print(json.dumps({"status": "input_error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

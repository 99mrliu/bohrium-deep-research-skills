#!/usr/bin/env python3
"""Index local research materials with source-native evidence coordinates.

Standard library only, except that PDF text extraction optionally invokes the
local pdftotext executable. No network access is used.
"""

import argparse
import csv
import hashlib
import json
import os
import posixpath
import re
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

SCHEMA_VERSION = "2.1"
TOOL_VERSION = "format-native-evidence/2.1"
SUPPORTED = {
    ".txt": "text",
    ".md": "markdown",
    ".markdown": "markdown",
    ".csv": "csv",
    ".tsv": "tsv",
    ".json": "json",
    ".jsonl": "jsonl",
    ".ndjson": "jsonl",
    ".pdf": "pdf",
    ".docx": "docx",
    ".xlsx": "xlsx",
}
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
S_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


class JsonNumber(str):
    """Retain the source spelling of a JSON number."""


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def json_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def make_unit(units, relative_path, file_sha, fmt, locator, text, extra=None, search_context=None):
    if not isinstance(text, str) or text == "":
        return
    full_locator = {"path": relative_path, "format": fmt}
    full_locator.update(locator)
    identity = relative_path + "\0" + file_sha + "\0" + json_text(full_locator)
    unit = {
        "evidence_id": "ev_" + sha256_text(identity)[:24],
        "path": relative_path,
        "sha256": file_sha,
        "format": fmt,
        "locator": full_locator,
        "text": text,
    }
    if extra:
        unit.update(extra)
    # Search context is deliberately separate from quotable text. It can expose
    # headings, row labels, field names and sheet coordinates without weakening
    # the exact-quote contract.
    if search_context:
        unit["search_context"] = search_context
    units.append(unit)


def extract_text(path, relative_path, file_sha, fmt):
    units = []
    errors = []
    try:
        with open(path, "r", encoding="utf-8-sig", newline=None) as handle:
            lines = handle.read().splitlines()
    except UnicodeError as exc:
        return [], [{"code": "utf8_decode_error", "message": str(exc)}]
    except OSError as exc:
        return [], [{"code": "read_error", "message": str(exc)}]

    headings = []
    buffer = []
    buffer_start = None

    def flush():
        nonlocal buffer, buffer_start
        if buffer:
            make_unit(
                units,
                relative_path,
                file_sha,
                fmt,
                {
                    "line_start": buffer_start,
                    "line_end": buffer_start + len(buffer) - 1,
                    "heading_context": list(headings),
                },
                "\n".join(buffer),
                search_context=" | ".join(headings),
            )
        buffer = []
        buffer_start = None

    for number, line in enumerate(lines, 1):
        match = re.match(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line)
        if match:
            flush()
            level = len(match.group(1))
            title = match.group(2).strip()
            make_unit(
                units,
                relative_path,
                file_sha,
                fmt,
                {
                    "line_start": number,
                    "line_end": number,
                    "heading_context": list(headings),
                },
                line,
                {"heading": {"level": level, "title": title}},
                search_context=" | ".join(headings + [title]),
            )
            headings = headings[: level - 1]
            headings.append(title)
        elif line.strip() == "":
            flush()
        else:
            if not buffer:
                buffer_start = number
            buffer.append(line)
    flush()
    return units, errors


def extract_delimited(path, relative_path, file_sha, fmt, header_mode):
    units = []
    errors = []
    delimiter = "\t" if fmt == "tsv" else ","
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle, delimiter=delimiter)
            headers = None
            row_values = []
            previous_physical_line = 0
            for row_number, row in enumerate(reader, 1):
                physical_end = reader.line_num
                physical_start = previous_physical_line + 1
                previous_physical_line = physical_end
                if row_number == 1 and header_mode == "always":
                    headers = [str(value) for value in row]
                row_values = [str(value) for value in row]
                if headers is not None and row_number > 1:
                    context = " | ".join(
                        "%s=%s" % (headers[index] if index < len(headers) else str(index + 1), value)
                        for index, value in enumerate(row_values)
                    )
                else:
                    context = " | ".join(row_values)
                for column_number, value in enumerate(row, 1):
                    if value == "":
                        continue
                    header = None
                    if headers is not None and row_number > 1 and column_number <= len(headers):
                        header = headers[column_number - 1]
                    make_unit(
                        units,
                        relative_path,
                        file_sha,
                        fmt,
                        {
                            "row": row_number,
                            "column": column_number,
                            "header": header,
                            "line_start": physical_start,
                            "line_end": physical_end,
                            "is_header": row_number == 1 and headers is not None,
                        },
                        value,
                        search_context=context,
                    )
    except (csv.Error, UnicodeError, OSError) as exc:
        code = "csv_parse_error" if isinstance(exc, csv.Error) else "read_error"
        if isinstance(exc, UnicodeError):
            code = "utf8_decode_error"
        errors.append({"code": code, "message": str(exc)})
    return units, errors


def pointer_token(token):
    return str(token).replace("~", "~0").replace("/", "~1")


def no_duplicate_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key: " + key)
        result[key] = value
    return result


def json_loads_native(text):
    return json.loads(
        text,
        parse_int=JsonNumber,
        parse_float=JsonNumber,
        object_pairs_hook=no_duplicate_object,
    )


def emit_json_scalars(value, pointer, emit, ancestors=()):
    if isinstance(value, dict):
        for key, child in value.items():
            emit_json_scalars(child, pointer + "/" + pointer_token(key), emit, ancestors + (str(key),))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            emit_json_scalars(child, pointer + "/" + str(index), emit, ancestors + (str(index),))
    elif isinstance(value, JsonNumber):
        emit(pointer, str(value), "number", ancestors)
    elif isinstance(value, str):
        emit(pointer, value, "string", ancestors)
    elif value is True:
        emit(pointer, "true", "boolean", ancestors)
    elif value is False:
        emit(pointer, "false", "boolean", ancestors)
    elif value is None:
        emit(pointer, "null", "null", ancestors)


def extract_json(path, relative_path, file_sha):
    units = []
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            value = json_loads_native(handle.read())
    except (ValueError, UnicodeError, OSError) as exc:
        code = "json_parse_error" if isinstance(exc, ValueError) else "read_error"
        if isinstance(exc, UnicodeError):
            code = "utf8_decode_error"
        return [], [{"code": code, "message": str(exc)}]

    def emit(pointer, text, value_type, ancestors):
        make_unit(
            units,
            relative_path,
            file_sha,
            "json",
            {"pointer": pointer, "value_type": value_type},
            text,
            search_context=" / ".join(ancestors) + " " + pointer,
        )

    emit_json_scalars(value, "", emit)
    return units, []


def extract_jsonl(path, relative_path, file_sha):
    units = []
    errors = []
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            for line_number, line in enumerate(handle, 1):
                if line.strip() == "":
                    continue
                try:
                    value = json_loads_native(line)
                except ValueError as exc:
                    errors.append(
                        {
                            "code": "jsonl_line_parse_error",
                            "line": line_number,
                            "message": str(exc),
                        }
                    )
                    continue

                def emit(pointer, text, value_type, ancestors):
                    make_unit(
                        units,
                        relative_path,
                        file_sha,
                        "jsonl",
                        {"line": line_number, "pointer": pointer, "value_type": value_type},
                        text,
                        search_context=" / ".join(ancestors) + " " + pointer,
                    )

                emit_json_scalars(value, "", emit)
    except (UnicodeError, OSError) as exc:
        code = "utf8_decode_error" if isinstance(exc, UnicodeError) else "read_error"
        errors.append({"code": code, "message": str(exc)})
    return units, errors


def paragraph_text(paragraph):
    pieces = []
    for element in paragraph.iter():
        if element.tag == "{%s}t" % W_NS:
            pieces.append(element.text or "")
        elif element.tag == "{%s}tab" % W_NS:
            pieces.append("\t")
        elif element.tag in ("{%s}br" % W_NS, "{%s}cr" % W_NS):
            pieces.append("\n")
    return "".join(pieces)


def extract_docx(path, relative_path, file_sha):
    units = []
    try:
        with zipfile.ZipFile(path) as archive:
            root = ET.fromstring(archive.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError) as exc:
        return [], [{"code": "docx_ooxml_error", "message": str(exc)}]
    body = root.find("{%s}body" % W_NS)
    if body is None:
        return [], [{"code": "docx_ooxml_error", "message": "word/document.xml has no body"}]

    paragraph_number = 0
    table_number = 0
    for child in body:
        if child.tag == "{%s}p" % W_NS:
            paragraph_number += 1
            text = paragraph_text(child)
            if text:
                make_unit(
                    units,
                    relative_path,
                    file_sha,
                    "docx",
                    {"paragraph": paragraph_number},
                    text,
                )
        elif child.tag == "{%s}tbl" % W_NS:
            table_number += 1
            rows = [node for node in child if node.tag == "{%s}tr" % W_NS]
            for row_number, row in enumerate(rows, 1):
                cells = [node for node in row if node.tag == "{%s}tc" % W_NS]
                row_texts = []
                for column_number, cell in enumerate(cells, 1):
                    paragraphs = [node for node in cell.iter("{%s}p" % W_NS)]
                    texts = [paragraph_text(node) for node in paragraphs]
                    nonempty = [(i + 1, text) for i, text in enumerate(texts) if text]
                    if nonempty:
                        row_texts.append("\n".join(item[1] for item in nonempty))
                        make_unit(
                            units,
                            relative_path,
                            file_sha,
                            "docx",
                            {
                                "table": table_number,
                                "row": row_number,
                                "column": column_number,
                                "paragraphs": [item[0] for item in nonempty],
                            },
                            "\n".join(item[1] for item in nonempty),
                            search_context=" | ".join(row_texts),
                        )
    return units, []


def column_number(cell_reference):
    match = re.match(r"^([A-Za-z]+)", cell_reference or "")
    if not match:
        return None
    result = 0
    for char in match.group(1).upper():
        result = result * 26 + ord(char) - ord("A") + 1
    return result


def row_number(cell_reference):
    match = re.search(r"([0-9]+)$", cell_reference or "")
    return int(match.group(1)) if match else None


def extract_xlsx(path, relative_path, file_sha):
    units = []
    errors = []
    try:
        with zipfile.ZipFile(path) as archive:
            workbook = ET.fromstring(archive.read("xl/workbook.xml"))
            relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
            rel_targets = {}
            for rel in relationships.findall("{%s}Relationship" % PKG_REL_NS):
                rel_targets[rel.attrib.get("Id")] = rel.attrib.get("Target", "")
            shared_strings = []
            if "xl/sharedStrings.xml" in archive.namelist():
                shared_root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
                for item in shared_root.findall("{%s}si" % S_NS):
                    shared_strings.append(
                        "".join(node.text or "" for node in item.iter("{%s}t" % S_NS))
                    )
            sheets = workbook.find("{%s}sheets" % S_NS)
            if sheets is None:
                return [], [{"code": "xlsx_ooxml_error", "message": "workbook has no sheets"}]
            for sheet_index, sheet in enumerate(list(sheets), 1):
                sheet_unit_start = len(units)
                sheet_name = sheet.attrib.get("name", "Sheet" + str(sheet_index))
                rel_id = sheet.attrib.get("{%s}id" % R_NS)
                target = rel_targets.get(rel_id)
                if not target:
                    errors.append(
                        {
                            "code": "xlsx_sheet_relationship_missing",
                            "sheet": sheet_name,
                            "message": "worksheet relationship is missing",
                        }
                    )
                    continue
                target = target.replace("\\", "/")
                if target.startswith("/"):
                    member = posixpath.normpath(target.lstrip("/"))
                else:
                    member = posixpath.normpath(posixpath.join("xl", target))
                if member.startswith("../"):
                    errors.append(
                        {
                            "code": "xlsx_sheet_path_invalid",
                            "sheet": sheet_name,
                            "message": "worksheet target escapes the package root",
                        }
                    )
                    continue
                try:
                    sheet_root = ET.fromstring(archive.read(member))
                except (KeyError, ET.ParseError) as exc:
                    errors.append(
                        {
                            "code": "xlsx_sheet_parse_error",
                            "sheet": sheet_name,
                            "message": str(exc),
                        }
                    )
                    continue
                for cell in sheet_root.iter("{%s}c" % S_NS):
                    reference = cell.attrib.get("r")
                    if not reference:
                        continue
                    cell_type = cell.attrib.get("t", "n")
                    value_node = cell.find("{%s}v" % S_NS)
                    raw_value = value_node.text if value_node is not None and value_node.text else ""
                    text = raw_value
                    value_type = cell_type
                    if cell_type == "s":
                        try:
                            text = shared_strings[int(raw_value)]
                        except (ValueError, IndexError):
                            errors.append(
                                {
                                    "code": "xlsx_shared_string_error",
                                    "sheet": sheet_name,
                                    "cell": reference,
                                    "message": "invalid shared string index: " + raw_value,
                                }
                            )
                            continue
                        value_type = "shared_string"
                    elif cell_type == "inlineStr":
                        inline = cell.find("{%s}is" % S_NS)
                        text = (
                            "".join(node.text or "" for node in inline.iter("{%s}t" % S_NS))
                            if inline is not None
                            else ""
                        )
                    elif cell_type == "b":
                        text = "true" if raw_value == "1" else "false"
                    if text == "":
                        continue
                    formula_node = cell.find("{%s}f" % S_NS)
                    extra = None
                    if formula_node is not None:
                        extra = {"formula": formula_node.text or ""}
                    make_unit(
                        units,
                        relative_path,
                        file_sha,
                        "xlsx",
                        {
                            "sheet": sheet_name,
                            "sheet_index": sheet_index,
                            "cell": reference,
                            "row": row_number(reference),
                            "column": column_number(reference),
                            "value_type": value_type,
                        },
                        text,
                        extra,
                    )
                # Add row/sheet context after all cells are known. The quotable
                # value remains only the exact stored cell value.
                by_row = {}
                for unit in units[sheet_unit_start:]:
                    by_row.setdefault(unit["locator"].get("row"), []).append(unit)
                for row_units in by_row.values():
                    context = sheet_name + " | " + " | ".join(
                        "%s=%s" % (unit["locator"].get("cell"), unit["text"]) for unit in row_units
                    )
                    for unit in row_units:
                        unit["search_context"] = context
    except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError) as exc:
        errors.append({"code": "xlsx_ooxml_error", "message": str(exc)})
    return units, errors


def extract_pdf(path, relative_path, file_sha, pdf_tool, timeout):
    executable = shutil.which(pdf_tool)
    if not executable:
        return [], [
            {
                "code": "tool_unavailable",
                "tool": "pdftotext",
                "message": "pdftotext was not found; PDF text was not extracted",
            }
        ]
    try:
        completed = subprocess.run(
            [executable, "-enc", "UTF-8", str(path), "-"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return [], [
            {
                "code": "tool_timeout",
                "tool": "pdftotext",
                "message": "pdftotext exceeded %.1f seconds" % timeout,
            }
        ]
    except OSError as exc:
        return [], [{"code": "tool_error", "tool": "pdftotext", "message": str(exc)}]
    if completed.returncode != 0:
        stderr = completed.stderr.decode("utf-8", errors="replace")[:2000]
        return [], [
            {
                "code": "tool_error",
                "tool": "pdftotext",
                "returncode": completed.returncode,
                "message": stderr or "pdftotext failed",
            }
        ]
    try:
        text = completed.stdout.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        return [], [
            {
                "code": "tool_output_decode_error",
                "tool": "pdftotext",
                "message": str(exc),
            }
        ]
    units = []
    pages = text.split("\f")
    for page_number, page in enumerate(pages, 1):
        # The terminal form feed normally creates a trailing empty page.
        if page_number == len(pages) and page.strip() == "":
            continue
        blocks = re.split(r"(?:\r?\n)[ \t]*(?:\r?\n)+", page)
        paragraph_number = 0
        for block in blocks:
            cleaned = block.strip("\r\n")
            if cleaned.strip() == "":
                continue
            paragraph_number += 1
            make_unit(
                units,
                relative_path,
                file_sha,
                "pdf",
                {"page": page_number, "paragraph": paragraph_number},
                cleaned,
                {"extraction_tool": "pdftotext"},
            )
    if not units:
        return [], [
            {
                "code": "no_text",
                "message": "pdftotext returned no text; OCR was not attempted",
            }
        ]
    return units, []


def permissions_from_mode(mode):
    return {
        "mode": format(stat.S_IMODE(mode), "04o"),
        "readable_by_current_user": None,
    }


def walk_input(root):
    regular = []
    other = []
    errors = []

    def visit(directory, prefix):
        try:
            with os.scandir(directory) as iterator:
                entries = sorted(iterator, key=lambda item: item.name)
        except OSError as exc:
            errors.append(
                {
                    "path": prefix or ".",
                    "code": "directory_scan_error",
                    "message": str(exc),
                }
            )
            return
        for entry in entries:
            relative = (prefix + "/" + entry.name) if prefix else entry.name
            if not prefix and relative in ("case.json", "task.md"):
                continue
            path = Path(entry.path)
            try:
                info = entry.stat(follow_symlinks=False)
                permissions = permissions_from_mode(info.st_mode)
                if entry.is_symlink():
                    other.append(
                        {
                            "path": relative,
                            "kind": "symlink",
                            "type": "symlink",
                            "size": info.st_size,
                            "permissions": permissions,
                            "read_status": "skipped",
                            "sha256": None,
                            "extraction_status": "skipped",
                            "skip_reason": "symlink_not_followed",
                        }
                    )
                elif entry.is_dir(follow_symlinks=False):
                    directory_permissions = dict(permissions)
                    directory_permissions["readable_by_current_user"] = os.access(str(path), os.R_OK | os.X_OK)
                    other.append(
                        {
                            "path": relative,
                            "kind": "directory",
                            "type": "directory",
                            "size": None,
                            "permissions": directory_permissions,
                            "read_status": "ok" if directory_permissions["readable_by_current_user"] else "permission_denied",
                            "sha256": None,
                            "extraction_status": "skipped",
                            "skip_reason": "directory_container",
                        }
                    )
                    visit(path, relative)
                elif entry.is_file(follow_symlinks=False):
                    permissions["readable_by_current_user"] = os.access(str(path), os.R_OK)
                    regular.append(
                        {
                            "path": relative,
                            "kind": "file",
                            "type": SUPPORTED.get(path.suffix.lower(), "unsupported"),
                            "extension": path.suffix.lower(),
                            "size": info.st_size,
                            "permissions": permissions,
                            "read_status": "pending",
                            "sha256": None,
                            "extraction_status": "pending",
                        }
                    )
                else:
                    other.append(
                        {
                            "path": relative,
                            "kind": "special",
                            "type": "special",
                            "size": info.st_size,
                            "permissions": permissions,
                            "read_status": "skipped",
                            "sha256": None,
                            "extraction_status": "skipped",
                            "skip_reason": "not_a_regular_file",
                        }
                    )
            except OSError as exc:
                other.append(
                    {
                        "path": relative,
                        "kind": "unknown",
                        "type": "unknown",
                        "size": None,
                        "permissions": None,
                        "read_status": "stat_error",
                        "sha256": None,
                        "extraction_status": "skipped",
                        "skip_reason": "stat_error",
                    }
                )
                errors.append({"path": relative, "code": "stat_error", "message": str(exc)})

    visit(root, "")
    regular.sort(key=lambda item: item["path"])
    other.sort(key=lambda item: item["path"])
    return regular, other, errors


def read_case_context(root):
    context = {
        "case_id": None,
        "metadata": None,
        "output_contract": None,
        "task_text": None,
    }
    errors = []
    case_path = root / "case.json"
    try:
        if case_path.is_symlink() or not case_path.is_file():
            raise ValueError("root case.json is missing or not a regular non-symlink file")
        with open(case_path, "r", encoding="utf-8-sig") as handle:
            case_data = json.load(handle)
        if not isinstance(case_data, dict):
            raise ValueError("root case.json must contain an object")
        context["case_id"] = case_data.get("case_id", case_data.get("id"))
        context["metadata"] = case_data
        context["output_contract"] = case_data.get("output_contract")
    except (ValueError, OSError) as exc:
        errors.append({"path": "case.json", "code": "case_metadata_error", "message": str(exc)})
    task_path = root / "task.md"
    try:
        if task_path.is_symlink() or not task_path.is_file():
            raise ValueError("root task.md is missing or not a regular non-symlink file")
        with open(task_path, "r", encoding="utf-8-sig") as handle:
            context["task_text"] = handle.read()
    except (ValueError, OSError) as exc:
        errors.append({"path": "task.md", "code": "task_read_error", "message": str(exc)})
    return context, errors


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(str(temporary), str(path))


def build_index(args):
    root = Path(args.input).resolve()
    if not root.is_dir():
        raise ValueError("input directory does not exist or is not a directory: " + str(root))
    regular, other, errors = walk_input(root)
    context, context_errors = read_case_context(root)
    errors.extend(context_errors)
    units = []

    for entry in regular:
        path = root / entry["path"]
        try:
            entry["sha256"] = sha256_file(path)
            entry["read_status"] = "ok"
        except PermissionError as exc:
            entry["read_status"] = "permission_denied"
            entry["extraction_status"] = "not_attempted"
            entry["skip_reason"] = "hash_read_failed"
            errors.append({"path": entry["path"], "code": "permission_denied", "message": str(exc)})
            continue
        except OSError as exc:
            entry["read_status"] = "read_error"
            entry["extraction_status"] = "not_attempted"
            entry["skip_reason"] = "hash_read_failed"
            errors.append({"path": entry["path"], "code": "read_error", "message": str(exc)})
            continue

        fmt = entry["type"]
        if fmt == "unsupported":
            entry["extraction_status"] = "skipped"
            entry["skip_reason"] = "unsupported_type"
            continue
        try:
            if fmt in ("text", "markdown"):
                extracted, file_errors = extract_text(path, entry["path"], entry["sha256"], fmt)
            elif fmt in ("csv", "tsv"):
                extracted, file_errors = extract_delimited(
                    path, entry["path"], entry["sha256"], fmt, args.csv_header
                )
            elif fmt == "json":
                extracted, file_errors = extract_json(path, entry["path"], entry["sha256"])
            elif fmt == "jsonl":
                extracted, file_errors = extract_jsonl(path, entry["path"], entry["sha256"])
            elif fmt == "docx":
                extracted, file_errors = extract_docx(path, entry["path"], entry["sha256"])
            elif fmt == "xlsx":
                extracted, file_errors = extract_xlsx(path, entry["path"], entry["sha256"])
            elif fmt == "pdf":
                extracted, file_errors = extract_pdf(
                    path, entry["path"], entry["sha256"], args.pdf_tool, args.pdf_timeout
                )
            else:
                raise ValueError("unhandled supported format: " + fmt)
        except Exception as exc:  # isolate unexpected per-file failures by design
            extracted = []
            file_errors = [
                {
                    "code": "extractor_internal_error",
                    "message": "%s: %s" % (type(exc).__name__, str(exc)),
                }
            ]
        for error in file_errors:
            error_with_path = {"path": entry["path"]}
            error_with_path.update(error)
            errors.append(error_with_path)
        entry["unit_count"] = len(extracted)
        entry["extraction_errors"] = len(file_errors)
        if file_errors:
            entry["extraction_status"] = "partial" if extracted else "error"
        elif not extracted:
            entry["extraction_status"] = "empty"
            errors.append(
                {
                    "path": entry["path"],
                    "code": "no_evidence_units",
                    "message": "the supported file yielded no non-empty evidence units",
                }
            )
        else:
            entry["extraction_status"] = "ok"
        units.extend(extracted)

    inventory = regular + other
    inventory.sort(key=lambda item: item["path"])
    hashes = {}
    for entry in regular:
        if entry["sha256"]:
            hashes.setdefault(entry["sha256"], []).append(entry["path"])
    duplicates = [
        {"sha256": digest, "paths": sorted(paths), "version_inference": "not_attempted"}
        for digest, paths in sorted(hashes.items())
        if len(paths) > 1
    ]
    units.sort(key=lambda unit: (unit["path"], json_text(unit["locator"]), unit["evidence_id"]))
    status = "partial" if errors else "ok"
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": TOOL_VERSION,
        "status": status,
        "input_root": str(root),
        "case": context,
        "inventory": inventory,
        "duplicates": duplicates,
        "version_policy": {
            "mtime_used_for_version_inference": False,
            "rule": "Follow case metadata and cited explicit administrative notes; hashes identify bytes, not recency.",
        },
        "units": units,
        "errors": errors,
        "stats": {
            "inventory_entries": len(inventory),
            "regular_material_files": len(regular),
            "directories": sum(1 for item in inventory if item["kind"] == "directory"),
            "symlinks_skipped": sum(1 for item in inventory if item["kind"] == "symlink"),
            "unsupported_files": sum(
                1 for item in regular if item["type"] == "unsupported"
            ),
            "evidence_units": len(units),
            "errors": len(errors),
            "duplicate_groups": len(duplicates),
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Inventory and extract native-coordinate evidence from a local research library."
    )
    parser.add_argument("--input", required=True, help="case root containing case.json, task.md and materials")
    parser.add_argument("--output", required=True, help="JSON index path")
    parser.add_argument(
        "--csv-header",
        choices=("always", "never"),
        default="always",
        help="treat the first CSV/TSV logical row as headers (default: always)",
    )
    parser.add_argument("--pdf-tool", default="pdftotext", help="pdftotext executable name or path")
    parser.add_argument("--pdf-timeout", type=float, default=60.0, help="per-PDF timeout in seconds")
    args = parser.parse_args(argv)
    if args.pdf_timeout <= 0:
        parser.error("--pdf-timeout must be positive")
    try:
        index = build_index(args)
        write_json(Path(args.output), index)
    except (ValueError, OSError) as exc:
        print("native_index: fatal: " + str(exc), file=sys.stderr)
        return 2
    print(
        "native_index: status=%s files=%d units=%d errors=%d output=%s"
        % (
            index["status"],
            index["stats"]["regular_material_files"],
            index["stats"]["evidence_units"],
            index["stats"]["errors"],
            args.output,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

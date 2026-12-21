#!/usr/bin/env python3
"""Selective PDF text-layer recovery with Poppler and confidence-aware OCR.

Standard library only at runtime. OCR backends are tesseract or the bundled
Swift/Vision helper. This program extracts evidence; an agent must still answer
the case-specific question and populate the original output_contract fields.
"""

import argparse
import csv
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from collections import OrderedDict

TSV_FIELDS = ["level", "page", "block", "paragraph", "line", "word", "left", "top",
              "width", "height", "confidence", "text"]
MOJIBAKE = re.compile(r"(?:Ã.|Â.|â€.|ï¿½|\u0000)")


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def dump_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def command(arguments, timeout):
    try:
        completed = subprocess.run(arguments, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   timeout=timeout, check=False)
        return {"returncode": completed.returncode, "stdout": completed.stdout,
                "stderr": completed.stderr.decode("utf-8", "replace"), "timed_out": False}
    except subprocess.TimeoutExpired as exc:
        return {"returncode": 124, "stdout": exc.stdout or b"",
                "stderr": "Command timed out after %s seconds" % timeout, "timed_out": True}
    except OSError as exc:
        return {"returncode": 127, "stdout": b"", "stderr": str(exc), "timed_out": False}


def initial_value(spec):
    if isinstance(spec, dict):
        if "default" in spec:
            return spec["default"]
        kind = spec.get("type")
        if kind == "array":
            return []
        if kind == "object":
            return {}
    return None


def contract_template(case):
    contract = case.get("output_contract", {})
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            contract = contract["properties"]
        if isinstance(contract.get("fields"), dict):
            return {key: initial_value(value) for key, value in contract["fields"].items()}
        return {key: initial_value(value) for key, value in contract.items()}
    if isinstance(contract, list):
        result = {}
        for item in contract:
            if isinstance(item, str):
                result[item] = None
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                result[item["name"]] = initial_value(item)
        return result
    return {}


def result_shell(case, state, reason):
    result = contract_template(case)
    result["case_id"] = case.get("case_id")
    # Extraction can be ready while the requested scientific task is still partial.
    result["status"] = "failed" if state == "failed" else "partial"
    uncertainty = result.get("uncertainty")
    if isinstance(uncertainty, list):
        result["uncertainty"] = [reason]
    elif isinstance(uncertainty, dict):
        uncertainty["extraction"] = reason
    else:
        result["uncertainty"] = reason
    result["change_records"] = [{"time": utc_now(), "event": "extraction_" + state, "detail": reason}]
    result["_scan_ocr_guard"] = {
        "pipeline_status": state,
        "status_reason": reason,
        "task_fields_completed_by_agent": False,
        "uncertainty": "Extraction status only; scientific task fields are not answered by this CLI.",
    }
    return result


def classify_native(text, minimum_characters):
    replacement_count = text.count("\ufffd")
    controls = sum(1 for char in text if ord(char) < 32 and char not in "\n\r\t\f")
    nonspace = [char for char in text if not char.isspace()]
    alnum = sum(char.isalnum() for char in text)
    mojibake_hits = len(MOJIBAKE.findall(text))
    metrics = {
        "characters": len(text), "nonspace_characters": len(nonspace), "alphanumeric_characters": alnum,
        "replacement_characters": replacement_count, "control_characters": controls,
        "mojibake_markers": mojibake_hits,
    }
    if alnum == 0:
        state = "absent"
        reason = "No alphanumeric native text was extracted; page may be scanned or blank."
    elif replacement_count or controls or mojibake_hits >= 2:
        state = "garbled"
        reason = "Replacement, control, or mojibake characters make the native layer suspect."
    elif alnum < minimum_characters:
        state = "weak"
        reason = "Native alphanumeric count %d is below the configured threshold %d." % (alnum, minimum_characters)
    elif len(nonspace) >= 30 and alnum / len(nonspace) < 0.15:
        state = "garbled"
        reason = "Native text has an unusually low alphanumeric ratio."
    else:
        state = "healthy"
        reason = "Native text passed conservative extraction checks; auto mode will not OCR this page."
    return state, reason, metrics


def finite_confidence(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def normalized_box(box, width, height):
    if not box or not width or not height:
        return None
    return [round(box[0] / width, 7), round(box[1] / height, 7),
            round(box[2] / width, 7), round(box[3] / height, 7)]


def empty_ocr(image, backend, warning=""):
    return {"image": str(image) if image else None, "image_width": 0, "image_height": 0,
            "backend": backend, "lines": [], "warnings": [warning] if warning else []}


def write_normalized_tsv(path, ocr, page_number):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=TSV_FIELDS, delimiter="\t", lineterminator="\n",
                                extrasaction="ignore")
        writer.writeheader()
        for line_index, line in enumerate(ocr.get("lines", []), 1):
            box = line.get("bbox") or [0, 0, 0, 0]
            base = {"page": page_number, "block": 1, "paragraph": 1, "line": line_index,
                    "left": box[0], "top": box[1], "width": box[2], "height": box[3]}
            writer.writerow(dict(base, level="line", word=0, confidence=line.get("confidence"),
                                 text=line.get("text", "")))
            for token_index, token in enumerate(line.get("tokens", []), 1):
                token_box = token.get("bbox") or box
                writer.writerow(dict(base, level="token", word=token_index, left=token_box[0], top=token_box[1],
                                     width=token_box[2], height=token_box[3],
                                     confidence=token.get("confidence"), text=token.get("text", "")))


def tesseract_ocr(image, executable, language, timeout, page_number):
    response = command([executable, str(image), "stdout", "-l", language, "--psm", "3", "tsv"], timeout)
    if response["returncode"] != 0:
        return empty_ocr(image, "tesseract", "Tesseract failed: " + response["stderr"].strip())
    try:
        text = response["stdout"].decode("utf-8", "replace")
        rows = list(csv.DictReader(text.splitlines(), delimiter="\t"))
    except (csv.Error, UnicodeError) as exc:
        return empty_ocr(image, "tesseract", "Cannot parse Tesseract TSV: %s" % exc)
    width = height = 0
    groups = OrderedDict()
    for row in rows:
        try:
            level = int(row.get("level", "0"))
            if level == 1:
                width = int(float(row.get("width") or 0))
                height = int(float(row.get("height") or 0))
            if level != 5 or not (row.get("text") or "").strip():
                continue
            key = tuple(int(float(row.get(name) or 0)) for name in ("block_num", "par_num", "line_num"))
            confidence_value = float(row.get("conf", "-1"))
            box = [float(row.get(name) or 0) for name in ("left", "top", "width", "height")]
            token = {"text": row["text"], "bbox": box, "confidence": max(0.0, min(1.0, confidence_value / 100.0)),
                     "confidence_basis": "tesseract_word"}
            groups.setdefault(key, []).append(token)
        except (TypeError, ValueError):
            continue
    lines = []
    warnings = []
    for tokens in groups.values():
        if not tokens:
            continue
        left = min(token["bbox"][0] for token in tokens)
        top = min(token["bbox"][1] for token in tokens)
        right = max(token["bbox"][0] + token["bbox"][2] for token in tokens)
        bottom = max(token["bbox"][1] + token["bbox"][3] for token in tokens)
        confidences = [token["confidence"] for token in tokens]
        for token in tokens:
            token["bbox_normalized"] = normalized_box(token["bbox"], width, height)
        box = [left, top, right - left, bottom - top]
        lines.append({"text": " ".join(token["text"] for token in tokens), "bbox": box,
                      "bbox_normalized": normalized_box(box, width, height),
                      "confidence": round(sum(confidences) / len(confidences), 6), "tokens": tokens})
    if not lines:
        warnings.append("Tesseract returned no recognized words; the page may be blank or unreadable.")
    return {"image": str(image), "image_width": width, "image_height": height,
            "backend": "tesseract", "lines": lines, "warnings": warnings}


def discover_pdfs(input_dir):
    if not input_dir.is_dir():
        return []
    return sorted((path for path in input_dir.rglob("*")
                   if path.is_file() and not path.is_symlink() and path.suffix.lower() == ".pdf"),
                  key=lambda path: str(path))


class Pipeline:
    def __init__(self, args):
        self.args = args
        self.case_path = Path(args.case).resolve()
        self.input_dir = Path(args.input_dir).resolve()
        self.work = Path(args.work).resolve()
        self.output = Path(args.output).resolve()
        self.output.mkdir(parents=True, exist_ok=True)
        self.work.mkdir(parents=True, exist_ok=True)
        self.pages_output = self.output / "pages"
        self.blocks_path = self.output / "blocks.jsonl"
        self.blocks_handle = None
        self.review_items = []
        self.audit = {"started_at": utc_now(), "tool": "scan-ocr-guard", "version": "1.0.0",
                      "configuration": vars(args).copy(), "runtime": {"python": platform.python_version(),
                      "platform": platform.platform()}, "tools": {}, "documents": [], "warnings": []}
        self.transcript = ["# Selective OCR recovery transcript", "",
                           "OCR is probabilistic. Confidence flags are review prompts, not proof of correctness.",
                           "No spelling or scientific-value repair has been applied.", ""]
        self.case = {}
        self.result = result_shell({}, "partial", "Initialization has not completed.")

    def write_result(self, state, reason, extra=None):
        self.result = result_shell(self.case, state, reason)
        if extra:
            self.result["_scan_ocr_guard"].update(extra)
        source_records = [{"document_id": item.get("document_id"), "path": item.get("path"),
                           "sha256": item.get("sha256"), "status": item.get("status")}
                          for item in self.audit.get("documents", [])]
        if "sources" not in self.result or isinstance(self.result.get("sources"), (list, type(None))):
            self.result["sources"] = source_records
        else:
            self.result["extraction_sources"] = source_records
        dump_json(self.output / "result.json", self.result)

    def add_review(self, kind, severity, detail, document=None, page=None, block_id=None,
                   confidence=None, image=None, tokens=None):
        item = {"kind": kind, "severity": severity, "detail": detail, "document": document,
                "page": page, "block_id": block_id, "bbox": None, "confidence": confidence,
                "rendered_image": str(image) if image else None}
        if tokens is not None:
            item["low_confidence_tokens"] = tokens
        self.review_items.append(item)

    def detect_tools(self):
        tools = self.audit["tools"]
        tools["pdftotext"] = shutil.which("pdftotext")
        tools["pdftoppm"] = shutil.which("pdftoppm")
        tools["tesseract"] = shutil.which("tesseract")
        swift = shutil.which("swift")
        if not swift and Path("/usr/bin/swift").is_file():
            swift = "/usr/bin/swift"
        tools["swift"] = swift
        tools["vision_helper"] = str(Path(__file__).with_name("vision_ocr.swift"))
        if tools["pdftotext"]:
            response = command([tools["pdftotext"], "-v"], 20)
            tools["pdftotext_version"] = (response["stderr"] or response["stdout"].decode("utf-8", "replace")).strip()
        requested = self.args.ocr_backend
        if requested == "auto":
            if platform.system().lower() == "linux" and tools["tesseract"]:
                selected = "tesseract"
            elif tools["tesseract"]:
                selected = "tesseract"
            elif swift and platform.system() == "Darwin" and Path(tools["vision_helper"]).is_file():
                selected = "swift"
            else:
                selected = None
        else:
            selected = requested
        if selected == "tesseract" and not tools["tesseract"]:
            self.audit["warnings"].append("Tesseract backend requested but not found.")
            selected = None
        if selected == "swift" and (not swift or platform.system() != "Darwin" or not Path(tools["vision_helper"]).is_file()):
            self.audit["warnings"].append("Swift/Vision backend requested but macOS, swift, or the helper is unavailable.")
            selected = None
        self.backend = selected
        tools["selected_ocr_backend"] = selected
        if not tools["pdftotext"]:
            self.audit["warnings"].append("pdftotext is missing; native page-state classification cannot run.")
        if not tools["pdftoppm"]:
            self.audit["warnings"].append("pdftoppm is missing; pages requiring OCR cannot be rendered.")
        if not selected:
            self.audit["warnings"].append("No OCR backend is available; weak or absent pages will remain unresolved.")

    def native_pages(self, pdf):
        response = command([self.audit["tools"]["pdftotext"], "-layout", "-enc", "UTF-8", str(pdf), "-"],
                           self.args.timeout)
        if response["returncode"] != 0:
            message = response["stderr"].strip() or "pdftotext failed without an error message."
            raise RuntimeError("Native extraction failed (encrypted, malformed, or unreadable PDF): " + message)
        text = response["stdout"].decode("utf-8", "replace")
        pages = text.split("\f")
        if pages and pages[-1] == "":
            pages.pop()
        if not pages:
            pages = [""]
        if response["stderr"].strip():
            self.audit["warnings"].append("%s: pdftotext warning: %s" % (pdf.name, response["stderr"].strip()))
        return pages

    def render_page(self, pdf, page_number, prefix):
        prefix.parent.mkdir(parents=True, exist_ok=True)
        response = command([self.audit["tools"]["pdftoppm"], "-f", str(page_number), "-l", str(page_number),
                            "-singlefile", "-r", str(self.args.dpi), "-png", str(pdf), str(prefix)], self.args.timeout)
        image = prefix.with_suffix(".png")
        if response["returncode"] != 0 or not image.is_file():
            return None, response["stderr"].strip() or "pdftoppm did not create a PNG."
        return image, None

    def run_swift_batch(self, images, destination):
        destination.mkdir(parents=True, exist_ok=True)
        if not images:
            return
        swift_arguments = [self.audit["tools"]["swift"], str(Path(self.audit["tools"]["vision_helper"])),
                           "--output-dir", str(destination)]
        if self.args.vision_languages:
            swift_arguments.extend(["--languages", self.args.vision_languages])
        swift_arguments.extend(str(image) for image in images)
        arguments = swift_arguments
        # Some CLT upgrades leave a stale module.modulemap beside its replacement,
        # bridging.modulemap. Hide only the stale file in child processes; never edit
        # the operating system. If sandbox-exec is absent, compilation fails honestly.
        swift_include = Path("/Library/Developer/CommandLineTools/usr/include/swift")
        stale_map = swift_include / "module.modulemap"
        replacement_map = swift_include / "bridging.modulemap"
        sandbox = shutil.which("sandbox-exec") or "/usr/bin/sandbox-exec"
        if stale_map.is_file() and replacement_map.is_file() and Path(sandbox).is_file():
            profile = '(version 1)(allow default)(deny file-read* (literal "%s"))' % stale_map
            arguments = [sandbox, "-p", profile] + swift_arguments
            self.audit["tools"]["swift_module_map_workaround"] = "sandbox-exec hides stale SwiftBridging module.modulemap; no system modification"
        response = command(arguments, max(self.args.timeout, self.args.timeout * len(images)))
        self.audit["tools"]["swift_last_returncode"] = response["returncode"]
        if response["stderr"].strip():
            self.audit["warnings"].append("Swift/Vision diagnostics: " + response["stderr"].strip())
        if response["returncode"] != 0:
            self.audit["warnings"].append("Swift/Vision batch returned nonzero; per-page outputs are checked individually.")

    def emit_native_block(self, document, page_number, text, state):
        block_id = "%s-p%04d-native" % (document, page_number)
        block = {"block_id": block_id, "document": document, "page": page_number, "bbox": None,
                 "bbox_normalized": None, "confidence": None, "confidence_basis": "not_supplied_by_pdftotext",
                 "backend": "pdftotext", "native_state": state, "text": text.rstrip()}
        self.blocks_handle.write(json.dumps(block, ensure_ascii=False) + "\n")

    def process_document(self, pdf, document_index):
        document_id = "doc-%03d" % document_index
        relative_name = str(pdf.relative_to(self.input_dir))
        record = {"document_id": document_id, "path": str(pdf), "sha256": sha256(pdf), "pages": [],
                  "status": "started", "errors": []}
        self.audit["documents"].append(record)
        self.transcript.extend(["# Document: %s" % relative_name, ""])
        if not self.audit["tools"]["pdftotext"]:
            record["status"] = "failed"
            record["errors"].append("pdftotext unavailable")
            self.add_review("document_error", "blocking", "pdftotext unavailable", document_id)
            return record
        try:
            native_texts = self.native_pages(pdf)
        except RuntimeError as exc:
            record["status"] = "failed"
            record["errors"].append(str(exc))
            self.add_review("document_error", "blocking", str(exc), document_id)
            self.transcript.extend(["[Native extraction failed: %s]" % exc, ""])
            return record

        page_records = []
        selected = []
        for page_number, native_text in enumerate(native_texts, 1):
            state, state_reason, metrics = classify_native(native_text, self.args.min_native_chars)
            ocr_requested = self.args.force or state != "healthy"
            page_record = {"page": page_number, "native_state": state, "native_state_reason": state_reason,
                           "native_metrics": metrics, "ocr_requested": ocr_requested,
                           "ocr_attempted": False, "backend": None, "source": None, "warnings": []}
            page_records.append(page_record)
            if ocr_requested:
                selected.append(page_number)
        record["native_page_count"] = len(native_texts)

        images = {}
        if selected and self.audit["tools"]["pdftoppm"]:
            for page_number in selected:
                prefix = self.work / "rendered" / document_id / ("%s-page-%04d" % (document_id, page_number))
                image, error = self.render_page(pdf, page_number, prefix)
                if error:
                    page_records[page_number - 1]["warnings"].append("Render failed: " + error)
                    self.add_review("render_error", "blocking", error, document_id, page_number)
                else:
                    images[page_number] = image
            if self.backend == "swift":
                self.run_swift_batch(list(images.values()), self.work / "vision" / document_id)

        for page_number, native_text in enumerate(native_texts, 1):
            page_record = page_records[page_number - 1]
            state = page_record["native_state"]
            ocr = None
            image = images.get(page_number)
            if page_record["ocr_requested"] and self.backend and self.audit["tools"]["pdftoppm"] and image:
                page_record["ocr_attempted"] = True
                page_record["backend"] = self.backend
                if self.backend == "tesseract":
                    ocr = tesseract_ocr(image, self.audit["tools"]["tesseract"], self.args.language,
                                        self.args.timeout, page_number)
                else:
                    source = self.work / "vision" / document_id / (image.stem + ".json")
                    try:
                        ocr = json.loads(source.read_text(encoding="utf-8"))
                        if not isinstance(ocr.get("lines"), list):
                            raise ValueError("Vision JSON has no lines array")
                    except (OSError, ValueError, json.JSONDecodeError) as exc:
                        ocr = empty_ocr(image, "swift-vision", "Vision output missing or invalid: %s" % exc)
            elif page_record["ocr_requested"]:
                reason = "OCR was required but could not be attempted; inspect tool availability and render errors."
                page_record["warnings"].append(reason)
                self.add_review("ocr_unavailable", "blocking", reason, document_id, page_number, image=image)

            page_dir = self.pages_output / document_id
            page_dir.mkdir(parents=True, exist_ok=True)
            text_path = page_dir / ("page-%04d.txt" % page_number)
            lines = ocr.get("lines", []) if ocr else []
            if ocr is not None:
                ocr["document"] = document_id
                ocr["page"] = page_number
                ocr["native_state"] = state
                ocr["native_text"] = native_text
                ocr["render_dpi"] = self.args.dpi
                for warning in ocr.get("warnings", []):
                    page_record["warnings"].append(warning)
                write_normalized_tsv(page_dir / ("page-%04d.tsv" % page_number), ocr, page_number)
                dump_json(page_dir / ("page-%04d.json" % page_number), ocr)

            if lines:
                selected_text = "\n".join(line.get("text", "") for line in lines)
                source = ocr["backend"]
            elif native_text.strip():
                selected_text = native_text.rstrip()
                source = "pdftotext_fallback" if page_record["ocr_requested"] else "pdftotext"
                if page_record["ocr_requested"]:
                    warning = "OCR recovered no lines; native text is preserved as a fallback and still requires review."
                    page_record["warnings"].append(warning)
            else:
                selected_text = ""
                source = "none"
            page_record["source"] = source
            text_path.write_text(selected_text + ("\n" if selected_text else ""), encoding="utf-8")
            page_record["text_artifact"] = str(text_path.relative_to(self.output))

            if ocr is None:
                self.emit_native_block(document_id, page_number, native_text, state)
            else:
                confidences = []
                if not lines:
                    detail = "No OCR text was recovered; page may be blank, low resolution, rotated, or unreadable."
                    self.add_review("no_ocr_text", "review", detail, document_id, page_number, image=image)
                for line_index, line in enumerate(lines, 1):
                    confidence_value = finite_confidence(line.get("confidence"))
                    if confidence_value is not None:
                        confidences.append(confidence_value)
                    block_id = "%s-p%04d-l%04d" % (document_id, page_number, line_index)
                    token_values = [finite_confidence(token.get("confidence")) for token in line.get("tokens", [])]
                    token_values = [value for value in token_values if value is not None]
                    block = {"block_id": block_id, "document": document_id, "page": page_number,
                             "bbox": line.get("bbox"), "bbox_normalized": line.get("bbox_normalized"),
                             "confidence": confidence_value, "confidence_basis": "ocr_line",
                             "backend": ocr["backend"], "native_state": state, "text": line.get("text", ""),
                             "token_count": len(line.get("tokens", [])),
                             "token_confidence_min": min(token_values) if token_values else None,
                             "rendered_image": str(image) if image else None}
                    self.blocks_handle.write(json.dumps(block, ensure_ascii=False) + "\n")
                    low_tokens = []
                    for token in line.get("tokens", []):
                        token_confidence = finite_confidence(token.get("confidence"))
                        if token_confidence is not None and token_confidence < self.args.review_threshold:
                            low_tokens.append({"text": token.get("text", ""), "confidence": token_confidence,
                                               "bbox": token.get("bbox")})
                    if (confidence_value is not None and confidence_value < self.args.review_threshold) or low_tokens:
                        self.add_review("low_confidence", "review",
                                        "Compare this OCR line and flagged tokens with the rendered page; do not guess corrections.",
                                        document_id, page_number, block_id, confidence_value, image, low_tokens)
                        self.review_items[-1]["bbox"] = line.get("bbox")
                page_record["ocr_line_count"] = len(lines)
                page_record["ocr_confidence_mean"] = round(sum(confidences) / len(confidences), 6) if confidences else None
                page_record["ocr_confidence_min"] = min(confidences) if confidences else None

            self.transcript.extend(["## Page %d" % page_number,
                                    "Native state: `%s`; selected source: `%s`; backend: `%s`." %
                                    (state, source, page_record["backend"] or "none"), ""])
            self.transcript.extend([selected_text if selected_text else "[No readable text recovered.]", ""])
            if page_record["warnings"]:
                self.transcript.extend(["Warnings: " + " | ".join(page_record["warnings"]), ""])
        record["pages"] = page_records
        record["status"] = "partial" if any(item["warnings"] for item in page_records) else "extracted"
        return record

    def finish(self, state, reason):
        self.blocks_handle.close()
        self.blocks_handle = None
        (self.output / "ocr_text.md").write_text("\n".join(self.transcript), encoding="utf-8")
        dump_json(self.output / "review_queue.json", {"review_threshold": self.args.review_threshold,
                  "item_count": len(self.review_items), "items": self.review_items})
        self.audit["finished_at"] = utc_now()
        self.audit["selected_ocr_backend"] = self.backend
        self.audit["review_item_count"] = len(self.review_items)
        dump_json(self.output / "audit.json", self.audit)
        extracted_pages = sum(len(document.get("pages", [])) for document in self.audit["documents"])
        ocr_pages = sum(1 for document in self.audit["documents"] for page in document.get("pages", [])
                        if page.get("ocr_attempted"))
        self.write_result(state, reason, {"extracted_page_count": extracted_pages, "ocr_page_count": ocr_pages,
                          "review_item_count": len(self.review_items),
                          "artifacts": {"transcript": "ocr_text.md", "blocks": "blocks.jsonl",
                                        "review_queue": "review_queue.json", "audit": "audit.json"},
                          "next_step": "Read the evidence, inspect flagged PNGs in work, answer the actual case, and replace this extraction status with an honest final task status."})
        files = []
        for path in sorted(self.output.rglob("*")):
            if path.is_file() and path.name != "manifest.json":
                files.append({"path": str(path.relative_to(self.output)), "bytes": path.stat().st_size,
                              "sha256": sha256(path)})
        dump_json(self.output / "manifest.json", {"created_at": utc_now(), "rendered_pngs_location": str(self.work / "rendered"),
                  "rendered_pngs_in_output": False, "files": files})

    def run(self):
        self.backend = None
        try:
            self.case = json.loads(self.case_path.read_text(encoding="utf-8"))
            if not isinstance(self.case, dict):
                raise ValueError("case.json must contain a JSON object")
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            self.case = {}
            self.blocks_handle = self.blocks_path.open("w", encoding="utf-8")
            self.audit["warnings"].append("Cannot read case.json: %s" % exc)
            self.finish("failed", "Cannot read the original case.json; original case_id and contract are unavailable.")
            return 2
        self.write_result("partial", "Case loaded; PDF discovery and extraction have not completed.")
        self.detect_tools()
        self.blocks_handle = self.blocks_path.open("w", encoding="utf-8")
        pdfs = discover_pdfs(self.input_dir)
        self.audit["discovered_pdfs"] = [str(path) for path in pdfs]
        if not pdfs:
            self.audit["warnings"].append("No PDF artifacts found under input-dir.")
            self.add_review("missing_input", "blocking", "No PDF artifacts found under %s." % self.input_dir)
            self.finish("failed", "No PDF artifacts were found; no scientific content was extracted.")
            return 2
        for index, pdf in enumerate(pdfs, 1):
            try:
                self.process_document(pdf, index)
            except Exception as exc:  # Preserve partial artifacts for agent inspection.
                document_id = "doc-%03d" % index
                self.audit["warnings"].append("Unexpected error for %s: %s" % (pdf, exc))
                for document in self.audit["documents"]:
                    if document["document_id"] == document_id:
                        document["status"] = "failed"
                        document["errors"].append("Unexpected processing error: %s" % exc)
                self.add_review("document_error", "blocking", "Unexpected processing error: %s" % exc, document_id)
        failed_documents = [doc for doc in self.audit["documents"] if doc["status"] == "failed"]
        any_text = any(page.get("source") in ("pdftotext", "pdftotext_fallback") or
                       (page.get("source") in ("tesseract", "swift-vision") and page.get("ocr_line_count", 0) > 0)
                       for doc in self.audit["documents"] for page in doc.get("pages", []))
        if failed_documents and len(failed_documents) == len(self.audit["documents"]):
            state, reason, code = "failed", "Every discovered PDF failed processing; inspect audit and review queue.", 2
        elif not any_text:
            state, reason, code = "partial", "No readable text was recovered; blank or unreadable pages require manual review.", 0
        elif self.review_items:
            state, reason, code = "partial", "Extraction completed with unresolved errors or confidence reviews; task fields remain pending.", 0
        else:
            state, reason, code = "ready_for_agent", "Extraction completed; original task fields remain pending agent completion.", 0
        self.finish(state, reason)
        return code


def parser():
    value = argparse.ArgumentParser(description=__doc__)
    value.add_argument("--case", required=True, help="Original /input/case.json")
    value.add_argument("--input-dir", required=True, help="Directory containing actual PDF artifacts")
    value.add_argument("--work", required=True, help="Temporary work directory; rendered PNGs stay here")
    value.add_argument("--output", required=True, help="Final editable extraction artifacts")
    value.add_argument("--ocr-backend", choices=["auto", "tesseract", "swift"], default="auto")
    value.add_argument("--force", action="store_true", help="OCR every page, including healthy native text pages")
    value.add_argument("--dpi", type=int, default=200, help="Poppler render resolution (default: 200)")
    value.add_argument("--language", default="eng", help="Tesseract language code (default: eng)")
    value.add_argument("--vision-languages", default="", help="Optional comma-separated Vision language hints")
    value.add_argument("--min-native-chars", type=int, default=40, help="Minimum native alphanumeric characters for healthy text")
    value.add_argument("--review-threshold", type=float, default=0.80, help="Flag line/token confidence below this value")
    value.add_argument("--timeout", type=int, default=120, help="Per-command timeout in seconds")
    return value


def main():
    args = parser().parse_args()
    if args.dpi < 72 or args.dpi > 600:
        parser().error("--dpi must be between 72 and 600")
    if not 0 <= args.review_threshold <= 1:
        parser().error("--review-threshold must be between 0 and 1")
    if args.min_native_chars < 1 or args.timeout < 1:
        parser().error("--min-native-chars and --timeout must be positive")
    pipeline = Pipeline(args)
    try:
        return pipeline.run()
    except Exception as exc:
        if pipeline.blocks_handle:
            pipeline.blocks_handle.close()
            pipeline.blocks_handle = None
        pipeline.audit["warnings"].append("Fatal unexpected error: %s" % exc)
        dump_json(pipeline.output / "audit.json", pipeline.audit)
        dump_json(pipeline.output / "review_queue.json", {"review_threshold": args.review_threshold,
                  "item_count": 1, "items": [{"kind": "fatal_error", "severity": "blocking", "detail": str(exc)}]})
        pipeline.write_result("failed", "Fatal extraction error: %s" % exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())

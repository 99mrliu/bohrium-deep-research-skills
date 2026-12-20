#!/usr/bin/env python3
"""Validate a chart-evidence ledger and optionally finalize result.json plus audit.md."""

import argparse
import csv
import math
import os
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from common import (
    DISPOSITIONS,
    ELEMENT_TYPES,
    READINGS,
    SCHEMA_VERSION,
    SOURCE_KINDS,
    STATUSES,
    JsonInputError,
    atomic_write_text,
    json_text,
    load_json,
    output_contract_fields,
    sha256_file,
    write_json,
)


class Validator:
    def __init__(self, result, case, material_root=None):
        self.result = result
        self.case = case
        self.material_root = Path(material_root).resolve() if material_root else None
        self.issues = []
        self.sources = {}
        self.source_files = {}
        self.caption_texts = {}
        self.table_rows = {}
        self.requirements = {}
        self.dispositions = {}
        self.observations = {}
        self.claims = {}
        self.uncertainties = {}
        self.conflicts = {}
        self.gaps = {}

    def error(self, code, path, message):
        self.issues.append({"code": code, "path": path, "message": message})

    def array(self, value):
        """Use an empty sequence after a type error; never crash on malformed input."""
        return value if isinstance(value, list) else []

    def string(self, value, path, code="E_STRING", nonempty=True):
        if not isinstance(value, str) or (nonempty and not value.strip()):
            self.error(code, path, "expected a non-empty string")
            return False
        return True

    def string_list(self, value, path, allow_empty=False):
        if not isinstance(value, list) or (not allow_empty and not value):
            self.error("E_STRING_LIST", path, "expected %slist of strings" % ("an " if allow_empty else "a non-empty "))
            return []
        if any(not isinstance(item, str) or not item for item in value):
            self.error("E_STRING_LIST", path, "every item must be a non-empty string")
            return []
        if len(set(value)) != len(value):
            self.error("E_DUPLICATE_REFERENCE", path, "duplicate references are not allowed")
        return value

    def registry(self, items, key, target, path):
        if not isinstance(items, list):
            self.error("E_ARRAY", path, "expected an array")
            return
        for index, item in enumerate(items):
            item_path = "%s[%d]" % (path, index)
            if not isinstance(item, dict):
                self.error("E_OBJECT", item_path, "expected an object")
                continue
            identifier = item.get(key)
            if not self.string(identifier, item_path + "." + key, "E_ID"):
                continue
            if identifier in target:
                self.error("E_DUPLICATE_ID", item_path + "." + key, "duplicate ID %s" % identifier)
                continue
            target[identifier] = item

    def source_refs(self, value, path, allow_empty=False):
        refs = self.string_list(value, path, allow_empty)
        for ref in refs:
            if ref not in self.sources:
                self.error("E_UNKNOWN_SOURCE", path, "unknown source_id %s" % ref)
        return refs

    def requirement_refs(self, value, path, allow_empty=True):
        refs = self.string_list(value, path, allow_empty)
        for ref in refs:
            if ref not in self.requirements:
                self.error("E_UNKNOWN_REQUIREMENT", path, "unknown requirement_id %s" % ref)
        return refs

    def uncertainty_refs(self, value, path, allow_empty=True):
        refs = self.string_list(value, path, allow_empty)
        for ref in refs:
            if ref not in self.uncertainties:
                self.error("E_UNKNOWN_UNCERTAINTY", path, "unknown uncertainty_id %s" % ref)
        return refs

    def validate_sources(self):
        self.registry(self.result.get("sources"), "source_id", self.sources, "sources")
        for source_id, source in self.sources.items():
            path = "sources[%s]" % source_id
            if source.get("kind") not in SOURCE_KINDS:
                self.error("E_SOURCE_KIND", path + ".kind", "unsupported source kind")
            self.string(source.get("path"), path + ".path", "E_SOURCE_PATH")
            if not isinstance(source.get("supplied"), bool):
                self.error("E_SUPPLIED", path + ".supplied", "supplied must be boolean")
            digest = source.get("sha256")
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                self.error("E_SHA256", path + ".sha256", "expected a lowercase SHA-256 hex digest")
            if source.get("kind") == "original_figure":
                self.string(source.get("figure_id"), path + ".figure_id", "E_FIGURE_LOCATOR")
            if source.get("kind") == "original_table":
                self.string(source.get("table_id"), path + ".table_id", "E_TABLE_LOCATOR")
            if source.get("kind") == "caption" and not isinstance(source.get("mentions", []), list):
                self.error("E_MENTIONS", path + ".mentions", "mentions must be an array")
            if self.material_root and source.get("supplied") and isinstance(source.get("path"), str):
                candidate = Path(source["path"])
                was_relative = not candidate.is_absolute()
                if was_relative:
                    candidate = self.material_root / candidate
                try:
                    resolved = candidate.resolve()
                    if was_relative and os.path.commonpath([str(resolved), str(self.material_root)]) != str(self.material_root):
                        raise ValueError("relative source path escapes material root")
                    if not resolved.is_file():
                        raise ValueError("source file does not exist")
                    actual = sha256_file(resolved)
                    self.source_files[source_id] = resolved
                    if isinstance(digest, str) and actual != digest:
                        self.error("E_SOURCE_HASH", path + ".sha256", "source hash does not match supplied material")
                except (OSError, ValueError) as exc:
                    self.error("E_SOURCE_FILE", path + ".path", str(exc))
        if self.result.get("status") in {"success", "partial"}:
            figures = [item for item in self.sources.values() if item.get("kind") == "original_figure" and item.get("supplied")]
            if len(figures) != 1:
                self.error("E_FIGURE_COUNT", "sources", "success/partial requires exactly one supplied original_figure; use input_error otherwise")

    def validate_uncertainties(self):
        self.registry(self.result.get("uncertainties"), "uncertainty_id", self.uncertainties, "uncertainties")
        for uid, item in self.uncertainties.items():
            path = "uncertainties[%s]" % uid
            self.string(item.get("description"), path + ".description", "E_UNCERTAINTY")
            self.string_list(item.get("observation_ids"), path + ".observation_ids", True)
            self.string_list(item.get("claim_ids"), path + ".claim_ids", True)
            if not item.get("observation_ids") and not item.get("claim_ids"):
                self.error("E_UNCERTAINTY_SCOPE", path, "uncertainty must apply to an observation or claim")

    def validate_cell(self, cell, path):
        if not isinstance(cell, dict):
            self.error("E_CELL_LOCATOR", path, "cell must be an object with row and column")
            return False
        valid = True
        for key in ("row", "column"):
            value = cell.get(key)
            if isinstance(value, bool) or not isinstance(value, (str, int)) or (isinstance(value, str) and not value):
                self.error("E_CELL_LOCATOR", path + "." + key, "row/column must be a non-empty string or integer")
                valid = False
        return valid

    def verify_caption_quote(self, source_id, quote, path):
        if source_id not in self.source_files:
            return  # The source registry already reports an unresolved file.
        if source_id not in self.caption_texts:
            try:
                with self.source_files[source_id].open("r", encoding="utf-8", newline="") as stream:
                    self.caption_texts[source_id] = stream.read()
            except (OSError, UnicodeError) as exc:
                self.caption_texts[source_id] = None
                self.error("E_CAPTION_SOURCE_READ", path, "caption source is not readable UTF-8: %s" % exc)
        text = self.caption_texts[source_id]
        if text is not None and quote not in text:
            self.error("E_CAPTION_QUOTE_MISMATCH", path, "quote is not an exact substring of this caption source")

    def read_table_rows(self, source_id, path):
        if source_id not in self.source_files:
            return None  # The source registry already reports an unresolved file.
        if source_id not in self.table_rows:
            source_path = self.source_files[source_id]
            delimiter = "\t" if source_path.suffix.lower() == ".tsv" else ","
            try:
                with source_path.open("r", encoding="utf-8", newline="") as stream:
                    self.table_rows[source_id] = list(csv.reader(stream, delimiter=delimiter, strict=True))
            except (OSError, UnicodeError, csv.Error) as exc:
                self.table_rows[source_id] = None
                self.error("E_TABLE_SOURCE_READ", path, "table is not readable UTF-8 CSV/TSV: %s" % exc)
        return self.table_rows[source_id]

    def verify_table_number(self, source_id, cell, value, path, value_path):
        source_path = self.source_files.get(source_id)
        if source_path is None or source_path.suffix.lower() not in {".csv", ".tsv"}:
            return  # Other table formats are outside this content check.
        rows = self.read_table_rows(source_id, path + ".cell")
        if rows is None:
            return
        if not rows or not rows[0]:
            self.error("E_TABLE_STRUCTURE", path + ".cell", "table requires a nonempty header row")
            return
        header = rows[0]

        column = cell["column"]
        if isinstance(column, int):
            if column < 1 or column > len(header):
                self.error("E_TABLE_COLUMN_LOCATOR", path + ".cell.column", "1-based column index is outside the header")
                return
            column_index = column - 1
        else:
            matches = [index for index, name in enumerate(header) if name == column]
            if len(matches) != 1:
                self.error("E_TABLE_COLUMN_LOCATOR", path + ".cell.column", "column string must match exactly one header cell")
                return
            column_index = matches[0]

        row = cell["row"]
        if isinstance(row, int):
            if row < 1 or row >= len(rows):
                self.error("E_TABLE_ROW_LOCATOR", path + ".cell.row", "1-based data row index is outside the table")
                return
            row_index = row
        else:
            matches = [index for index in range(1, len(rows)) if rows[index] and rows[index][0] == row]
            if len(matches) != 1:
                self.error("E_TABLE_ROW_LOCATOR", path + ".cell.row", "row string must match exactly one first-column cell")
                return
            row_index = matches[0]
        if column_index >= len(rows[row_index]):
            self.error("E_TABLE_STRUCTURE", path + ".cell", "resolved row has no cell at the resolved column")
            return

        cell_text = rows[row_index][column_index]
        if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", cell_text.strip()):
            self.error("E_TABLE_CELL_NUMERIC", path + ".cell", "direct numeric verification requires a simple full-cell numeric value")
            return
        try:
            actual = Decimal(cell_text.strip())
            expected = Decimal(str(value["value"]))
            value_matches = actual == expected
        except (InvalidOperation, ValueError, ArithmeticError):
            value_matches = False
        if not value_matches:
            self.error("E_TABLE_VALUE_MISMATCH", value_path + ".value", "numeric value differs from the resolved table cell")

        unit_match = re.search(r"(?:\(([^()]*)\)|\[([^\[\]]*)\])\s*$", header[column_index])
        header_unit = (unit_match.group(1) if unit_match and unit_match.group(1) is not None else unit_match.group(2) if unit_match else "").strip()
        expected_unit = header_unit or "1"
        observation_unit = value.get("unit")
        if isinstance(observation_unit, str) and observation_unit.strip() and observation_unit != expected_unit:
            self.error("E_TABLE_UNIT_MISMATCH", value_path + ".unit", "unit must exactly match the trailing header unit, or '1' when the header has none")

    def validate_requirements(self):
        self.registry(self.result.get("required_elements"), "requirement_id", self.requirements, "required_elements")
        figure_scoped = {"figure", "panel", "axis", "legend", "series", "data_mark", "error_bar", "significance", "scale_bar"}
        panel_scoped = {"panel", "axis", "series", "data_mark", "error_bar", "significance", "scale_bar"}
        table_scoped = {"table", "table_row", "table_column", "table_cell"}
        for rid, item in self.requirements.items():
            path = "required_elements[%s]" % rid
            kind = item.get("element_type")
            if kind not in ELEMENT_TYPES:
                self.error("E_ELEMENT_TYPE", path + ".element_type", "unsupported element type")
            self.source_refs(item.get("source_ids"), path + ".source_ids")
            self.string(item.get("rationale"), path + ".rationale", "E_RATIONALE")
            if kind in figure_scoped or kind == "caption_mentioned_figure":
                self.string(item.get("figure_id"), path + ".figure_id", "E_FIGURE_LOCATOR")
            if kind in panel_scoped:
                self.string(item.get("panel_id"), path + ".panel_id", "E_PANEL_LOCATOR")
            if kind == "series":
                self.string(item.get("series_id"), path + ".series_id", "E_SERIES_LOCATOR")
                self.string(item.get("legend_label"), path + ".legend_label", "E_LEGEND_BINDING")
            if kind in table_scoped:
                self.string(item.get("table_id"), path + ".table_id", "E_TABLE_LOCATOR")
            if kind == "table_cell":
                self.validate_cell(item.get("cell"), path + ".cell")
            if kind in {"caption", "caption_mentioned_figure"}:
                source_kinds = {self.sources[sid].get("kind") for sid in self.array(item.get("source_ids")) if sid in self.sources}
                if "caption" not in source_kinds:
                    self.error("E_CAPTION_SOURCE", path + ".source_ids", "caption elements require a caption source")

        dispositions = self.result.get("element_dispositions")
        if not isinstance(dispositions, list):
            self.error("E_ARRAY", "element_dispositions", "expected an array")
            dispositions = []
        seen = set()
        for index, item in enumerate(dispositions):
            path = "element_dispositions[%d]" % index
            if not isinstance(item, dict):
                self.error("E_OBJECT", path, "expected an object")
                continue
            rid = item.get("requirement_id")
            if not self.string(rid, path + ".requirement_id", "E_ID"):
                continue
            if rid in seen:
                self.error("E_DUPLICATE_DISPOSITION", path, "requirement %s has more than one disposition" % rid)
            seen.add(rid)
            self.dispositions[rid] = item
            if rid not in self.requirements:
                self.error("E_UNKNOWN_REQUIREMENT", path + ".requirement_id", "unknown requirement_id")
            disposition = item.get("disposition")
            if disposition not in DISPOSITIONS:
                self.error("E_DISPOSITION", path + ".disposition", "unsupported disposition")
            refs = self.source_refs(item.get("source_ids"), path + ".source_ids")
            if rid in self.requirements:
                allowed = set(self.array(self.requirements[rid].get("source_ids")))
                if any(ref not in allowed for ref in refs):
                    self.error("E_DISPOSITION_SOURCE", path + ".source_ids", "disposition sources must be declared by the requirement")
            self.string(item.get("details"), path + ".details", "E_DISPOSITION_REASON")
            self.string_list(item.get("observation_ids"), path + ".observation_ids", True)
            uncertainty_ids = self.uncertainty_refs(item.get("uncertainty_ids", []), path + ".uncertainty_ids")
            if disposition in {"unreadable", "conflicting"} and not uncertainty_ids:
                self.error("E_UNCERTAINTY_REQUIRED", path + ".uncertainty_ids", "unreadable/conflicting dispositions require explicit uncertainty")
        for rid in self.requirements:
            if rid not in seen:
                self.error("E_REQUIRED_DISPOSITION_MISSING", "element_dispositions", "required element %s has no disposition" % rid)
        # The inventory is task-extensible, but supplied top-level materials cannot be deleted from it.
        for sid, source in self.sources.items():
            if not source.get("supplied"):
                continue
            kind = source.get("kind")
            if kind == "original_figure":
                matches = [req for req in self.requirements.values() if req.get("element_type") == "figure" and req.get("figure_id") == source.get("figure_id") and sid in self.array(req.get("source_ids"))]
                if not matches:
                    self.error("E_SUPPLIED_FIGURE_OMITTED", "required_elements", "supplied figure source %s has no figure requirement" % sid)
            elif kind == "original_table":
                matches = [req for req in self.requirements.values() if req.get("element_type") == "table" and req.get("table_id") == source.get("table_id") and sid in self.array(req.get("source_ids"))]
                if not matches:
                    self.error("E_SUPPLIED_TABLE_OMITTED", "required_elements", "supplied table source %s has no table requirement" % sid)
            elif kind == "caption":
                matches = [req for req in self.requirements.values() if req.get("element_type") == "caption" and sid in self.array(req.get("source_ids"))]
                if not matches:
                    self.error("E_SUPPLIED_CAPTION_OMITTED", "required_elements", "caption source %s has no caption requirement" % sid)

    def validate_value(self, value, path, allow_null=False):
        if value is None and allow_null:
            return
        if not isinstance(value, dict) or value.get("kind") not in {"number", "text", "boolean", "not_determinable"}:
            self.error("E_VALUE", path, "value requires kind number/text/boolean/not_determinable")
            return
        kind = value["kind"]
        if kind == "number":
            number = value.get("value")
            invalid_number = isinstance(number, bool) or not isinstance(number, (int, float))
            if isinstance(number, float) and not math.isfinite(number):
                invalid_number = True
            if invalid_number:
                self.error("E_FINITE_NUMBER", path + ".value", "numeric value must be finite and non-boolean")
            self.string(value.get("unit"), path + ".unit", "E_UNIT_REQUIRED")
        elif kind == "text":
            self.string(value.get("text"), path + ".text", "E_VALUE")
        elif kind == "boolean" and not isinstance(value.get("value"), bool):
            self.error("E_VALUE", path + ".value", "boolean value must be true or false")

    def validate_observations(self):
        self.registry(self.result.get("observations"), "observation_id", self.observations, "observations")
        for oid, item in self.observations.items():
            path = "observations[%s]" % oid
            self.string(item.get("statement"), path + ".statement", "E_OBSERVATION")
            reading = item.get("reading")
            if reading not in READINGS:
                self.error("E_READING", path + ".reading", "unsupported reading classification")
            refs = self.source_refs(item.get("source_ids"), path + ".source_ids")
            self.validate_value(item.get("value"), path + ".value")
            value = item.get("value")
            if isinstance(value, dict):
                if reading == "not_determinable" and value.get("kind") != "not_determinable":
                    self.error("E_NOT_DETERMINABLE_VALUE", path + ".value", "not_determinable reading cannot carry a factual value")
                if value.get("kind") == "not_determinable" and reading != "not_determinable":
                    self.error("E_NOT_DETERMINABLE_READING", path + ".reading", "not_determinable value requires matching reading")
            uncertainty_ids = self.uncertainty_refs(item.get("uncertainty_ids", []), path + ".uncertainty_ids")
            flags = self.string_list(item.get("quality_flags", []), path + ".quality_flags", True)
            conflict_ids = self.string_list(item.get("conflict_ids", []), path + ".conflict_ids", True)
            if reading in {"estimate", "not_determinable"} and not uncertainty_ids:
                self.error("E_UNCERTAINTY_REQUIRED", path + ".uncertainty_ids", "estimated/not-determinable observations require explicit uncertainty")
            if (conflict_ids or "unreadable" in flags) and not uncertainty_ids:
                self.error("E_UNCERTAINTY_REQUIRED", path + ".uncertainty_ids", "conflicting/unreadable observations require explicit uncertainty")
            for uid in uncertainty_ids:
                uncertainty = self.uncertainties.get(uid)
                if uncertainty and oid not in self.array(uncertainty.get("observation_ids")):
                    self.error("E_UNCERTAINTY_BACKREF", path + ".uncertainty_ids", "uncertainty %s does not list %s" % (uid, oid))

            subject = item.get("subject")
            if not isinstance(subject, dict):
                self.error("E_SUBJECT", path + ".subject", "subject must bind figure/panel/series context")
                subject = {}
            if subject.get("panel_id") and not subject.get("figure_id"):
                self.error("E_PANEL_BINDING", path + ".subject", "panel subject requires figure_id")
            if subject.get("series_id"):
                if not subject.get("panel_id"):
                    self.error("E_SERIES_BINDING", path + ".subject", "series subject requires panel_id")
                self.string(subject.get("legend_label"), path + ".subject.legend_label", "E_LEGEND_BINDING")
                matches = [req for req in self.requirements.values() if req.get("element_type") == "series" and req.get("series_id") == subject.get("series_id") and req.get("panel_id") == subject.get("panel_id") and req.get("figure_id") == subject.get("figure_id")]
                if not matches:
                    self.error("E_SERIES_BINDING", path + ".subject", "series has no matching required-element inventory entry")
                elif any(req.get("legend_label") != subject.get("legend_label") for req in matches):
                    self.error("E_LEGEND_BINDING", path + ".subject.legend_label", "legend label differs from inventory binding")
            elif subject.get("panel_id"):
                matches = [req for req in self.requirements.values() if req.get("element_type") == "panel" and req.get("panel_id") == subject.get("panel_id") and req.get("figure_id") == subject.get("figure_id")]
                if not matches:
                    self.error("E_PANEL_BINDING", path + ".subject", "panel has no matching required-element inventory entry")

            locators = item.get("locators")
            if not isinstance(locators, list) or not locators:
                self.error("E_LOCATOR", path + ".locators", "observation requires source locators")
                continue
            located_sources = []
            for index, locator in enumerate(locators):
                lpath = "%s.locators[%d]" % (path, index)
                if not isinstance(locator, dict):
                    self.error("E_OBJECT", lpath, "locator must be an object")
                    continue
                sid = locator.get("source_id")
                if sid not in self.sources:
                    self.error("E_UNKNOWN_SOURCE", lpath + ".source_id", "unknown source_id")
                    continue
                located_sources.append(sid)
                if sid not in refs:
                    self.error("E_LOCATOR_SOURCE", lpath + ".source_id", "locator source not declared by observation")
                if not any(locator.get(key) not in (None, "", {}) for key in ("figure_id", "panel_id", "table_id", "cell", "region", "quote", "page", "paragraph")):
                    self.error("E_LOCATOR", lpath, "locator needs figure/panel/table/cell/region/quote/page/paragraph detail")
                kind = self.sources[sid].get("kind")
                if kind == "original_figure":
                    figure_id = locator.get("figure_id")
                    self.string(figure_id, lpath + ".figure_id", "E_FIGURE_LOCATOR")
                    if figure_id != self.sources[sid].get("figure_id"):
                        self.error("E_FIGURE_LOCATOR", lpath + ".figure_id", "figure_id does not match source registry")
                    if subject.get("figure_id") and figure_id != subject.get("figure_id"):
                        self.error("E_FIGURE_LOCATOR", lpath + ".figure_id", "locator figure must match observation subject")
                    if subject.get("panel_id") and locator.get("panel_id") != subject.get("panel_id"):
                        self.error("E_PANEL_LOCATOR", lpath + ".panel_id", "locator panel must match observation subject")
                if kind == "original_table":
                    self.string(locator.get("table_id"), lpath + ".table_id", "E_TABLE_LOCATOR")
                    if locator.get("table_id") != self.sources[sid].get("table_id"):
                        self.error("E_TABLE_LOCATOR", lpath + ".table_id", "table_id does not match source registry")
                    if subject.get("table_id") and locator.get("table_id") != subject.get("table_id"):
                        self.error("E_TABLE_LOCATOR", lpath + ".table_id", "locator table must match observation subject")
                    cell_valid = self.validate_cell(locator.get("cell"), lpath + ".cell")
                    number = value.get("value") if isinstance(value, dict) and value.get("kind") == "number" else None
                    number_valid = isinstance(number, (int, float)) and not isinstance(number, bool) and (not isinstance(number, float) or math.isfinite(number))
                    if self.material_root and reading == "direct" and number_valid and cell_valid:
                        self.verify_table_number(sid, locator["cell"], value, lpath, path + ".value")
                if kind == "caption":
                    if self.string(locator.get("quote"), lpath + ".quote", "E_CAPTION_QUOTE") and self.material_root:
                        self.verify_caption_quote(sid, locator["quote"], lpath + ".quote")
            for sid in refs:
                if sid not in located_sources:
                    self.error("E_LOCATOR_MISSING", path + ".locators", "source %s has no locator" % sid)

    def validate_claims(self):
        self.registry(self.result.get("claims"), "claim_id", self.claims, "claims")
        for cid, item in self.claims.items():
            path = "claims[%s]" % cid
            self.string(item.get("statement"), path + ".statement", "E_CLAIM")
            strength = item.get("strength")
            if strength not in READINGS:
                self.error("E_CLAIM_STRENGTH", path + ".strength", "unsupported claim strength")
            evidence = self.string_list(item.get("observation_ids"), path + ".observation_ids")
            unknown = [oid for oid in evidence if oid not in self.observations]
            for oid in unknown:
                self.error("E_UNKNOWN_OBSERVATION", path + ".observation_ids", "unknown observation_id %s" % oid)
            observations = [self.observations[oid] for oid in evidence if oid in self.observations]
            readings = {obs.get("reading") for obs in observations}
            if strength == "direct" and readings and readings != {"direct"}:
                self.error("E_CLAIM_STRENGTH", path + ".strength", "direct claim may use only direct observations")
            if strength == "estimate" and (not readings or "estimate" not in readings or readings & {"inference", "not_determinable"}):
                self.error("E_CLAIM_STRENGTH", path + ".strength", "estimate claim needs estimate/direct evidence only, with an estimate")
            if strength == "inference" and readings and readings <= {"not_determinable"}:
                self.error("E_CLAIM_STRENGTH", path + ".strength", "inference cannot rest only on not-determinable observations")
            uncertainty_ids = self.uncertainty_refs(item.get("uncertainty_ids", []), path + ".uncertainty_ids")
            conflict_ids = self.string_list(item.get("conflict_ids", []), path + ".conflict_ids", True)
            if strength in {"estimate", "not_determinable"} and not uncertainty_ids:
                self.error("E_UNCERTAINTY_REQUIRED", path + ".uncertainty_ids", "estimated/not-determinable claims require explicit uncertainty")
            if conflict_ids and not uncertainty_ids:
                self.error("E_UNCERTAINTY_REQUIRED", path + ".uncertainty_ids", "conflicting claims require explicit uncertainty")
            for uid in uncertainty_ids:
                uncertainty = self.uncertainties.get(uid)
                if uncertainty and cid not in self.array(uncertainty.get("claim_ids")):
                    self.error("E_UNCERTAINTY_BACKREF", path + ".uncertainty_ids", "uncertainty %s does not list %s" % (uid, cid))
            self.validate_value(item.get("value"), path + ".value", allow_null=True)
            value = item.get("value")
            if strength == "not_determinable" and value is not None and (not isinstance(value, dict) or value.get("kind") != "not_determinable"):
                self.error("E_NOT_DETERMINABLE_VALUE", path + ".value", "not-determinable claim cannot assert a factual value")
            if strength in {"direct", "estimate"} and isinstance(value, dict) and value.get("kind") == "number":
                matches = [obs for obs in observations if isinstance(obs.get("value"), dict) and obs["value"].get("kind") == "number" and obs["value"].get("value") == value.get("value") and obs["value"].get("unit") == value.get("unit")]
                if not matches:
                    self.error("E_CLAIM_VALUE", path + ".value", "direct/estimate claim value and unit must match supporting observation")

    def validate_conflicts(self):
        self.registry(self.result.get("conflicts"), "conflict_id", self.conflicts, "conflicts")
        for xid, item in self.conflicts.items():
            path = "conflicts[%s]" % xid
            self.string(item.get("description"), path + ".description", "E_CONFLICT")
            refs = self.string_list(item.get("observation_ids"), path + ".observation_ids")
            if len(refs) < 2:
                self.error("E_CONFLICT", path + ".observation_ids", "conflict requires at least two observations")
            for oid in refs:
                if oid not in self.observations:
                    self.error("E_UNKNOWN_OBSERVATION", path + ".observation_ids", "unknown observation %s" % oid)
                elif xid not in self.array(self.observations[oid].get("conflict_ids")):
                    self.error("E_CONFLICT_BACKREF", path, "observation %s does not reference conflict" % oid)
            if item.get("resolution") not in {"resolved", "unresolved"}:
                self.error("E_CONFLICT_RESOLUTION", path + ".resolution", "resolution must be resolved or unresolved")
            if item.get("resolution") == "resolved":
                self.string(item.get("resolution_basis"), path + ".resolution_basis", "E_CONFLICT_RESOLUTION")
        for oid, obs in self.observations.items():
            for xid in self.array(obs.get("conflict_ids")):
                if xid not in self.conflicts:
                    self.error("E_UNKNOWN_CONFLICT", "observations[%s].conflict_ids" % oid, "unknown conflict %s" % xid)
        for cid, claim in self.claims.items():
            for xid in self.array(claim.get("conflict_ids")):
                if xid not in self.conflicts:
                    self.error("E_UNKNOWN_CONFLICT", "claims[%s].conflict_ids" % cid, "unknown conflict %s" % xid)
        for uid, uncertainty in self.uncertainties.items():
            for oid in self.array(uncertainty.get("observation_ids")):
                if oid not in self.observations:
                    self.error("E_UNKNOWN_OBSERVATION", "uncertainties[%s].observation_ids" % uid, "unknown observation %s" % oid)
                elif uid not in self.array(self.observations[oid].get("uncertainty_ids")):
                    self.error("E_UNCERTAINTY_BACKREF", "uncertainties[%s]" % uid, "observation %s does not reference uncertainty" % oid)
            for cid in self.array(uncertainty.get("claim_ids")):
                if cid not in self.claims:
                    self.error("E_UNKNOWN_CLAIM", "uncertainties[%s].claim_ids" % uid, "unknown claim %s" % cid)
                elif uid not in self.array(self.claims[cid].get("uncertainty_ids")):
                    self.error("E_UNCERTAINTY_BACKREF", "uncertainties[%s]" % uid, "claim %s does not reference uncertainty" % cid)

    def validate_gaps_and_pending(self):
        self.registry(self.result.get("gaps"), "gap_id", self.gaps, "gaps")
        for gid, item in self.gaps.items():
            path = "gaps[%s]" % gid
            if item.get("kind") not in {"missing_material", "not_visible", "not_reported", "unreadable", "conflict", "other"}:
                self.error("E_GAP_KIND", path + ".kind", "unsupported gap kind")
            self.string(item.get("description"), path + ".description", "E_GAP")
            self.source_refs(item.get("source_ids"), path + ".source_ids")
            self.requirement_refs(item.get("related_requirement_ids"), path + ".related_requirement_ids")
            if not isinstance(item.get("blocks_success"), bool):
                self.error("E_GAP_BLOCKING", path + ".blocks_success", "blocks_success must be boolean")
        for rid, disposition in self.dispositions.items():
            if disposition.get("disposition") == "missing_material":
                matches = [gap for gap in self.gaps.values() if gap.get("kind") == "missing_material" and rid in self.array(gap.get("related_requirement_ids"))]
                if not matches:
                    self.error("E_MISSING_MATERIAL_GAP", "gaps", "missing_material disposition %s requires an explicit gap" % rid)
            for oid in self.array(disposition.get("observation_ids")):
                if oid not in self.observations:
                    self.error("E_UNKNOWN_OBSERVATION", "element_dispositions[%s].observation_ids" % rid, "unknown observation %s" % oid)

        pending = self.result.get("pending_work")
        if not isinstance(pending, list):
            self.error("E_ARRAY", "pending_work", "expected an array")
            pending = []
        seen = set()
        for index, item in enumerate(pending):
            path = "pending_work[%d]" % index
            if not isinstance(item, dict):
                self.error("E_OBJECT", path, "pending work item must be an object")
                continue
            task_id = item.get("task_id")
            if self.string(task_id, path + ".task_id", "E_ID"):
                if task_id in seen:
                    self.error("E_DUPLICATE_ID", path + ".task_id", "duplicate pending task ID")
                seen.add(task_id)
            self.string(item.get("description"), path + ".description", "E_PENDING")
            self.requirement_refs(item.get("related_requirement_ids"), path + ".related_requirement_ids")

        for sid, source in self.sources.items():
            if source.get("kind") != "caption":
                continue
            for index, mention in enumerate(self.array(source.get("mentions"))):
                path = "sources[%s].mentions[%d]" % (sid, index)
                if not isinstance(mention, dict):
                    self.error("E_OBJECT", path, "caption mention must be an object")
                    continue
                figure_id = mention.get("figure_id")
                self.string(figure_id, path + ".figure_id", "E_FIGURE_LOCATOR")
                if not isinstance(mention.get("pixels_supplied"), bool):
                    self.error("E_PIXELS_SUPPLIED", path + ".pixels_supplied", "pixels_supplied must be boolean")
                    continue
                supplied_figures = [s for s in self.sources.values() if s.get("kind") == "original_figure" and s.get("figure_id") == figure_id and s.get("supplied")]
                if mention["pixels_supplied"] and not supplied_figures:
                    self.error("E_MISSING_SOURCE", path, "caption says pixels supplied but registry has no matching original figure")
                if not mention["pixels_supplied"]:
                    if supplied_figures:
                        self.error("E_PIXEL_CONTRADICTION", path, "caption-only figure conflicts with supplied figure registry")
                    requirements = [rid for rid, req in self.requirements.items() if req.get("element_type") == "caption_mentioned_figure" and req.get("figure_id") == figure_id and sid in self.array(req.get("source_ids"))]
                    if not requirements:
                        self.error("E_CAPTION_GAP", path, "caption-mentioned figure without pixels needs a required-element entry")
                    for rid in requirements:
                        if self.dispositions.get(rid, {}).get("disposition") != "missing_material":
                            self.error("E_CAPTION_GAP", path, "caption-only figure %s must have missing_material disposition" % rid)
                        if not any(gap.get("kind") == "missing_material" and rid in self.array(gap.get("related_requirement_ids")) for gap in self.gaps.values()):
                            self.error("E_CAPTION_GAP", path, "caption-only figure %s needs an explicit gap" % rid)

    def validate_status_and_contract(self):
        status = self.result.get("status")
        if status not in STATUSES:
            self.error("E_STATUS", "status", "status must be success, partial, or input_error")
        self.string(self.result.get("status_reason"), "status_reason", "E_STATUS_REASON")
        errors = self.result.get("input_errors")
        if not isinstance(errors, list):
            self.error("E_ARRAY", "input_errors", "expected an array")
            errors = []
        for index, item in enumerate(errors):
            if not isinstance(item, dict) or not item.get("code") or not item.get("message"):
                self.error("E_INPUT_ERROR", "input_errors[%d]" % index, "input error requires code and message")
        if status == "input_error" and not errors:
            self.error("E_INPUT_ERROR_REQUIRED", "input_errors", "input_error status requires explicit errors")
        if status in {"success", "partial"} and errors:
            self.error("E_INPUT_ERROR_STATUS", "input_errors", "success/partial cannot carry input_errors")

        if not isinstance(self.case, dict):
            self.error("E_CASE", "case", "original case must be an object")
        else:
            if self.result.get("case_id") != self.case.get("case_id"):
                self.error("E_CASE_ID", "case_id", "result case_id must exactly match original case_id")
            if self.result.get("output_contract") != self.case.get("output_contract"):
                self.error("E_OUTPUT_CONTRACT", "output_contract", "must preserve the original output_contract exactly")
            for field in output_contract_fields(self.case.get("output_contract")):
                if field not in self.result:
                    self.error("E_CONTRACT_FIELD_MISSING", field, "original output_contract field is absent")
                elif status == "success" and self.result[field] is None:
                    self.error("E_CONTRACT_FIELD_PENDING", field, "success cannot leave output_contract field null")

        pending = self.result.get("pending_work") if isinstance(self.result.get("pending_work"), list) else []
        blocking_gaps = [gap for gap in self.gaps.values() if gap.get("blocks_success")]
        unresolved = [item for item in self.conflicts.values() if item.get("resolution") == "unresolved"]
        pending_dispositions = [item for item in self.dispositions.values() if item.get("disposition") == "pending"]
        if status == "success":
            if pending:
                self.error("E_SUCCESS_PENDING", "pending_work", "final success is forbidden while required work is pending")
            if blocking_gaps:
                self.error("E_SUCCESS_BLOCKED", "gaps", "final success is forbidden with blocking gaps")
            if unresolved:
                self.error("E_SUCCESS_CONFLICT", "conflicts", "final success is forbidden with unresolved conflicts")
            if pending_dispositions:
                self.error("E_SUCCESS_DISPOSITION", "element_dispositions", "final success is forbidden with pending dispositions")
            for rid, item in self.dispositions.items():
                if item.get("disposition") in {"unreadable", "conflicting"}:
                    self.error("E_SUCCESS_DISPOSITION", "element_dispositions[%s]" % rid, "unreadable/conflicting required work cannot be final success")
                if item.get("disposition") == "missing_material":
                    related = [gap for gap in self.gaps.values() if rid in self.array(gap.get("related_requirement_ids"))]
                    if not related or any(gap.get("blocks_success") for gap in related):
                        self.error("E_SUCCESS_MISSING", "element_dispositions[%s]" % rid, "missing material blocks success unless an explicit nonblocking gap marks it outside supplied scope")
            if not self.observations:
                self.error("E_SUCCESS_OBSERVATIONS", "observations", "success requires at least one evidence-bound observation")
            if not self.claims:
                self.error("E_SUCCESS_CLAIMS", "claims", "success requires at least one evidence-bound claim")
        if status == "partial":
            incomplete_fields = [field for field in output_contract_fields(self.case.get("output_contract")) if self.result.get(field) is None] if isinstance(self.case, dict) else []
            if not (pending or blocking_gaps or unresolved or pending_dispositions or incomplete_fields):
                self.error("E_PARTIAL_REASON", "status", "partial status needs pending work, blocking gap, conflict, pending disposition, or incomplete contract field")

    def validate_change_records(self):
        records = self.result.get("change_records")
        if not isinstance(records, list) or not records:
            self.error("E_CHANGE_RECORDS", "change_records", "at least one change record is required")
            return
        ids = set()
        sequences = []
        for index, item in enumerate(records):
            path = "change_records[%d]" % index
            if not isinstance(item, dict):
                self.error("E_OBJECT", path, "change record must be an object")
                continue
            rid = item.get("record_id")
            if self.string(rid, path + ".record_id", "E_ID"):
                if rid in ids:
                    self.error("E_DUPLICATE_ID", path + ".record_id", "duplicate change record ID")
                ids.add(rid)
            sequence = item.get("sequence")
            if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 1:
                self.error("E_CHANGE_SEQUENCE", path + ".sequence", "sequence must be a positive integer")
            else:
                sequences.append(sequence)
            self.string(item.get("action"), path + ".action", "E_CHANGE_RECORDS")
            self.string(item.get("details"), path + ".details", "E_CHANGE_RECORDS")
        if sequences != sorted(sequences) or len(set(sequences)) != len(sequences):
            self.error("E_CHANGE_SEQUENCE", "change_records", "sequences must be unique and nondecreasing in ledger order")

    def run(self):
        if not isinstance(self.result, dict):
            self.error("E_RESULT_OBJECT", "result", "result must be a JSON object")
            return self.issues
        required = {
            "schema_version", "case_id", "status", "status_reason", "output_contract",
            "required_elements", "element_dispositions", "sources", "observations", "claims",
            "uncertainties", "conflicts", "gaps", "pending_work", "input_errors", "change_records",
        }
        for key in sorted(required - set(self.result)):
            self.error("E_REQUIRED_FIELD", key, "required top-level field is missing")
        if self.result.get("schema_version") != SCHEMA_VERSION:
            self.error("E_SCHEMA_VERSION", "schema_version", "expected %s" % SCHEMA_VERSION)
        self.validate_sources()
        self.validate_uncertainties()
        self.validate_requirements()
        self.validate_observations()
        self.validate_claims()
        self.validate_conflicts()
        self.validate_gaps_and_pending()
        self.validate_status_and_contract()
        self.validate_change_records()
        return self.issues


def validate_result(result, case, material_root=None):
    return Validator(result, case, material_root).run()


def _md(value):
    return str(value).replace("|", "\\|").replace("\n", " ")


def _value_text(value):
    if not isinstance(value, dict):
        return "—"
    if value.get("kind") == "number":
        if value.get("unit") == "1":
            return "%s (dimensionless)" % value.get("value")
        return "%s %s" % (value.get("value"), value.get("unit"))
    if value.get("kind") == "text":
        return value.get("text", "")
    if value.get("kind") == "boolean":
        return str(value.get("value")).lower()
    return "not determinable"


def render_audit(result, issues=None):
    lines = [
        "# Chart-evidence audit",
        "",
        "**SYNTHETIC example**" if str(result.get("case_id", "")).startswith("synthetic-") else "**Runtime result**",
        "",
        "- Case ID: `%s`" % result.get("case_id"),
        "- Status: **%s** — %s" % (result.get("status"), result.get("status_reason")),
        "- Structural gate: **%s**" % ("PASS" if not issues else "FAIL"),
        "- Scientific correctness: **not proved by this gate**; source inspection and scientific review remain necessary.",
        "",
        "## Source registry",
        "",
        "| Source | Kind | Path | SHA-256 | Locator |",
        "|---|---|---|---|---|",
    ]
    for source in result.get("sources", []):
        locator = source.get("figure_id") or source.get("table_id") or "—"
        lines.append("| %s | %s | %s | `%s` | %s |" % tuple(_md(item) for item in (source.get("source_id"), source.get("kind"), source.get("path"), source.get("sha256"), locator)))
    lines.extend(["", "## Required-element dispositions", "", "| Requirement | Element | Figure / panel / table | Disposition | Details |", "|---|---|---|---|---|"])
    requirements = {item.get("requirement_id"): item for item in result.get("required_elements", [])}
    for item in result.get("element_dispositions", []):
        req = requirements.get(item.get("requirement_id"), {})
        scope = " / ".join(str(req.get(key)) for key in ("figure_id", "panel_id", "table_id") if req.get(key)) or "—"
        lines.append("| %s | %s | %s | %s | %s |" % tuple(_md(value) for value in (item.get("requirement_id"), req.get("element_type"), scope, item.get("disposition"), item.get("details"))))
    lines.extend(["", "## Observation ledger", "", "| Observation | Reading | Subject | Value | Sources / locators | Uncertainties |", "|---|---|---|---|---|---|"])
    for obs in result.get("observations", []):
        subject = obs.get("subject", {})
        subject_text = " / ".join(str(subject.get(key)) for key in ("figure_id", "panel_id", "series_id") if subject.get(key)) or "—"
        locators = "; ".join(json_text(locator).strip().replace("\n", " ") for locator in obs.get("locators", []))
        lines.append("| %s | %s | %s | %s | %s | %s |" % tuple(_md(value) for value in (obs.get("observation_id"), obs.get("reading"), subject_text, _value_text(obs.get("value")), locators, ", ".join(obs.get("uncertainty_ids", [])) or "—")))
    lines.extend(["", "## Claim ledger", "", "| Claim | Strength | Statement | Supporting observations | Uncertainties |", "|---|---|---|---|---|"])
    for claim in result.get("claims", []):
        lines.append("| %s | %s | %s | %s | %s |" % tuple(_md(value) for value in (claim.get("claim_id"), claim.get("strength"), claim.get("statement"), ", ".join(claim.get("observation_ids", [])), ", ".join(claim.get("uncertainty_ids", [])) or "—")))
    lines.extend(["", "## Uncertainties", ""])
    if result.get("uncertainties"):
        for item in result["uncertainties"]:
            lines.append("- **%s**: %s" % (item.get("uncertainty_id"), item.get("description")))
    else:
        lines.append("- None recorded.")
    lines.extend(["", "## Conflicts and gaps", ""])
    for item in result.get("conflicts", []):
        lines.append("- Conflict **%s** (%s): %s" % (item.get("conflict_id"), item.get("resolution"), item.get("description")))
    for item in result.get("gaps", []):
        lines.append("- Gap **%s** (%s, blocks_success=%s): %s" % (item.get("gap_id"), item.get("kind"), str(item.get("blocks_success")).lower(), item.get("description")))
    if not result.get("conflicts") and not result.get("gaps"):
        lines.append("- None recorded.")
    lines.extend(["", "## Pending work and input errors", ""])
    for item in result.get("pending_work", []):
        lines.append("- Pending **%s**: %s" % (item.get("task_id"), item.get("description")))
    for item in result.get("input_errors", []):
        lines.append("- Input error **%s**: %s" % (item.get("code"), item.get("message")))
    if not result.get("pending_work") and not result.get("input_errors"):
        lines.append("- None.")
    lines.extend(["", "## Change records", ""])
    for item in result.get("change_records", []):
        lines.append("- `%s` / sequence %s / **%s**: %s" % (item.get("record_id"), item.get("sequence"), item.get("action"), item.get("details")))
    if issues:
        lines.extend(["", "## Validation failures", ""])
        for issue in issues:
            lines.append("- `%s` at `%s`: %s" % (issue["code"], issue["path"], issue["message"]))
    lines.extend(["", "## Review boundary", "", "This audit verifies structure, identifiers, declared provenance, scope dispositions, and representable consistency rules. It does not verify that a reader transcribed a figure correctly, chose the right scientific interpretation, or performed valid statistics.", ""])
    return "\n".join(lines)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--result", required=True)
    parser.add_argument("--case", required=True)
    parser.add_argument("--material-root", help="Verify registered files/hashes and exact caption/simple CSV/TSV content")
    parser.add_argument("--finalize", action="store_true", help="Write result.json and audit.md only after validation passes")
    parser.add_argument("--output-dir", help="Finalization destination; required with --finalize")
    parser.add_argument("--audit", help="Audit destination (default: OUTPUT_DIR/audit.md when finalizing)")
    return parser.parse_args()


def main():
    args = parse_args()
    if args.finalize and not args.output_dir:
        print("--finalize requires --output-dir", file=sys.stderr)
        return 2
    try:
        result = load_json(args.result)
        case = load_json(args.case)
    except JsonInputError as exc:
        print("INVALID\nE_STRICT_JSON input: %s" % exc)
        return 1
    issues = validate_result(result, case, args.material_root)
    if issues:
        print("INVALID")
        for issue in issues:
            print("%s %s: %s" % (issue["code"], issue["path"], issue["message"]))
        return 1
    print("VALID case_id=%s status=%s sources=%d requirements=%d observations=%d claims=%d" % (
        result["case_id"], result["status"], len(result["sources"]), len(result["required_elements"]), len(result["observations"]), len(result["claims"])))
    if args.finalize:
        destination = Path(args.output_dir) / "result.json"
        write_json(destination, result)
        # Read-back ensures the finalized artifact is strict JSON and identical in content.
        if load_json(destination) != result:
            print("FINALIZE_READBACK_FAILED", file=sys.stderr)
            return 2
        print("FINALIZED %s" % destination)
    audit_path = args.audit
    if audit_path or args.finalize:
        path = Path(audit_path) if audit_path else Path(args.output_dir) / "audit.md"
        atomic_write_text(path, render_audit(result))
        if path.read_text(encoding="utf-8") != render_audit(result):
            print("AUDIT_READBACK_FAILED", file=sys.stderr)
            return 2
        print("AUDIT %s" % path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

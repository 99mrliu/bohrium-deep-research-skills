#!/usr/bin/env python3
"""Build a temporary synthetic DOCX, run extract/apply/audit, and test failure."""

import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

SKILL_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_DIR = SKILL_ROOT / "examples" / "synthetic"
OUTPUT_DIR = EXAMPLE_DIR / "output"
CLI = SKILL_ROOT / "scripts" / "docx_rewriter.py"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = "{%s}" % W_NS


def write_json(path, value):
    with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def read_json(path):
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def zip_info(name):
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o600 << 16
    return info


def make_document_xml(paragraphs):
    root = ET.Element(W + "document")
    body = ET.SubElement(root, W + "body")
    for record in paragraphs:
        paragraph = ET.SubElement(body, W + "p")
        for run_record in record["runs"]:
            run = ET.SubElement(paragraph, W + "r")
            if run_record.get("yellow", False):
                properties = ET.SubElement(run, W + "rPr")
                highlight = ET.SubElement(properties, W + "highlight")
                highlight.set(W + "val", "yellow")
            text = ET.SubElement(run, W + "t")
            text.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            text.text = run_record["text"]
    section = ET.SubElement(body, W + "sectPr")
    page_size = ET.SubElement(section, W + "pgSz")
    page_size.set(W + "w", "12240")
    page_size.set(W + "h", "15840")
    ET.register_namespace("w", W_NS)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def make_docx(path, paragraphs):
    content_types = b"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>"""
    relationships = b"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>"""
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(zip_info("[Content_Types].xml"), content_types)
        archive.writestr(zip_info("_rels/.rels"), relationships)
        archive.writestr(zip_info("word/document.xml"), make_document_xml(paragraphs))


def portable_command(arguments, temp_root):
    replacements = {
        str(CLI): "scripts/docx_rewriter.py",
        str(temp_root): "<temporary-directory>",
        str(SKILL_ROOT): ".",
        sys.executable: "python3",
    }
    rendered = []
    for argument in arguments:
        value = str(argument)
        for source, target in replacements.items():
            value = value.replace(source, target)
        rendered.append(value)
    return rendered


def run_command(arguments, temp_root, records, label, expected_code):
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run(
        [sys.executable] + [str(item) for item in arguments],
        cwd=SKILL_ROOT,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    records.append(
        {
            "label": label,
            "command": portable_command([sys.executable] + list(arguments), temp_root),
            "exit_code": completed.returncode,
            "expected_exit_code": expected_code,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
        }
    )
    if completed.returncode != expected_code:
        raise RuntimeError(
            "%s returned %d (expected %d): %s"
            % (label, completed.returncode, expected_code, completed.stderr)
        )
    return completed


def assert_success_audit(audit):
    if audit["status"] != "success":
        raise RuntimeError("synthetic audit did not succeed")
    required = {
        "target_set_exact",
        "paragraph_count_unchanged",
        "all_non_target_paragraphs_canonical_xml_unchanged",
        "package_entry_list_unchanged",
        "all_entries_except_document_xml_bytes_unchanged",
        "all_target_replacements_readback_match",
    }
    failed = [name for name in required if audit["checks"].get(name) is not True]
    if failed:
        raise RuntimeError("failed audit checks: %s" % failed)


def main():
    case = read_json(EXAMPLE_DIR / "case.json")
    draft = read_json(EXAMPLE_DIR / "draft_result.json")
    if "合成示例" not in case.get("notice", "") or "合成示例" not in json.dumps(draft, ensure_ascii=False):
        raise RuntimeError("input material and draft must both be labelled 合成示例")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    command_records = []
    run_record = {
        "schema_version": "1.0",
        "notice": "合成示例运行记录；未使用真实患者、论文或临床数据。",
        "case_id": case["case_id"],
        "status": "partial",
        "commands": command_records,
        "checks": {},
        "limitations": [
            "仅覆盖简单主文档段落、多 run、编号未高亮和高亮未编号的非目标段。",
            "未用真实 Word 样本验证复杂域、文本框、修订、内容控件或锁定段。",
            "确定性 XML 审计不等于语义保真，替换稿仍须人工核对。",
        ],
        "reproducibility": {
            "python": "Python 3 standard library only",
            "bytecode": "PYTHONDONTWRITEBYTECODE=1",
            "docx_zip_timestamp": "1980-01-01T00:00:00",
            "temporary_docx_retained": False,
        },
    }
    try:
        with tempfile.TemporaryDirectory(prefix="render-first-rewrite-") as temporary:
            temp_root = Path(temporary)
            input_docx = temp_root / "synthetic_input.docx"
            extraction_json = temp_root / "extraction.json"
            success_dir = temp_root / "success"
            make_docx(input_docx, case["document_paragraphs"])
            input_sha = hashlib.sha256(input_docx.read_bytes()).hexdigest()
            if draft["evidence"].get("input_sha256") not in {None, input_sha}:
                raise RuntimeError("static draft input hash is stale; regenerate the synthetic example")

            run_command(
                [CLI, "extract", "--input-docx", input_docx, "--output", extraction_json],
                temp_root,
                command_records,
                "extract three yellow numbered targets",
                0,
            )
            extraction = read_json(extraction_json)
            target_ids = [target["target_id"] for target in extraction["targets"]]
            if target_ids != ["E01", "E02", "E03"]:
                raise RuntimeError("unexpected extracted targets: %s" % target_ids)
            if extraction["paragraph_count"] != len(case["document_paragraphs"]):
                raise RuntimeError("paragraph count mismatch")
            for target in extraction["targets"]:
                if not target["original_text"] or not target["highlighted_text"]:
                    raise RuntimeError("target original/highlighted text was not recorded")

            run_command(
                [
                    CLI,
                    "apply",
                    "--input-docx",
                    input_docx,
                    "--draft-result",
                    EXAMPLE_DIR / "draft_result.json",
                    "--output-dir",
                    success_dir,
                ],
                temp_root,
                command_records,
                "apply complete synthetic draft",
                0,
            )
            result = read_json(success_dir / "result.json")
            audit = read_json(success_dir / "roundtrip_audit.json")
            if set(result) != {"case_id", "result", "evidence", "status", "uncertainties"}:
                raise RuntimeError("result outer fields are not exact")
            if result["status"] != "success" or result["case_id"] != case["case_id"]:
                raise RuntimeError("unexpected success result status/case_id")
            if len(result["result"]["rewrites"]) != 3:
                raise RuntimeError("result does not contain three rewrites")
            if result["evidence"]["input_sha256"] != input_sha:
                raise RuntimeError("input SHA256 missing or wrong")
            assert_success_audit(audit)
            if len(audit["non_target_paragraphs"]) != len(case["document_paragraphs"]) - 3:
                raise RuntimeError("not every non-target paragraph was audited")

            independent_audit = temp_root / "independent_audit.json"
            run_command(
                [
                    CLI,
                    "audit",
                    "--input-docx",
                    input_docx,
                    "--revised-docx",
                    success_dir / "revised.docx",
                    "--draft-result",
                    EXAMPLE_DIR / "draft_result.json",
                    "--output",
                    independent_audit,
                ],
                temp_root,
                command_records,
                "independent roundtrip audit",
                0,
            )
            independently_audited = read_json(independent_audit)
            assert_success_audit(independently_audited)
            if independently_audited != audit:
                raise RuntimeError("apply audit and independent audit differ")

            missing_draft = copy.deepcopy(draft)
            missing_draft["result"]["rewrites"] = [
                item for item in missing_draft["result"]["rewrites"] if item["target_id"] != "E02"
            ]
            missing_path = temp_root / "missing_E02_result.json"
            write_json(missing_path, missing_draft)
            failure_dir = temp_root / "failure"
            run_command(
                [
                    CLI,
                    "apply",
                    "--input-docx",
                    input_docx,
                    "--draft-result",
                    missing_path,
                    "--output-dir",
                    failure_dir,
                ],
                temp_root,
                command_records,
                "meaningful failure: missing E02 must be partial and nonzero",
                2,
            )
            failed_result = read_json(failure_dir / "result.json")
            failed_audit = read_json(failure_dir / "roundtrip_audit.json")
            if failed_result["status"] != "partial" or failed_audit["status"] != "partial":
                raise RuntimeError("failure test did not write partial outputs")
            if "E02" not in " ".join(failed_result["evidence"].get("processing_errors", [])):
                raise RuntimeError("failure test did not identify missing E02")
            if (failure_dir / "revised.docx").exists():
                raise RuntimeError("target mismatch must not produce revised.docx")

            shutil.copyfile(success_dir / "result.json", OUTPUT_DIR / "result.json")
            shutil.copyfile(independent_audit, OUTPUT_DIR / "roundtrip_audit.json")
            shutil.copyfile(EXAMPLE_DIR / "case.json", OUTPUT_DIR / "case.json")
            run_record["checks"] = {
                "extracted_target_ids": target_ids,
                "paragraph_count": extraction["paragraph_count"],
                "non_target_paragraphs_audited": len(audit["non_target_paragraphs"]),
                "all_success_audit_checks_true": True,
                "independent_audit_identical": True,
                "missing_E02_exit_nonzero": True,
                "missing_E02_wrote_partial": True,
                "missing_E02_produced_no_revised_docx": True,
                "input_sha256": input_sha,
                "revised_sha256": audit["revised_sha256"],
            }
            run_record["status"] = "success"
            write_json(OUTPUT_DIR / "run_record.json", run_record)
        retained = sorted(path.name for path in OUTPUT_DIR.iterdir())
        expected = ["case.json", "result.json", "roundtrip_audit.json", "run_record.json"]
        if retained != expected:
            raise RuntimeError("unexpected retained synthetic outputs: %s" % retained)
        if list(OUTPUT_DIR.glob("*.docx")):
            raise RuntimeError("DOCX must not remain in examples/synthetic/output")
        return 0
    except Exception as exc:
        run_record["status"] = "partial"
        run_record["failure"] = str(exc)
        write_json(OUTPUT_DIR / "run_record.json", run_record)
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

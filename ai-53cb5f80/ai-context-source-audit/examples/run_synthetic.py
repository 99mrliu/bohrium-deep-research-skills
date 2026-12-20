#!/usr/bin/env python3
"""Run the labeled synthetic end-to-end example without external packages.

The script never infers verdicts: it assembles the explicit synthetic-decisions
file. A small DOCX is created in a temporary directory inside examples/ and is
removed on exit. Only UTF-8 JSON/stdout records are retained.
"""

import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

EXAMPLES_DIR = Path(__file__).resolve().parent
BUNDLE_DIR = EXAMPLES_DIR.parent
SCRIPTS_DIR = BUNDLE_DIR / "scripts"
SOURCE_PATH = EXAMPLES_DIR / "synthetic-source.json"
DECISIONS_PATH = EXAMPLES_DIR / "synthetic-decisions.json"
OUTPUT_DIR = EXAMPLES_DIR / "synthetic-output"
LABEL = "SYNTHETIC｜合成示例，非 P01，不用于估计分数"


def load_json(path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, value):
    resolved = path.resolve()
    if EXAMPLES_DIR.resolve() not in resolved.parents:
        raise ValueError("synthetic runner refuses to write outside examples/: %s" % path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run_xml(text, color=None):
    if not text:
        return ""
    properties = ""
    if color:
        properties = '<w:rPr><w:highlight w:val="%s"/></w:rPr>' % color
    return '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (
        properties, escape(text)
    )


def paragraph_xml(text, highlight=None, color="yellow"):
    if highlight is None:
        return "<w:p>%s</w:p>" % run_xml(text)
    if text.count(highlight) != 1:
        raise ValueError("synthetic highlight must occur exactly once in its paragraph")
    before, after = text.split(highlight)
    return "<w:p>%s%s%s</w:p>" % (
        run_xml(before), run_xml(highlight, color), run_xml(after)
    )


def build_docx(path, source):
    candidates = {
        item["candidate_id"]: item["original_text"] for item in source["candidates"]
    }
    body = []
    for paragraph in source["document"]["paragraphs"]:
        candidate_id = paragraph.get("highlight_candidate_id")
        quote = candidates.get(candidate_id) if candidate_id else None
        body.append(paragraph_xml(paragraph["text"], quote, "yellow"))
    note = source["document"]["table_note"]
    other = source["document"]["table_other_highlight"]
    body.append(
        "<w:tbl><w:tr><w:tc>%s</w:tc></w:tr></w:tbl>"
        % paragraph_xml(note, other, "cyan")
    )
    document = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>%s<w:sectPr/></w:body>
</w:document>
""" % "".join(body)
    content_types = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>
"""
    relationships = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>
"""
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", relationships)
        archive.writestr("word/document.xml", document)


def invoke(command, steps):
    completed = subprocess.run(
        command,
        cwd=str(BUNDLE_DIR),
        text=True,
        capture_output=True,
        env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
        check=False,
    )
    steps.append({
        "command": command,
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    })
    if completed.returncode != 0:
        raise RuntimeError(
            "command failed with exit %d: %s\n%s" % (
                completed.returncode, " ".join(command), completed.stderr or completed.stdout
            )
        )
    return completed


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    source = load_json(SOURCE_PATH)
    decisions = load_json(DECISIONS_PATH)
    if source.get("synthetic_label") != LABEL or decisions.get("synthetic_label") != LABEL:
        raise ValueError("both source and decisions must carry the exact SYNTHETIC label")
    steps = []
    temporary_docx = None
    metadata = {
        "synthetic_label": LABEL,
        "status": "部分完成：合成端到端运行尚未结束",
        "semantic_decisions_source": "examples/synthetic-decisions.json（显式人工预置；脚本不自动语义判定）",
        "python_version": sys.version,
        "dependencies": "Python 3 standard library only",
        "network_used": False,
        "randomness": "仅临时目录名由 tempfile 生成；抽取、组装和校验无语义随机性",
        "source_sha256": sha256_file(SOURCE_PATH),
        "decisions_sha256": sha256_file(DECISIONS_PATH),
        "script_sha256": {
            "docx_anchor_map.py": sha256_file(SCRIPTS_DIR / "docx_anchor_map.py"),
            "contract_guard.py": sha256_file(SCRIPTS_DIR / "contract_guard.py"),
            "run_synthetic.py": sha256_file(Path(__file__).resolve()),
        },
        "steps": steps,
    }
    try:
        with tempfile.TemporaryDirectory(prefix=".synthetic-tmp-", dir=str(EXAMPLES_DIR)) as temp_dir:
            temporary_docx = Path(temp_dir) / "synthetic.docx"
            build_docx(temporary_docx, source)
            scaffold_path = OUTPUT_DIR / "scaffold.json"
            anchor_map_path = OUTPUT_DIR / "anchor-map.json"
            result_path = OUTPUT_DIR / "result.json"
            validation_path = OUTPUT_DIR / "validation.json"

            invoke([
                sys.executable, str(SCRIPTS_DIR / "contract_guard.py"), "scaffold",
                "--case", str(SOURCE_PATH), "--output", str(scaffold_path),
            ], steps)
            invoke([
                sys.executable, str(SCRIPTS_DIR / "docx_anchor_map.py"),
                "--docx", str(temporary_docx), "--case", str(SOURCE_PATH),
                "--context-size", "1", "--output", str(anchor_map_path),
            ], steps)

            anchor_map = load_json(anchor_map_path)
            if anchor_map["status"] != "complete" or anchor_map["unmatched_candidate_ids"]:
                raise RuntimeError("synthetic anchor map is not complete: %s" % anchor_map["extraction_warnings"])
            result = load_json(scaffold_path)
            result["result"]["judgments"] = copy.deepcopy(decisions["judgments"])
            result["evidence"].update({
                "source_type": "SYNTHETIC temporary DOCX generated from synthetic-source.json",
                "note": "合成最终运行：已读取临时 DOCX，并按显式 decisions 组装；脚本未自动作语义裁决。",
                "docx_sha256": anchor_map["inputs"]["docx_sha256"],
                "anchor_map": "examples/synthetic-output/anchor-map.json",
                "anchor_coverage": "三项候选均唯一精确绑定；候选黄色高亮，非候选表格文本含青色高亮",
                "decisions_source": "examples/synthetic-decisions.json",
            })
            result["status"] = decisions["status"]
            result["uncertainties"] = copy.deepcopy(decisions["uncertainties"])
            if not str(result.get("synthetic_label", "")).startswith("SYNTHETIC"):
                raise RuntimeError("result lost its visible SYNTHETIC label")
            write_json(result_path, result)

            invoke([
                sys.executable, str(SCRIPTS_DIR / "contract_guard.py"), "validate",
                "--case", str(SOURCE_PATH), "--result", str(result_path),
                "--anchor-map", str(anchor_map_path), "--report", str(validation_path),
            ], steps)
            validation = load_json(validation_path)
            if not validation["valid"]:
                raise RuntimeError("synthetic validation did not pass")

            yellow = sum(
                1 for p in anchor_map["paragraphs"] for h in p["highlights"]
                if h["category"] == "yellow"
            )
            other = sum(
                1 for p in anchor_map["paragraphs"] for h in p["highlights"]
                if h["category"] == "other"
            )
            metadata.update({
                "status": "成功：合成端到端运行与合同/逐字锚点校验通过；不用于估计分数",
                "generated_docx_sha256": anchor_map["inputs"]["docx_sha256"],
                "validation_valid": validation["valid"],
                "checks": {
                    "candidate_count": validation["summary"]["expected_count"],
                    "unique_exact_candidate_matches": anchor_map["summary"]["matched_count"],
                    "paragraph_count_including_table": anchor_map["summary"]["paragraph_count"],
                    "table_count": anchor_map["summary"]["table_count"],
                    "yellow_highlight_run_count": yellow,
                    "other_highlight_run_count": other,
                    "extra_required_fields_preserved": all(
                        field in result for field in ("synthetic_label", "review_scope", "run_mode")
                    ),
                },
                "result_path": "examples/synthetic-output/result.json",
                "validation_path": "examples/synthetic-output/validation.json",
            })
    except Exception as exc:
        metadata["status"] = "失败：%s" % exc
        metadata["failure"] = str(exc)
        result_path = OUTPUT_DIR / "result.json"
        if result_path.exists():
            try:
                failed_result = load_json(result_path)
                failed_result["status"] = "失败：合成运行或校验未通过；详见 run-metadata.json"
                failed_result.setdefault("uncertainties", []).append(str(exc))
                write_json(result_path, failed_result)
            except Exception as nested:
                metadata["result_failure_update_error"] = str(nested)
    metadata["temporary_docx_created"] = temporary_docx is not None
    metadata["temporary_docx_removed_after_run"] = (
        temporary_docx is not None and not temporary_docx.exists()
    )
    metadata["generated_docx_retained_in_bundle"] = False
    write_json(OUTPUT_DIR / "run-metadata.json", metadata)
    print(LABEL)
    print(metadata["status"])
    print("outputs: %s" % OUTPUT_DIR)
    return 0 if metadata["status"].startswith("成功") else 1


if __name__ == "__main__":
    sys.exit(main())

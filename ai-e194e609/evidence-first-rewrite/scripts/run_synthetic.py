#!/usr/bin/env python3
"""Build a labeled synthetic DOCX, extract targets, and run the real auditor."""
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "synthetic"
OUTPUT = EXAMPLE / "output"


def run(command):
    return subprocess.run(command, cwd=ROOT, text=True, capture_output=True, check=False)


def add_text(archive, name, content):
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    archive.writestr(info, content.encode("utf-8"))


def make_docx(path, originals):
    paragraphs = []
    editorial_goals = [
        "删除空泛评价，保留方案与未开展状态。",
        "Remove empty evaluation; preserve the exception and interpretation strength.",
        "压缩重复，保留构造示例与外推边界。",
    ]
    for index, original in enumerate(originals):
        paragraphs.append(
            f'<w:p><w:commentRangeStart w:id="{index}"/><w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(original)}</w:t></w:r><w:commentRangeEnd w:id="{index}"/>'
            f'<w:r><w:commentReference w:id="{index}"/></w:r></w:p>'
        )
        paragraphs.append('<w:p><w:r><w:t>只读上下文，不在编辑范围。</w:t></w:r></w:p>')
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body>' + ''.join(paragraphs) + '<w:sectPr/></w:body></w:document>'
    )
    comments = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:comments xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        + ''.join(
            f'<w:comment w:id="{index}" w:author="Synthetic editor" w:date="2026-01-01T00:00:00Z">'
            f'<w:p><w:r><w:t>{escape(goal)}</w:t></w:r></w:p></w:comment>'
            for index, goal in enumerate(editorial_goals)
        ) + '</w:comments>'
    )
    with zipfile.ZipFile(path, "w") as archive:
        add_text(archive, "[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/></Types>')
        add_text(archive, "_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        add_text(archive, "word/_rels/document.xml.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rIdComments" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" Target="comments.xml"/></Relationships>')
        add_text(archive, "word/document.xml", document)
        add_text(archive, "word/comments.xml", comments)


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with open(EXAMPLE / "case.json", encoding="utf-8") as handle:
        fixture = json.load(handle)
    originals = [item["original"] for item in fixture["targets"]]
    with tempfile.TemporaryDirectory(prefix="evidence-synthetic-") as temporary:
        temp = Path(temporary)
        docx = temp / "synthetic.docx"
        make_docx(docx, originals)
        (temp / "input.json").write_text(json.dumps(fixture, ensure_ascii=False), encoding="utf-8")
        intake_command = [
            sys.executable, "scripts/intake_docx.py", "--input-dir", str(temp),
            "--output", "examples/synthetic/output/case.json",
        ]
        intake = run(intake_command)
        if intake.returncode != 0:
            print(intake.stdout, intake.stderr, file=sys.stderr)
            return intake.returncode
        audit_command = [
            sys.executable, "scripts/audit_result.py",
            "--case", "examples/synthetic/output/case.json",
            "--draft", "examples/synthetic/draft_result.json",
            "--output", "examples/synthetic/output/result.json",
            "--report", "examples/synthetic/output/audit.json",
        ]
        audit_run = run(audit_command)
        if audit_run.returncode != 0:
            print(audit_run.stdout, audit_run.stderr, file=sys.stderr)
            return audit_run.returncode
        with open(EXAMPLE / "draft_result.json", encoding="utf-8") as handle:
            draft = json.load(handle)
        variant = json.loads(json.dumps(draft))
        variant["result"]["rewrites"][0]["replacement"] = variant["result"]["rewrites"][0]["replacement"].replace("(Li, 2024)", "(Li 2024)")
        variant["result"]["rewrites"][1]["replacement"] = variant["result"]["rewrites"][1]["replacement"].replace("18%", "18 %")
        (temp / "variant.json").write_text(json.dumps(variant, ensure_ascii=False), encoding="utf-8")
        variant_command = [
            sys.executable, "scripts/audit_result.py",
            "--case", "examples/synthetic/output/case.json", "--draft", str(temp / "variant.json"),
            "--output", str(temp / "variant_result.json"), "--report", str(temp / "variant_audit.json"),
        ]
        variant_run = run(variant_command)
        if variant_run.returncode != 0:
            print("equivalent citation/percent spacing variant was rejected", file=sys.stderr)
            return 2
        mismatch = json.loads(json.dumps(draft))
        mismatch["result"]["rewrites"][0]["original"] += " mismatch"
        (temp / "mismatch.json").write_text(json.dumps(mismatch, ensure_ascii=False), encoding="utf-8")
        mismatch_command = [
            sys.executable, "scripts/audit_result.py", "--case", "examples/synthetic/output/case.json",
            "--draft", str(temp / "mismatch.json"), "--output", str(temp / "mismatch_result.json"),
            "--report", str(temp / "mismatch_audit.json"),
        ]
        mismatch_run = run(mismatch_command)
        if mismatch_run.returncode != 2:
            print("mismatched original text was not rejected", file=sys.stderr)
            return 2
        c01_fixture = json.loads(json.dumps(fixture))
        c01_fixture["case_id"] = "C01"
        c01_fixture.pop("allow_unchanged", None)
        (temp / "input.json").write_text(json.dumps(c01_fixture, ensure_ascii=False), encoding="utf-8")
        c01_command = [
            sys.executable, "scripts/intake_docx.py", "--input-dir", str(temp),
            "--output", str(temp / "c01_case.json"),
        ]
        c01_run = run(c01_command)
        if c01_run.returncode != 0:
            print("C01 intake fixture failed", file=sys.stderr)
            return 2
        with open(temp / "c01_case.json", encoding="utf-8") as handle:
            c01_case = json.load(handle)
        if c01_case["allow_unchanged"] != ["E01"]:
            print("C01 E01 retention exception was not applied", file=sys.stderr)
            return 2
        broken = json.loads(json.dumps(draft))
        broken["result"]["rewrites"] = broken["result"]["rewrites"][:1]
        (temp / "broken.json").write_text(json.dumps(broken, ensure_ascii=False), encoding="utf-8")
        failure_command = [
            sys.executable, "scripts/audit_result.py",
            "--case", "examples/synthetic/output/case.json",
            "--draft", str(temp / "broken.json"),
            "--output", str(temp / "result.json"),
            "--report", str(temp / "audit.json"),
        ]
        failure = run(failure_command)
        if failure.returncode != 2:
            print("failure fixture did not return the expected exit code 2", file=sys.stderr)
            return 2
        with open(temp / "result.json", encoding="utf-8") as handle:
            failure_result = json.load(handle)
        if failure_result["status"] != "partial":
            print("failure fixture did not produce honest partial status", file=sys.stderr)
            return 2
    with open(OUTPUT / "case.json", encoding="utf-8") as handle:
        extracted = json.load(handle)
    with open(OUTPUT / "audit.json", encoding="utf-8") as handle:
        audit = json.load(handle)
    record = {
        "material_label": "合成示例；不是 P01，也不是固定案例输出",
        "entrypoint": "python3 scripts/run_synthetic.py",
        "python": sys.version.split()[0],
        "dependencies": "Python standard library only",
        "model": "not used by deterministic example; an agent-authored draft is frozen in draft_result.json",
        "random_settings": "not applicable; no stochastic computation",
        "commands": [
            {"argv": ["python3 scripts/intake_docx.py --input-dir <temporary directory containing synthetic.docx and input.json> --output examples/synthetic/output/case.json"], "exit_code": intake.returncode},
            {"argv": ["python3 scripts/audit_result.py --case examples/synthetic/output/case.json --draft examples/synthetic/draft_result.json --output examples/synthetic/output/result.json --report examples/synthetic/output/audit.json"], "exit_code": audit_run.returncode},
            {"argv": ["<same auditor>", "--draft <equivalent author-year punctuation and percent-spacing variant>"], "exit_code": variant_run.returncode},
            {"argv": ["<same auditor>", "--draft <temporary draft with mismatched E01 original>"], "exit_code": mismatch_run.returncode},
            {"argv": ["<same intake>", "--input-dir <temporary C01 input without allow_unchanged>"], "exit_code": c01_run.returncode},
            {"argv": ["<same auditor>", "--draft <temporary draft missing E02-E03>"], "exit_code": failure.returncode},
        ],
        "observed": {
            "docx_targets_extracted": len(extracted["targets"]),
            "editorial_comments_extracted": len(extracted["comments"]),
            "targets_with_mapped_editorial_comments": sum(1 for item in extracted["targets"] if item["editorial_comments"]),
            "case_id_from_input_json": extracted["case_id"],
            "read_only_context_paragraphs": sum(1 for item in extracted["paragraphs"] if not item["yellow_highlight"]),
            "success_findings": len(audit["findings"]),
            "success_targets": audit["target_count"]["actual"],
            "equivalent_surface_variant_exit_code": variant_run.returncode,
            "mismatched_original_exit_code": mismatch_run.returncode,
            "c01_allow_unchanged": c01_case["allow_unchanged"],
            "missing_target_status": failure_result["status"],
            "missing_target_exit_code": failure.returncode,
        },
        "public_material_status": "P01 was not used in this synthetic regression.",
        "limitations": [
            "The fixture tests DOCX intake, delivery, scope, numeric, citation, locked-string and checklist checks.",
            "It does not establish semantic fidelity or performance on complex real Word manuscripts.",
        ],
    }
    (OUTPUT / "run_record.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(record["observed"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

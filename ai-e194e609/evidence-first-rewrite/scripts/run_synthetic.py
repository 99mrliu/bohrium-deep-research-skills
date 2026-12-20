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
    for original in originals:
        paragraphs.append(
            '<w:p><w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(original)}</w:t></w:r></w:p>'
        )
        paragraphs.append('<w:p><w:r><w:t>只读上下文，不在编辑范围。</w:t></w:r></w:p>')
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body>' + ''.join(paragraphs) + '<w:sectPr/></w:body></w:document>'
    )
    with zipfile.ZipFile(path, "w") as archive:
        add_text(archive, "[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        add_text(archive, "_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        add_text(archive, "word/document.xml", document)


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with open(EXAMPLE / "case.json", encoding="utf-8") as handle:
        fixture = json.load(handle)
    originals = [item["original"] for item in fixture["targets"]]
    with tempfile.TemporaryDirectory(prefix="evidence-synthetic-") as temporary:
        temp = Path(temporary)
        docx = temp / "synthetic.docx"
        make_docx(docx, originals)
        intake_command = [
            sys.executable, "scripts/intake_docx.py", "--input", str(docx),
            "--case-id", fixture["case_id"], "--config", "examples/synthetic/case.json",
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
            broken = json.load(handle)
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
            {"argv": ["python3 scripts/intake_docx.py --input <temporary synthetic.docx> --case-id SYNTHETIC --config examples/synthetic/case.json --output examples/synthetic/output/case.json"], "exit_code": intake.returncode},
            {"argv": ["python3 scripts/audit_result.py --case examples/synthetic/output/case.json --draft examples/synthetic/draft_result.json --output examples/synthetic/output/result.json --report examples/synthetic/output/audit.json"], "exit_code": audit_run.returncode},
            {"argv": ["<same auditor>", "--draft <temporary draft missing E02-E03>"], "exit_code": failure.returncode},
        ],
        "observed": {
            "docx_targets_extracted": len(extracted["targets"]),
            "read_only_context_paragraphs": sum(1 for item in extracted["paragraphs"] if not item["yellow_highlight"]),
            "success_findings": len(audit["findings"]),
            "success_targets": audit["target_count"]["actual"],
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

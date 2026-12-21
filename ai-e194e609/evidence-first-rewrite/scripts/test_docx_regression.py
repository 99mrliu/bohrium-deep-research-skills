#!/usr/bin/env python3
"""Synthetic regression tests for DOCX target resolution and replacement audits."""
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
CHECKLIST = {
    "editor_goal": "checked", "facts": "checked", "research_status": "checked",
    "numbers_units": "checked", "comparisons": "checked", "citation_attribution": "checked",
    "evidence_relation": "checked", "claim_strength": "checked", "scope_conditions": "checked",
    "locked_text": "checked", "changes": "checked", "residual_risks": "checked", "status": "success",
}


def add_text(archive, name, content):
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    archive.writestr(info, content.encode("utf-8"))


def make_docx(path, paragraph_xml, comments=()):
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{W}"><w:body>{paragraph_xml}<w:sectPr/></w:body></w:document>'
    )
    comments_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:comments xmlns:w="{W}">'
        + "".join(
            f'<w:comment w:id="{cid}" w:author="Synthetic"><w:p><w:r><w:t>{escape(text)}</w:t></w:r></w:p></w:comment>'
            for cid, text in comments
        ) + "</w:comments>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        add_text(archive, "[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/></Types>')
        add_text(archive, "_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        add_text(archive, "word/document.xml", document)
        add_text(archive, "word/comments.xml", comments_xml)


def run_intake(docx, output):
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "intake_docx.py"), "--input", str(docx), "--case-id", "TEST", "--output", str(output)],
        text=True, capture_output=True, check=False,
    )


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def test_comment_carries_id(temp):
    docx = temp / "comment-id.docx"
    xml = '<w:p><w:commentRangeStart w:id="7"/><w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>该方案具有重要意义，拟开展验证。</w:t></w:r><w:commentRangeEnd w:id="7"/></w:p>'
    make_docx(docx, xml, [("7", "E07 删除空泛评价，保留拟验证状态。")])
    output = temp / "comment-id.json"
    result = run_intake(docx, output)
    assert result.returncode == 0, result.stderr
    case = load(output)
    assert [item["target_id"] for item in case["targets"]] == ["E07"], case
    assert case["targets"][0]["target_id_source"] == "editorial_comment", case


def test_end_only_comment_anchor(temp):
    docx = temp / "end-anchor.docx"
    xml = '<w:p><w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>E02 该结果非常重要，可能反映环境过滤。</w:t></w:r><w:commentRangeEnd w:id="9"/></w:p>'
    make_docx(docx, xml, [("9", "删除评价，保留解释力度。")])
    output = temp / "end-anchor.json"
    result = run_intake(docx, output)
    assert result.returncode == 0, result.stderr
    case = load(output)
    assert case["targets"][0]["editorial_comments"][0]["comment_id"] == "9", case


def test_multiple_ids_are_ambiguous(temp):
    docx = temp / "multiple-ids.docx"
    xml = '<w:p><w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>E01 与 E02 同时出现在这一段。</w:t></w:r></w:p>'
    make_docx(docx, xml)
    output = temp / "multiple-ids.json"
    result = run_intake(docx, output)
    case = load(output)
    assert result.returncode == 2, (result.returncode, case)
    assert not case["targets"], case
    assert any(item["type"] == "multiple_target_ids" for item in case["diagnostics"]), case


def test_split_run_id_control(temp):
    docx = temp / "split-runs.docx"
    xml = '<w:p><w:r><w:t>E</w:t></w:r><w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>01 拟验证该系统。</w:t></w:r></w:p>'
    make_docx(docx, xml)
    output = temp / "split-runs.json"
    result = run_intake(docx, output)
    assert result.returncode == 0, result.stderr
    case = load(output)
    assert case["targets"][0]["original"] == "E01 拟验证该系统。", case


def test_replacement_scope_and_readback(temp):
    docx = temp / "replacement.docx"
    target = '<w:p><w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>E01 该系统非常重要，拟开展验证。</w:t></w:r></w:p>'
    context = '<w:p><w:r><w:rPr><w:b/></w:rPr><w:t>只读上下文不得改变。</w:t></w:r></w:p>'
    make_docx(docx, target + context)
    case_path = temp / "replacement-case.json"
    result = run_intake(docx, case_path)
    assert result.returncode == 0, result.stderr
    draft = {
        "case_id": "TEST",
        "result": {"rewrites": [{"target_id": "E01", "replacement": "本研究拟验证该系统。", "fidelity_checklist": CHECKLIST}]},
        "evidence": [], "status": "success", "uncertainties": [],
    }
    draft_path = temp / "draft.json"
    draft_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    output = temp / "result.json"
    report = temp / "audit.json"
    audited = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "audit_result.py"), "--case", str(case_path), "--draft", str(draft_path), "--docx", str(docx), "--output", str(output), "--report", str(report)],
        text=True, capture_output=True, check=False,
    )
    assert audited.returncode == 0, (audited.stdout, audited.stderr)
    replacement = load(report)["replacement_audit"]
    assert replacement["all_target_replacements_readback_match"] is True, replacement
    assert replacement["all_non_target_paragraphs_canonical_xml_unchanged"] is True, replacement


def test_stale_docx_rejected(temp):
    original_docx = temp / "original.docx"
    stale_docx = temp / "stale.docx"
    first = '<w:p><w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>E01 拟验证该系统。</w:t></w:r></w:p>'
    second = '<w:p><w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>E01 已完成系统验证。</w:t></w:r></w:p>'
    make_docx(original_docx, first)
    make_docx(stale_docx, second)
    case_path = temp / "stale-case.json"
    assert run_intake(original_docx, case_path).returncode == 0
    draft = {
        "case_id": "TEST",
        "result": {"rewrites": [{"target_id": "E01", "replacement": "本研究拟验证该系统。", "fidelity_checklist": CHECKLIST}]},
        "evidence": [], "status": "success", "uncertainties": [],
    }
    draft_path = temp / "stale-draft.json"
    draft_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    output = temp / "stale-result.json"
    report = temp / "stale-audit.json"
    audited = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "audit_result.py"), "--case", str(case_path), "--draft", str(draft_path), "--docx", str(stale_docx), "--output", str(output), "--report", str(report)],
        text=True, capture_output=True, check=False,
    )
    assert audited.returncode == 2, (audited.stdout, audited.stderr)
    assert load(output)["status"] == "partial"
    assert load(report)["replacement_audit"]["status"] == "review_required"


TESTS = [
    test_comment_carries_id,
    test_end_only_comment_anchor,
    test_multiple_ids_are_ambiguous,
    test_split_run_id_control,
    test_replacement_scope_and_readback,
    test_stale_docx_rejected,
]


def main():
    records = []
    failures = 0
    for test in TESTS:
        with tempfile.TemporaryDirectory(prefix="docx-regression-") as temporary:
            try:
                test(Path(temporary))
                records.append({"test": test.__name__, "status": "pass"})
            except Exception as exc:
                failures += 1
                records.append({"test": test.__name__, "status": "fail", "reason": str(exc)[:1200]})
    print(json.dumps({"material_label": "合成回归", "tests": records, "failures": failures}, ensure_ascii=False, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

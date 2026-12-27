#!/usr/bin/env python3
"""Generate a self-contained, entirely SYNTHETIC heterogeneous demo library."""

import argparse
import json
import shutil
import sys
import zipfile
from pathlib import Path

MARKER = ".format-native-evidence-synthetic-demo"


def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_zip_text(archive, name, text):
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o600 << 16
    archive.writestr(info, text.encode("utf-8"))


def make_docx(path):
    content_types = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""
    relationships = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""
    document = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p><w:r><w:t>SYNTHETIC DOCX administrative note</w:t></w:r></w:p>
    <w:p><w:r><w:t>Release-B supersedes release-A in this synthetic fixture.</w:t></w:r></w:p>
    <w:tbl>
      <w:tr>
        <w:tc><w:p><w:r><w:t>SYNTHETIC table</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>alpha=17</w:t></w:r></w:p></w:tc>
      </w:tr>
    </w:tbl>
  </w:body>
</w:document>"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        write_zip_text(archive, "[Content_Types].xml", content_types)
        write_zip_text(archive, "_rels/.rels", relationships)
        write_zip_text(archive, "word/document.xml", document)


def make_xlsx(path):
    content_types = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
</Types>"""
    root_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""
    workbook = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets><sheet name="Synthetic" sheetId="1" r:id="rId1"/></sheets>
</workbook>"""
    workbook_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
</Relationships>"""
    sheet = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1">
      <c r="A1" t="inlineStr"><is><t>SYNTHETIC sheet</t></is></c>
      <c r="B1" t="inlineStr"><is><t>value</t></is></c>
    </row>
    <row r="2">
      <c r="A2" t="inlineStr"><is><t>alpha</t></is></c>
      <c r="B2"><v>17</v></c>
    </row>
  </sheetData>
</worksheet>"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        write_zip_text(archive, "[Content_Types].xml", content_types)
        write_zip_text(archive, "_rels/.rels", root_rels)
        write_zip_text(archive, "xl/workbook.xml", workbook)
        write_zip_text(archive, "xl/_rels/workbook.xml.rels", workbook_rels)
        write_zip_text(archive, "xl/worksheets/sheet1.xml", sheet)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Create the labeled SYNTHETIC native-evidence demo.")
    parser.add_argument("--root", required=True, help="dedicated demo output root")
    args = parser.parse_args(argv)
    root = Path(args.root).expanduser().absolute()
    if root == Path(root.anchor):
        parser.error("--root must not be a filesystem root")
    marker = root / MARKER
    try:
        if root.exists() and any(root.iterdir()):
            if not marker.is_file():
                parser.error("non-empty --root lacks the synthetic-demo safety marker")
            shutil.rmtree(root)
        root.mkdir(parents=True, exist_ok=True)
        write_text(root / MARKER, "SYNTHETIC fixture root; safe for make_fixture.py to recreate.\n")
        materials = root / "input" / "materials"
        write_text(
            root / "input" / "case.json",
            json.dumps(
                {
                    "case_id": "synthetic-80dd5ddc",
                    "label": "SYNTHETIC only; not an official case",
                    "output_contract": {
                        "summary": "SYNTHETIC concise answer summary",
                        "answers": "SYNTHETIC answers with citations",
                        "uncertainty": "SYNTHETIC limitations",
                    },
                    "metadata": {
                        "version_authority": "Follow the SYNTHETIC explicit administrative note, never mtime."
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
        )
        write_text(
            root / "input" / "task.md",
            "# SYNTHETIC task\n\nDemonstrate native evidence coordinates only; this is not a formal answer.\n",
        )
        write_text(
            materials / "notes.md",
            "# SYNTHETIC Administrative Notes\n\n"
            "The active release is release-B.\n\n"
            "# SYNTHETIC Results\n\nAlpha value is 17.\n",
        )
        write_text(
            materials / "readme.txt",
            "SYNTHETIC text note\nAll records in this fixture are fabricated for interface testing.\n"
            "当前版本：release-B；该中文短语仅用于测试检索召回。\n",
        )
        write_text(
            materials / "observations.csv",
            "note,value\nSYNTHETIC version note,release-B is the active demo release\n"
            "SYNTHETIC observation,alpha=17\n",
        )
        write_text(
            materials / "records.json",
            json.dumps(
                {
                    "label": "SYNTHETIC",
                    "administrative_note": "Use release-B for this synthetic case.",
                    "records": [{"name": "alpha", "value": 17}],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
        )
        write_text(
            materials / "events.jsonl",
            '{"label":"SYNTHETIC","event":"release-B activated"}\n'
            '{"label":"SYNTHETIC","event":"alpha observed","value":17}\n',
        )
        make_docx(materials / "memo.docx")
        make_xlsx(materials / "values.xlsx")
        write_text(
            materials / "unsupported.bin",
            "SYNTHETIC unsupported extension used to test honest skipping.\n",
        )
        write_text(
            materials / "old-copy.txt",
            "SYNTHETIC historical copy\nThe active release is release-A.\n",
        )
    except OSError as exc:
        print("make_fixture: fatal: " + str(exc), file=sys.stderr)
        return 2
    print("make_fixture: SYNTHETIC fixture created at " + str(root))
    return 0


if __name__ == "__main__":
    sys.exit(main())

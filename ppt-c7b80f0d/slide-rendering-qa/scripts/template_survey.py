#!/usr/bin/env python3
"""Survey actual PPTX layout geometry, theme fonts and renderer availability."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pptx
import pymupdf
from pptx import Presentation


def find_soffice():
    candidates = [os.environ.get("SOFFICE"), shutil.which("soffice"), shutil.which("libreoffice"),
                  "/Applications/LibreOffice.app/Contents/MacOS/soffice", "/usr/bin/soffice"]
    return next((p for p in candidates if p and Path(p).is_file()), None)


def part_hashes(path):
    if not path:
        return {}
    result = {}
    with zipfile.ZipFile(path) as archive:
        for name in sorted(archive.namelist()):
            if name.startswith(("ppt/theme/", "ppt/slideMasters/")) and name.endswith(".xml"):
                result[name] = hashlib.sha256(archive.read(name)).hexdigest()
    return result


def survey(template_path):
    template = Path(template_path) if template_path else None
    prs = Presentation(str(template)) if template else Presentation()
    report = {"template_path": str(template) if template else None,
              "slide_width_pt": prs.slide_width / 12700, "slide_height_pt": prs.slide_height / 12700,
              "layouts": [], "existing_slides": [], "template_part_sha256": part_hashes(template),
              "tools": {"python_pptx": pptx.__version__, "pymupdf": pymupdf.VersionBind}}
    for layout in prs.slide_layouts:
        entry = {"name": layout.name, "placeholders": []}
        for shape in layout.placeholders:
            kind = shape.placeholder_format.type
            entry["placeholders"].append({"idx": shape.placeholder_format.idx,
                "type": getattr(kind, "name", str(kind)), "name": shape.name,
                "x_pt": shape.left / 12700, "y_pt": shape.top / 12700,
                "width_pt": shape.width / 12700, "height_pt": shape.height / 12700})
        report["layouts"].append(entry)
    for index, slide in enumerate(prs.slides, 1):
        report["existing_slides"].append({"source_slide": index, "layout_name": slide.slide_layout.name,
            "title": slide.shapes.title.text if slide.shapes.title else ""})
    if template and template.is_file():
        with zipfile.ZipFile(template) as archive:
            theme_names = [n for n in archive.namelist() if n.startswith("ppt/theme/theme") and n.endswith(".xml")]
            fonts = {}
            if theme_names:
                root = ET.fromstring(archive.read(theme_names[0]))
                ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
                for level in ("majorFont", "minorFont"):
                    node = root.find(f".//a:{level}/a:latin", ns)
                    if node is not None:
                        fonts[level] = node.attrib.get("typeface")
            report["theme_fonts"] = fonts
    soffice = find_soffice()
    report["tools"]["soffice"] = soffice
    if soffice:
        proc = subprocess.run([soffice, "--version"], capture_output=True, text=True, timeout=20)
        report["tools"]["soffice_version"] = (proc.stdout or proc.stderr).strip()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    report = survey(args.template)
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"layouts": len(report["layouts"]), "existing_slides": len(report["existing_slides"]),
                      "soffice": report["tools"]["soffice"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""SYNTHETIC regressions for OCR routing, failures, and review integrity."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import fitz

HERE = Path(__file__).resolve().parent
SKILL = HERE.parents[1]


def run(cmd):
    return subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def make_native(path):
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((60, 70), "SYNTHETIC HEALTHY NATIVE PAGE", fontsize=16)
    page.insert_text((60, 110), "This native text layer has enough alphanumeric characters to remain healthy.", fontsize=11)
    page.insert_text((60, 135), "Automatic mode must preserve it without invoking OCR.", fontsize=11)
    doc.save(path, garbage=4, deflate=True, no_new_id=True, reproducible=True)
    doc.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", required=True)
    args = ap.parse_args()
    root = Path(args.work).resolve()
    root.mkdir(parents=True, exist_ok=True)
    checks = []

    def check(name, fn):
        try:
            checks.append({"name": name, "pass": True, "detail": fn()})
        except Exception as exc:
            checks.append({"name": name, "pass": False, "detail": str(exc)})

    def case_for(name, pdf):
        case_dir = root / name
        inp = case_dir / "input"
        inp.mkdir(parents=True, exist_ok=True)
        if pdf:
            (inp / "source.pdf").write_bytes(pdf.read_bytes())
        case = {"case_id": "SYNTHETIC-" + name, "synthetic": True,
                "output_contract": {"answer": {"type": "string"}, "evidence": {"type": "array"}}}
        case_path = case_dir / "case.json"
        case_path.write_text(json.dumps(case) + "\n", encoding="utf-8")
        return case_dir, case_path, inp

    def invoke(case_dir, case_path, inp, extra=None):
        return run([sys.executable, str(SKILL / "scripts/scan_ocr_guard.py"), "--case", str(case_path),
                    "--input-dir", str(inp), "--work", str(case_dir / "work"),
                    "--output", str(case_dir / "output"), "--ocr-backend", "tesseract"] + (extra or []))

    native_pdf = root / "native.pdf"
    make_native(native_pdf)
    case_dir, case_path, inp = case_for("healthy", native_pdf)

    def healthy_skips_ocr():
        proc = invoke(case_dir, case_path, inp)
        assert proc.returncode == 0, proc.stderr
        audit = json.loads((case_dir / "output/audit.json").read_text(encoding="utf-8"))
        page = audit["documents"][0]["pages"][0]
        assert page["native_state"] == "healthy" and not page["ocr_requested"] and not page["ocr_attempted"]
        block = json.loads((case_dir / "output/blocks.jsonl").read_text(encoding="utf-8"))
        assert block["backend"] == "pdftotext" and "SYNTHETIC HEALTHY NATIVE PAGE" in block["text"]
        return {"native_state": page["native_state"], "ocr_attempted": False}

    check("healthy_native_page_skips_ocr", healthy_skips_ocr)

    def force_ocr():
        proc = invoke(case_dir, case_path, inp, ["--force"])
        assert proc.returncode == 0, proc.stderr
        audit = json.loads((case_dir / "output/audit.json").read_text(encoding="utf-8"))
        page = audit["documents"][0]["pages"][0]
        assert page["ocr_requested"] and page["ocr_attempted"]
        return {"native_state": page["native_state"], "ocr_attempted": True}

    check("force_ocr_is_explicit", force_ocr)

    corrupt = root / "corrupt.pdf"
    corrupt.write_bytes(b"%PDF-1.7\nthis is not a valid PDF")
    cdir, cpath, cinp = case_for("corrupt", corrupt)

    def corrupt_rejected():
        proc = invoke(cdir, cpath, cinp)
        assert proc.returncode == 2
        result = json.loads((cdir / "output/result.json").read_text(encoding="utf-8"))
        assert result["case_id"] == "SYNTHETIC-corrupt" and result["status"] == "failed"
        return {"exit": proc.returncode, "status": result["status"]}

    check("corrupt_pdf_preserves_partial_failure", corrupt_rejected)
    mdir, mpath, minp = case_for("missing", None)

    def missing_rejected():
        proc = invoke(mdir, mpath, minp)
        assert proc.returncode == 2
        result = json.loads((mdir / "output/result.json").read_text(encoding="utf-8"))
        assert result["case_id"] == "SYNTHETIC-missing"
        return {"exit": proc.returncode, "status": result["status"]}

    check("missing_pdf_preserves_case_id", missing_rejected)

    # Use the already reviewed example output, if present, to test hash binding.
    example_output = root.parent / "example/output"

    def review_hash_binding():
        if not (example_output / "review_resolutions.json").is_file():
            return {"skipped": "run run_example.py first in sibling example directory"}
        original = (example_output / "review_resolutions.json").read_text(encoding="utf-8")
        data = json.loads(original)
        data["resolutions"][0]["image_sha256"] = "0" * 64
        (example_output / "review_resolutions.json").write_text(json.dumps(data) + "\n", encoding="utf-8")
        proc = run([sys.executable, str(SKILL / "scripts/finalize_result.py"), "--case", str(root.parent / "example/input/case.json"),
                    "--output", str(example_output), "--status", "success", "--reviews-resolved"])
        (example_output / "review_resolutions.json").write_text(original, encoding="utf-8")
        assert proc.returncode == 2 and "image_sha256" in proc.stderr, proc.stderr
        return {"rejection": proc.stderr.strip()}

    check("tampered_review_image_hash_rejected", review_hash_binding)
    report = {"synthetic": True, "status": "success" if all(c["pass"] for c in checks) else "failed", "checks": checks}
    (root / "regression_checks.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())

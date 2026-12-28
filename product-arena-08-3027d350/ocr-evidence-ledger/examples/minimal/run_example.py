#!/usr/bin/env python3
"""Run the SYNTHETIC OCR example end to end, including image-bound reviews."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
SKILL = HERE.parents[1]


def run(cmd):
    return subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", required=True)
    ap.add_argument("--record-reviewed", action="store_true",
                    help="Confirm the rendered PNG was visually inspected before recording resolutions")
    args = ap.parse_args()
    if not args.record_reviewed:
        ap.error("inspect the generated PNG, then pass --record-reviewed")
    root = Path(args.work).resolve()
    root.mkdir(parents=True, exist_ok=True)
    proc = run([sys.executable, str(SKILL / "scripts/make_synthetic_fixture.py"), "--output-dir", str(root)])
    assert proc.returncode == 0, proc.stderr
    case = root / "input/case.json"
    output = root / "output"
    proc = run([sys.executable, str(SKILL / "scripts/scan_ocr_guard.py"), "--case", str(case),
                "--input-dir", str(root / "input"), "--work", str(root / "work"),
                "--output", str(output), "--ocr-backend", "tesseract", "--review-threshold", "0.99"])
    assert proc.returncode == 0, proc.stderr
    blocks = [json.loads(line) for line in (output / "blocks.jsonl").read_text(encoding="utf-8").splitlines() if line]
    expected = ["SYNTHETIC OCR GUARD FIXTURE", "Study: Example only", "Observed value: 42.6 units",
                "Missing result: not reported", "Conclusion: synthetic text for OCR testing."]
    assert [b["text"] for b in blocks] == expected, [b["text"] for b in blocks]
    assert all(b["consensus_score"] == 1.0 for b in blocks)
    queue = json.loads((output / "review_queue.json").read_text(encoding="utf-8"))
    assert queue["item_count"] > 0, "heightened threshold should create explicit numeric/confidence reviews"
    resolutions = []
    for item in queue["items"]:
        image = Path(item["rendered_image"])
        resolutions.append({"review_id": item["review_id"], "action": "accept",
                            "note": "Synthetic PNG visually inspected; raw OCR line matches the generated fixture.",
                            "image_sha256": sha256(image)})
    (output / "review_resolutions.json").write_text(json.dumps({"synthetic": True, "resolutions": resolutions}, indent=2) + "\n", encoding="utf-8")
    by_text = {b["text"]: b for b in blocks}
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    result.update({"answer": "Observed value: 42.6 units. Missing result: not reported.",
                   "evidence": [{"block_id": by_text[text]["block_id"], "page": by_text[text]["page"],
                                 "bbox": by_text[text]["bbox"], "quote": text}
                                for text in ("Observed value: 42.6 units", "Missing result: not reported")],
                   "status": "success", "uncertainty": "Synthetic software fixture only; OCR confidence is not semantic proof.",
                   "task_adaptation_required": False, "result_scope": "synthetic_ocr_transcription",
                   "change_records": result.get("change_records", []) + [{"event": "agent_adaptation_synthetic"}]})
    (output / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    proc = run([sys.executable, str(SKILL / "scripts/finalize_result.py"), "--case", str(case),
                "--output", str(output), "--status", "success", "--reviews-resolved"])
    assert proc.returncode == 0, proc.stderr
    audit = json.loads((output / "delivery_audit.json").read_text(encoding="utf-8"))
    assert audit["status"] == "success" and audit["open_reviews"] == 0
    summary = {"synthetic": True, "status": "success", "ocr_lines": len(blocks),
               "dual_pass_consensus": [b["consensus_score"] for b in blocks],
               "reviews_resolved": len(resolutions), "delivery_audit": audit,
               "rendered_png": str(root / "work/rendered/doc-001/doc-001-page-0001.png")}
    (root / "example_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

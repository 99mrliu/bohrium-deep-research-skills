#!/usr/bin/env python3
"""Write an honest partial first, then extract auditable manuscript passages."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from audit_common import (
    COVERAGE_KEYS, FACETS, SYNTHETIC_BANNER, atomic_json, atomic_text,
    base_result, case_root, contract_fields, get_case_id, load_json, read_text,
    utcnow,
)

SUPPORTED_TEXT = {".md", ".txt", ".tex", ".html", ".htm", ".xml", ".csv", ".tsv", ".json"}
SECTION_PATTERNS = {
    "abstract": r"^(abstract|摘要)\b",
    "introduction": r"^(introduction|引言|前言)\b",
    "methods": r"^(methods?|methodology|experimental|materials and methods|方法|材料与方法|实验方法)\b",
    "results": r"^(results?|结果)\b",
    "discussion": r"^(discussion|讨论)\b",
    "conclusion": r"^(conclusions?|结论)\b",
    "references": r"^(references|bibliography|参考文献)\b",
}
FACET_QUESTIONS = {
    "fact_check": "核对关键数值、方向、单位、样本范围与正文/图表表述是否一致。",
    "citation_support": "核对关键外部主张是否有对应引文；有全文才判断其是否真正支持。",
    "method_design": "核对设计是否回答研究问题，样本、划分、对照与限定是否支撑主张。",
    "statistical_reporting": "核对 n、不确定性、检验、比较口径；不做原始数据复算。",
    "reasoning_chain": "核对前提—证据—结论强度、相关/因果与替代解释。",
    "academic_norms": "仅检查论证相关透明度、限制声明、图表/章节交付，不查格式或查重。",
    "cross_section": "核对摘要/引言承诺、方法、结果、讨论/结论之间的对应与一致性。",
}


def heading_name(line):
    cleaned = re.sub(r"^\s{0,3}#{1,6}\s*", "", line).strip()
    cleaned = re.sub(r"^\d+(?:\.\d+)*[. )]+\s*", "", cleaned)
    if len(cleaned) > 100:
        return None
    low = cleaned.lower().strip(" :：")
    for name, pattern in SECTION_PATTERNS.items():
        if re.match(pattern, low, flags=re.I):
            return name
    return None


def text_blocks(text, initial_section="unlabeled"):
    """Return (section, paragraph) pairs while retaining readable extracted text."""
    blocks, buf = [], []
    section = initial_section

    def flush():
        nonlocal buf
        if buf:
            value = "\n".join(buf).strip()
            if value:
                blocks.append((section, value))
            buf = []

    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        detected = heading_name(line)
        if detected:
            flush()
            section = detected
            # Keep the heading in its passage so context remains inspectable.
            buf = [line.strip()]
        elif not line.strip():
            flush()
        else:
            buf.append(line.rstrip())
    flush()
    return blocks


def chunk_block(section, text, maximum=1800):
    if len(text) <= maximum:
        return [(section, text)]
    chunks, current = [], ""
    units = re.split(r"(?<=[.!?。！？])\s+", text)
    for unit in units:
        if not unit:
            continue
        if current and len(current) + 1 + len(unit) > maximum:
            chunks.append((section, current))
            current = ""
        while len(unit) > maximum:
            if current:
                chunks.append((section, current))
                current = ""
            chunks.append((section, unit[:maximum]))
            unit = unit[maximum:]
        current = unit if not current else current + " " + unit
    if current:
        chunks.append((section, current))
    return chunks


def make_passage(source, page, sequence, section, text):
    identity = f"{source}\0{page}\0{sequence}\0{text}".encode("utf-8")
    pid = "p-" + hashlib.sha256(identity).hexdigest()[:16]
    return {
        "passage_id": pid, "source": source, "section": section,
        "page": page, "sequence": sequence, "text": text,
        "char_count": len(text),
    }


def extract_pdf(path, source):
    executable = shutil.which("pdftotext")
    if not executable:
        return [], {"source": source, "status": "pdf_failed", "method": "pdftotext",
                    "detail": "pdftotext 不在 PATH；PDF 内容未读取。"}
    try:
        proc = subprocess.run(
            [executable, "-layout", str(path), "-"], capture_output=True,
            timeout=90, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [], {"source": source, "status": "pdf_failed", "method": "pdftotext",
                    "detail": f"PDF 抽取失败：{type(exc).__name__}: {exc}"}
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", errors="replace").strip()
        return [], {"source": source, "status": "pdf_failed", "method": "pdftotext",
                    "detail": f"pdftotext 退出码 {proc.returncode}: {detail}"}
    text = proc.stdout.decode("utf-8", errors="replace")
    passages = []
    current_section = "unlabeled"
    for page_number, page_text in enumerate(text.split("\f"), 1):
        sequence = 0
        page_blocks = text_blocks(page_text, current_section)
        if page_blocks:
            current_section = page_blocks[-1][0]
        for section, block in page_blocks:
            for chunk_section, chunk in chunk_block(section, block):
                sequence += 1
                passages.append(make_passage(source, page_number, sequence, chunk_section, chunk))
    status = "ok" if passages else "scanned_or_empty"
    detail = "PDF 未抽取到文本；可能是扫描件或空文件，需要 OCR/可读版本。" if not passages else f"抽取 {len(passages)} 个 passages。"
    return passages, {"source": source, "status": status, "method": "pdftotext -layout",
                      "detail": detail, "page_count": max(0, len(text.split("\f")) - 1)}


def extract_text(path, source):
    if path.suffix.lower() == ".json":
        try:
            value = json.loads(read_text(path))
            text = json.dumps(value, ensure_ascii=False, indent=2)
        except (json.JSONDecodeError, UnicodeError) as exc:
            return [], {"source": source, "status": "extract_failed", "method": "utf-8-json",
                        "detail": f"JSON 材料无法解析：{exc}"}
    else:
        text = read_text(path)
    passages = []
    sequence = 0
    for section, block in text_blocks(text):
        for chunk_section, chunk in chunk_block(section, block):
            sequence += 1
            passages.append(make_passage(source, None, sequence, chunk_section, chunk))
    status = "ok" if passages else "empty"
    return passages, {"source": source, "status": status, "method": "utf-8-text",
                      "detail": f"抽取 {len(passages)} 个 passages。" if passages else "文本材料为空。"}


def partial_report(case_id, message, synthetic=False, uncertainties=None):
    lines = ["# 论文论证审查：保底 partial 报告", ""]
    if synthetic:
        lines += [f"> **{SYNTHETIC_BANNER}**", ""]
    lines += [f"- case_id：`{case_id}`", "- status：**partial**",
              f"- 当前界限：{message}", "",
              "此文件在材料抽取前写出；完成裁决与覆盖门后才会被最终报告替换。", ""]
    for item in uncertainties or []:
        lines.append(f"- 待处理：{item}")
    return "\n".join(lines) + "\n"


def write_partial(output, raw, message, events, uncertainties, synthetic=False, sources=None):
    result = base_result(raw)
    report = partial_report(get_case_id(raw), message, synthetic, uncertainties)
    result.update({
        "status": "partial", "review_report": report, "sources": sources or [],
        "uncertainty": uncertainties, "change_log": events,
        "coverage": {key: {"status": "not_checked", "note": "等待 Agent 审查与质量门。"}
                     for key in COVERAGE_KEYS},
        "rejected_candidates": [], "pending_candidates": [],
    })
    if synthetic:
        result["synthetic_example"] = True
        result["disclaimer"] = SYNTHETIC_BANNER
    atomic_json(output / "result.json", result)
    atomic_text(output / "review_report.md", report)
    atomic_json(output / "audit_trail.json", {
        "case_id": get_case_id(raw), "status": "partial", "events": events,
        "uncertainty": uncertainties, "synthetic_example": synthetic,
        "disclaimer": SYNTHETIC_BANNER if synthetic else None,
    })
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="/input")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--output", default="/app/output")
    args = parser.parse_args()
    input_dir, work, output = Path(args.input), Path(args.work), Path(args.output)
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    events = [f"{utcnow()} init_audit: 在抽取前写出诚实 partial。"]
    write_partial(output, {}, "尚未读取 case.json 与论文材料。", events, ["初始化尚未完成。"])

    uncertainties, raw = [], {}
    try:
        raw = load_json(input_dir / "case.json")
        if not isinstance(raw, (dict, list)):
            raise ValueError("case.json 顶层必须是 object 或 array")
    except FileNotFoundError:
        uncertainties.append("缺少 /input/case.json；case_id 使用 unknown，契约回退默认字段。")
    except (json.JSONDecodeError, ValueError) as exc:
        uncertainties.append(f"case.json 无法解析：{exc}；契约回退默认字段。")
        raw = {}
    root = case_root(raw)
    synthetic = bool(root.get("synthetic") is True or root.get("synthetic_example") is True)
    events.append(f"{utcnow()} init_audit: case_id={get_case_id(raw)}；契约字段已兼容展开。")
    write_partial(output, raw, "材料抽取与分面覆盖检查尚未完成。", events,
                  uncertainties + ["尚未通读 passages，未生成任何正式 finding。"], synthetic)

    task_path = input_dir / "task.md"
    try:
        task_text = read_text(task_path)
    except FileNotFoundError:
        task_text = ""
        uncertainties.append("缺少 task.md；无法核对额外任务约束。")

    passages, inventory = [], []
    if not input_dir.is_dir():
        uncertainties.append(f"输入目录不存在：{input_dir}")
    else:
        for path in sorted((p for p in input_dir.rglob("*") if p.is_file() and not p.is_symlink()),
                           key=lambda p: p.relative_to(input_dir).as_posix()):
            rel = path.relative_to(input_dir).as_posix()
            if rel == "case.json" or rel == "task.md":
                continue
            suffix = path.suffix.lower()
            try:
                if suffix == ".pdf":
                    new_passages, record = extract_pdf(path, rel)
                elif suffix in SUPPORTED_TEXT:
                    new_passages, record = extract_text(path, rel)
                else:
                    new_passages, record = [], {
                        "source": rel, "status": "unsupported", "method": None,
                        "detail": f"不支持的格式 {suffix or '无扩展名'}；未猜测内容，需要可读文本/PDF 或外部转换。",
                    }
                passages.extend(new_passages)
                record["passage_count"] = len(new_passages)
                inventory.append(record)
                if record["status"] != "ok":
                    uncertainties.append(f"{rel}: {record['status']} — {record['detail']}")
            except Exception as exc:  # retain partial and other readable materials
                record = {"source": rel, "status": "extract_failed", "method": None,
                          "detail": f"{type(exc).__name__}: {exc}", "passage_count": 0}
                inventory.append(record)
                uncertainties.append(f"{rel}: 抽取异常 — {record['detail']}")

    with (work / "passages.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for passage in passages:
            handle.write(json.dumps(passage, ensure_ascii=False) + "\n")
    section_presence = {name: any(p.get("section") == name for p in passages)
                        for name in SECTION_PATTERNS}
    missing = [name for name in ("abstract", "introduction", "methods", "results") if not section_presence[name]]
    if missing:
        uncertainties.append("未识别核心章节标题：" + ", ".join(missing) + "；可能缺失或标题变体，已登记，未推断其内容。")

    facet_plan = {
        "instructions": "Agent 必须通读全部 passages；每个分面执行检查后写 coverage.json，状态只能 pass/issues/pending/not_checked。",
        "facets": {key: {"question": FACET_QUESTIONS[key], "status": "not_checked",
                         "notes": "", "passage_ids": [], "candidate_ids": []}
                   for key in COVERAGE_KEYS},
        "passage_count": len(passages),
        "required_long_document_accounting": "按 source/page/sequence 分段阅读并在 coverage 记录已覆盖 passage_ids；不得把未读当 pass。",
    }
    atomic_json(work / "facet_plan.json", facet_plan)
    if not passages:
        uncertainties.append("没有可用 passages；只能交付 partial，不得编造论文问题。")
    context = {
        "case_id": get_case_id(raw), "task_text": task_text,
        "contract_fields": contract_fields(raw),
        "original_output_contract": root.get("output_contract"),
        "passage_count": len(passages), "materials": inventory,
        "section_presence": section_presence, "missing_core_sections": missing,
        "extraction_complete": bool(passages) and not any(x["status"] in {"pdf_failed", "scanned_or_empty", "extract_failed", "unsupported"} for x in inventory),
        "synthetic_example": synthetic,
        "disclaimer": SYNTHETIC_BANNER if synthetic else None,
        "uncertainty": uncertainties, "created_at": utcnow(),
    }
    atomic_json(work / "case_context.json", context)
    events.append(f"{utcnow()} init_audit: 抽取 {len(passages)} 个 passages，{len(inventory)} 份材料。")
    sources = [{k: v for k, v in item.items()} for item in inventory]
    write_partial(output, raw,
                  f"已抽取 {len(passages)} 个 passages；候选裁决、六分面与跨章节覆盖尚未完成。",
                  events, uncertainties + ["当前 findings 为空只表示尚未裁决，不表示论文无问题。"],
                  synthetic, sources)
    print(json.dumps({"status": "partial", "case_id": get_case_id(raw),
                      "passages": len(passages), "materials": len(inventory),
                      "uncertainty_count": len(uncertainties),
                      "work": str(work), "output": str(output)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"init_audit 未恢复异常：{type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(2)

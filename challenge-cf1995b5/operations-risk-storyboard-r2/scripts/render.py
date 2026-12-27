#!/usr/bin/env python3
"""Stdlib SVG and RGB-PNG two-panel baseline/disruption Gantt renderer."""
from __future__ import annotations

import binascii
import html
import struct
import zlib
from decimal import Decimal
from pathlib import Path
from typing import Any

from common import dec, dstr

# 5x7 bitmap glyphs. The SVG retains Unicode; the dependency-free PNG uses IDs/ASCII.
FONT = {
" ":["00000"]*7,
"A":["01110","10001","10001","11111","10001","10001","10001"],
"B":["11110","10001","10001","11110","10001","10001","11110"],
"C":["01111","10000","10000","10000","10000","10000","01111"],
"D":["11110","10001","10001","10001","10001","10001","11110"],
"E":["11111","10000","10000","11110","10000","10000","11111"],
"F":["11111","10000","10000","11110","10000","10000","10000"],
"G":["01111","10000","10000","10111","10001","10001","01111"],
"H":["10001","10001","10001","11111","10001","10001","10001"],
"I":["11111","00100","00100","00100","00100","00100","11111"],
"J":["00111","00010","00010","00010","10010","10010","01100"],
"K":["10001","10010","10100","11000","10100","10010","10001"],
"L":["10000","10000","10000","10000","10000","10000","11111"],
"M":["10001","11011","10101","10101","10001","10001","10001"],
"N":["10001","11001","10101","10011","10001","10001","10001"],
"O":["01110","10001","10001","10001","10001","10001","01110"],
"P":["11110","10001","10001","11110","10000","10000","10000"],
"Q":["01110","10001","10001","10001","10101","10010","01101"],
"R":["11110","10001","10001","11110","10100","10010","10001"],
"S":["01111","10000","10000","01110","00001","00001","11110"],
"T":["11111","00100","00100","00100","00100","00100","00100"],
"U":["10001","10001","10001","10001","10001","10001","01110"],
"V":["10001","10001","10001","10001","10001","01010","00100"],
"W":["10001","10001","10001","10101","10101","11011","10001"],
"X":["10001","10001","01010","00100","01010","10001","10001"],
"Y":["10001","10001","01010","00100","00100","00100","00100"],
"Z":["11111","00001","00010","00100","01000","10000","11111"],
"0":["01110","10001","10011","10101","11001","10001","01110"],
"1":["00100","01100","00100","00100","00100","00100","01110"],
"2":["01110","10001","00001","00010","00100","01000","11111"],
"3":["11110","00001","00001","01110","00001","00001","11110"],
"4":["00010","00110","01010","10010","11111","00010","00010"],
"5":["11111","10000","10000","11110","00001","00001","11110"],
"6":["01110","10000","10000","11110","10001","10001","01110"],
"7":["11111","00001","00010","00100","01000","01000","01000"],
"8":["01110","10001","10001","01110","10001","10001","01110"],
"9":["01110","10001","10001","01111","00001","00001","01110"],
"-":["00000","00000","00000","11111","00000","00000","00000"],
"_":["00000","00000","00000","00000","00000","00000","11111"],
".":["00000","00000","00000","00000","00000","00110","00110"],
":":["00000","00110","00110","00000","00110","00110","00000"],
"/":["00001","00010","00010","00100","01000","01000","10000"],
"(":["00010","00100","01000","01000","01000","00100","00010"],
")":["01000","00100","00010","00010","00010","00100","01000"],
"[":["01110","01000","01000","01000","01000","01000","01110"],
"]":["01110","00010","00010","00010","00010","00010","01110"],
"+":["00000","00100","00100","11111","00100","00100","00000"],
"=":["00000","00000","11111","00000","11111","00000","00000"],
">":["10000","01000","00100","00010","00100","01000","10000"],
"<":["00001","00010","00100","01000","00100","00010","00001"],
"?":["01110","10001","00001","00010","00100","00000","00100"],
"|":["00100"]*7,
}
COLORS = ["#2878b5", "#32a897", "#f28e2b", "#9c6ade", "#d45087", "#4c9a2a", "#008ecc", "#b65d38"]


def _rows(baseline: dict[str, Any], scenario: dict[str, Any]) -> list[dict[str, Any]]:
    tasks: dict[str, dict[str, Any]] = {}
    for schedule in (baseline, scenario):
        for row in schedule.get("tasks", []):
            tasks.setdefault(row["task_id"], row)
    return sorted(tasks.values(), key=lambda r: (
        str(r.get("equipment_id") or "NO-EQUIPMENT"), str(r.get("operator_id") or "NO-OPERATOR"),
        dec(r["start_minute"]), r["task_id"]))


def _time_ticks(maximum: Decimal) -> list[Decimal]:
    if maximum <= 0:
        return [Decimal(0)]
    raw_step = maximum / Decimal(6)
    magnitude = Decimal(10) ** raw_step.adjusted() if raw_step > 0 else Decimal(1)
    normalized = raw_step / magnitude
    nice = Decimal(1) if normalized <= 1 else Decimal(2) if normalized <= 2 else Decimal(5) if normalized <= 5 else Decimal(10)
    step = nice * magnitude
    ticks = []
    current = Decimal(0)
    while current < maximum:
        ticks.append(current)
        current += step
    ticks.append(maximum)
    return ticks


def _svg(baseline: dict[str, Any], scenario: dict[str, Any], rows: list[dict[str, Any]], path: Path,
         context_label: str) -> tuple[int, int]:
    width = 1500
    row_h, panel_h = 38, 115 + max(1, len(rows)) * 38
    height = 80 + panel_h * 2
    left, right = 365, 45
    plot_w = width - left - right
    maximum = max(dec(baseline.get("makespan_minutes", "0")), dec(scenario.get("makespan_minutes", "0")), Decimal(1))
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
             '<rect width="100%" height="100%" fill="#f7f9fc"/>',
             '<style>text{font-family:Arial,"Noto Sans CJK SC",sans-serif;fill:#172b3a}.title{font-size:23px;font-weight:700}.panel{font-size:18px;font-weight:700}.small{font-size:12px}.axis{font-size:12px;fill:#43586a}.task{font-size:12px;font-weight:600}.group{font-size:12px;fill:#43586a}.bar{stroke:#17364d;stroke-width:.7}.dep{stroke:#536675;stroke-width:1.2;fill:none;opacity:.75}.handoff{stroke:#d66b18;stroke-dasharray:4 3}</style>',
             '<defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto"><path d="M0,0 L0,6 L7,3 z" fill="#536675"/></marker></defs>',
             f'<text x="28" y="34" class="title">Baseline vs disruption — relative planning minutes ({html.escape(context_label)})</text>',
             '<text x="28" y="56" class="small">Bars are exclusive resource reservations. Orange dashed handoffs add dependency lag. No real booking or measured performance.</text>']
    for panel_index, schedule in enumerate((baseline, scenario)):
        top = 75 + panel_index * panel_h
        chart_top = top + 65
        label = "BASELINE" if panel_index == 0 else "DISRUPTION: " + str(schedule.get("scenario_id", "scenario"))
        parts.append(f'<text x="28" y="{top+24}" class="panel">{html.escape(label)}</text>')
        parts.append(f'<text x="{left}" y="{top+24}" class="small">makespan={html.escape(str(schedule.get("makespan_minutes")))} min; cost={html.escape(str(schedule.get("total_incremental_cost")))}; status={html.escape(str(schedule.get("status")))}</text>')
        for tick in _time_ticks(maximum):
            x = left + float(tick / maximum) * plot_w
            parts.append(f'<line x1="{x:.2f}" y1="{chart_top-8}" x2="{x:.2f}" y2="{chart_top+len(rows)*row_h}" stroke="#d6dee6"/>')
            parts.append(f'<text x="{x:.2f}" y="{chart_top-14}" text-anchor="middle" class="axis">{html.escape(dstr(tick))}</text>')
        positions: dict[str, tuple[float, float, float, float]] = {}
        disruption = schedule.get("disruption") or {}
        for i, row in enumerate(rows):
            y = chart_top + i * row_h
            group = f"{row.get('equipment_id') or 'no equipment'} | {row.get('operator_id') or 'no operator'}"
            parts.append(f'<rect x="28" y="{y}" width="{width-56}" height="{row_h}" fill="{"#ffffff" if i%2==0 else "#eef3f7"}"/>')
            parts.append(f'<text x="34" y="{y+15}" class="group">{html.escape(group)}</text>')
            parts.append(f'<text x="34" y="{y+31}" class="task">{html.escape(row["task_id"])}</text>')
        for block in disruption.get("resource_unavailable", []):
            try:
                rid = str(block.get("resource_id"))
                start, end = dec(block.get("start_minute", block.get("start"))), dec(block.get("end_minute", block.get("end")))
                affected = [i for i, row in enumerate(rows) if rid in row.get("resource_ids", [])]
                for i in affected:
                    x = left + float(start / maximum) * plot_w
                    w = max(1, float((end-start) / maximum) * plot_w)
                    y = chart_top + i * row_h
                    parts.append(f'<rect x="{x:.2f}" y="{y}" width="{w:.2f}" height="{row_h}" fill="#e35d6a" opacity=".22"/>')
            except (ValueError, TypeError):
                pass
        for i, base_row in enumerate(rows):
            tid = base_row["task_id"]
            actual = next((r for r in schedule.get("tasks", []) if r["task_id"] == tid), None)
            if not actual:
                continue
            start, end = dec(actual["start_minute"]), dec(actual["end_minute"])
            x = left + float(start / maximum) * plot_w
            w = max(2, float((end-start) / maximum) * plot_w)
            y = chart_top + i * row_h + 7
            positions[tid] = (x, y, w, row_h-14)
        for i, base_row in enumerate(rows):
            tid = base_row["task_id"]
            if tid not in positions:
                continue
            actual = next(r for r in schedule.get("tasks", []) if r["task_id"] == tid)
            for dep in actual.get("dependencies", []):
                if dep not in positions:
                    continue
                x1, y1, w1, h1 = positions[dep]
                x2, y2, w2, h2 = positions[tid]
                cls = "dep handoff" if dec(next((r.get("handoff_minutes", "0") for r in schedule.get("tasks", []) if r["task_id"] == dep), "0")) > 0 else "dep"
                parts.append(f'<path class="{cls}" marker-end="url(#arrow)" d="M{x1+w1:.2f},{y1+h1/2:.2f} L{x2-3:.2f},{y2+h2/2:.2f}"/>')
        for tid, (x, y, w, h) in positions.items():
            index = list(sorted(positions)).index(tid)
            parts.append(f'<rect class="bar" x="{x:.2f}" y="{y}" width="{w:.2f}" height="{h}" rx="3" fill="{COLORS[index%len(COLORS)]}"/>')
            if w > 45:
                parts.append(f'<text x="{x+5:.2f}" y="{y+h/2+4:.2f}" class="task" fill="white" style="fill:white">{html.escape(tid)}</text>')
        missing = [x["task_id"] for x in schedule.get("unscheduled_tasks", [])]
        if missing:
            parts.append(f'<text x="{left}" y="{chart_top+len(rows)*row_h+20}" class="small" style="fill:#b42318">UNSCHEDULED: {html.escape(", ".join(missing))}</text>')
    parts.append('</svg>')
    path.write_text("\n".join(parts) + "\n", encoding="utf-8")
    return width, height


class Raster:
    def __init__(self, width: int, height: int, background: tuple[int, int, int] = (247, 249, 252)):
        self.width, self.height = width, height
        self.data = bytearray(background * (width * height))

    def pixel(self, x: int, y: int, color: tuple[int, int, int]) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            index = (y * self.width + x) * 3
            self.data[index:index+3] = bytes(color)

    def rect(self, x: int, y: int, w: int, h: int, color: tuple[int, int, int]) -> None:
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.width, x+w), min(self.height, y+h)
        if x1 <= x0 or y1 <= y0:
            return
        row = bytes(color) * (x1-x0)
        for yy in range(y0, y1):
            start = (yy*self.width+x0)*3
            self.data[start:start+len(row)] = row

    def line(self, x0: int, y0: int, x1: int, y1: int, color: tuple[int, int, int]) -> None:
        dx, dy = abs(x1-x0), -abs(y1-y0)
        sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
        err = dx + dy
        while True:
            self.pixel(x0, y0, color)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2*err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def text(self, x: int, y: int, text: str, color: tuple[int, int, int] = (23, 43, 58), scale: int = 1,
             max_chars: int | None = None) -> None:
        text = text.upper()[:max_chars] if max_chars else text.upper()
        for char_index, char in enumerate(text):
            glyph = FONT.get(char, FONT["?"])
            for gy, bits in enumerate(glyph):
                for gx, bit in enumerate(bits):
                    if bit == "1":
                        self.rect(x+(char_index*6+gx)*scale, y+gy*scale, scale, scale, color)

    def save(self, path: Path) -> None:
        raw = b"".join(b"\x00" + bytes(self.data[y*self.width*3:(y+1)*self.width*3]) for y in range(self.height))
        def chunk(kind: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", binascii.crc32(kind+data) & 0xffffffff)
        png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", self.width, self.height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
        path.write_bytes(png)


def _rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return tuple(int(value[i:i+2], 16) for i in (0, 2, 4))


def _png(baseline: dict[str, Any], scenario: dict[str, Any], rows: list[dict[str, Any]], path: Path,
         context_label: str) -> tuple[int, int]:
    width = 1800
    row_h, panel_h = 44, 140 + max(1, len(rows)) * 44
    height = 90 + panel_h * 2
    image = Raster(width, height)
    left, right = 455, 50
    plot_w = width-left-right
    maximum = max(dec(baseline.get("makespan_minutes", "0")), dec(scenario.get("makespan_minutes", "0")), Decimal(1))
    image.text(28, 22, "BASELINE VS DISRUPTION - RELATIVE PLANNING MINUTES", scale=2)
    image.text(28, 48, context_label + "; NOT A REAL RESERVATION OR MEASURED PERFORMANCE", (67, 88, 106), 1)
    for panel_index, schedule in enumerate((baseline, scenario)):
        top = 85 + panel_index*panel_h
        chart_top = top+75
        label = "BASELINE" if panel_index == 0 else "DISRUPTION: " + str(schedule.get("scenario_id", "scenario"))
        image.text(28, top+12, label, scale=2, max_chars=48)
        summary = f"MAKESPAN={schedule.get('makespan_minutes')} MIN COST={schedule.get('total_incremental_cost')} STATUS={schedule.get('status')}"
        image.text(left, top+18, summary, (67, 88, 106), 1)
        for tick in _time_ticks(maximum):
            x = int(left+float(tick/maximum)*plot_w)
            image.line(x, chart_top-7, x, chart_top+len(rows)*row_h, (214, 222, 230))
            image.text(x-15, chart_top-24, dstr(tick), (67, 88, 106), 1)
        disruption = schedule.get("disruption") or {}
        for i, row in enumerate(rows):
            y = chart_top+i*row_h
            image.rect(28, y, width-56, row_h, (255, 255, 255) if i%2 == 0 else (238, 243, 247))
            group = f"{row.get('equipment_id') or 'NO EQUIPMENT'} | {row.get('operator_id') or 'NO OPERATOR'}"
            image.text(35, y+7, group, (67, 88, 106), 1, max_chars=65)
            image.text(35, y+24, row["task_id"], scale=1, max_chars=65)
        for block in disruption.get("resource_unavailable", []):
            try:
                rid = str(block.get("resource_id"))
                start, end = dec(block.get("start_minute", block.get("start"))), dec(block.get("end_minute", block.get("end")))
                for i, row in enumerate(rows):
                    if rid in row.get("resource_ids", []):
                        x = int(left+float(start/maximum)*plot_w)
                        w = max(1, int(float((end-start)/maximum)*plot_w))
                        image.rect(x, chart_top+i*row_h, w, row_h, (248, 215, 218))
            except (ValueError, TypeError):
                pass
        positions: dict[str, tuple[int, int, int, int]] = {}
        for i, base_row in enumerate(rows):
            actual = next((r for r in schedule.get("tasks", []) if r["task_id"] == base_row["task_id"]), None)
            if actual:
                start, end = dec(actual["start_minute"]), dec(actual["end_minute"])
                x = int(left+float(start/maximum)*plot_w)
                w = max(3, int(float((end-start)/maximum)*plot_w))
                positions[actual["task_id"]] = (x, chart_top+i*row_h+9, w, row_h-18)
        for base_row in rows:
            tid = base_row["task_id"]
            if tid not in positions:
                continue
            actual = next(r for r in schedule.get("tasks", []) if r["task_id"] == tid)
            for dep in actual.get("dependencies", []):
                if dep in positions:
                    x1, y1, w1, h1 = positions[dep]
                    x2, y2, w2, h2 = positions[tid]
                    image.line(x1+w1, y1+h1//2, x2-3, y2+h2//2, (83, 102, 117))
        for index, tid in enumerate(sorted(positions)):
            x, y, w, h = positions[tid]
            image.rect(x, y, w, h, _rgb(COLORS[index%len(COLORS)]))
            if w > len(tid)*6+10:
                image.text(x+5, y+h//2-3, tid, (255, 255, 255), 1)
        missing = [x["task_id"] for x in schedule.get("unscheduled_tasks", [])]
        if missing:
            image.text(left, chart_top+len(rows)*row_h+12, "UNSCHEDULED: "+", ".join(missing), (180, 35, 24), 1)
    image.save(path)
    return width, height


def render_comparison(baseline: dict[str, Any], scenario: dict[str, Any], svg_path: Path, png_path: Path,
                      context_label: str = "RELATIVE-TIME PLAN / WHAT-IF") -> dict[str, Any]:
    rows = _rows(baseline, scenario)
    svg_size = _svg(baseline, scenario, rows, svg_path, context_label)
    png_size = _png(baseline, scenario, rows, png_path, context_label)
    return {
        "svg": svg_path.name, "png": png_path.name, "svg_dimensions": svg_size, "png_dimensions": png_size,
        "png_mode": "RGB8 zlib/struct stdlib encoder",
        "text_limitation": "SVG preserves Unicode labels. The dependency-free PNG bitmap font is ASCII-only; non-ASCII IDs appear as '?' in PNG, while JSON/SVG retain full text.",
        "scenario_rendered": scenario.get("scenario_id"),
        "note": "If multiple disruptions exist, the first is rendered; schedule.json contains every scenario.",
    }

#!/usr/bin/env python3
"""Data-locked XRD template repair, SVG audit and dependency-light PNG export."""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from collections import Counter
from pathlib import Path
from statistics import median

from lxml import etree
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat

NS = {"s": "http://www.w3.org/2000/svg"}
XLINK = "{http://www.w3.org/1999/xlink}href"
SUBSCRIPTS = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")


class ContractError(ValueError):
    pass


def local_name(node):
    return etree.QName(node).localname if isinstance(node.tag, str) else ""


def text_of(group):
    texts = group.xpath(".//s:text", namespaces=NS)
    if not texts:
        return ""
    return "".join("".join(t.itertext()) for t in texts).strip()


def first_text(group):
    found = group.xpath(".//s:text", namespaces=NS)
    return found[0] if found else None


def set_text(group, value):
    """Replace visible text without deleting text/tspan elements."""
    texts = group.xpath(".//s:text", namespaces=NS)
    if not texts:
        raise ContractError(f"{group.get('id')}: no text element")
    # The declared template uses one text element, optionally with tspans.
    first = texts[0]
    tspans = first.xpath(".//s:tspan", namespaces=NS)
    if not tspans:
        first.text = value
    else:
        # Preserve tspan nodes/IDs while normalizing their combined content.
        tspans[0].text = value
        for span in tspans[1:]:
            span.text = ""
    for extra in texts[1:]:
        extra.text = ""


def style_map(node):
    result = {}
    for item in (node.get("style") or "").split(";"):
        if ":" in item:
            key, value = item.split(":", 1)
            result[key.strip().lower()] = value.strip()
    for key in ("fill", "stroke", "font-size", "font-family", "text-anchor", "opacity"):
        if node.get(key) is not None:
            result[key] = node.get(key)
    return result


def set_style_property(node, key, value):
    """Set an effective CSS property, including when the template uses style=."""
    parts = []
    replaced = False
    for item in (node.get("style") or "").split(";"):
        if ":" not in item:
            if item.strip():
                parts.append(item.strip())
            continue
        name, old = item.split(":", 1)
        if name.strip().lower() == key:
            if not replaced:
                parts.append(f"{name.strip()}: {value}")
                replaced = True
        else:
            parts.append(item.strip())
    if not replaced:
        parts.append(f"{key}: {value}")
    node.set("style", "; ".join(parts))
    node.attrib.pop(key, None)


def inherited(group, key):
    node = group
    while node is not None:
        style = style_map(node)
        if key in style:
            return style[key]
        node = node.getparent()
    return {"fill": "black", "stroke": "none", "font-size": "7",
            "text-anchor": "start", "opacity": "1"}.get(key)


def normalized_color(value):
    value = (value or "").strip().lower()
    named = {"black": "#000000", "white": "#ffffff", "red": "#ff0000",
             "blue": "#0000ff", "green": "#008000", "gray": "#808080",
             "grey": "#808080"}
    value = named.get(value, value)
    if re.fullmatch(r"#[0-9a-f]{3}", value):
        value = "#" + "".join(c * 2 for c in value[1:])
    if re.fullmatch(r"#[0-9a-f]{6}", value):
        return value
    return value or "none"


def color_of(group, stroke=False):
    key = "stroke" if stroke else "fill"
    candidates = group.xpath(".//s:path|.//s:line|.//s:polyline|.//s:rect|.//s:text", namespaces=NS)
    return normalized_color(inherited(candidates[0] if candidates else group, key))


def set_color(group, color, stroke=False):
    key = "stroke" if stroke else "fill"
    candidates = group.xpath(".//s:path|.//s:line|.//s:polyline|.//s:rect|.//s:text", namespaces=NS)
    if not candidates:
        candidates = [group]
    for node in candidates:
        set_style_property(node, key, color)
    # Clear a conflicting group-level declaration when no leaf overrides it.
    group.attrib.pop(key, None)
    style = group.get("style")
    if style:
        parts = [p for p in style.split(";") if p.strip() and p.split(":", 1)[0].strip().lower() != key]
        if parts:
            group.set("style", ";".join(parts))
        else:
            group.attrib.pop("style", None)


def number(node, axis, default=0.0):
    raw = node.get(axis)
    if raw is None:
        return default
    match = re.match(r"\s*([-+0-9.eE]+)", raw)
    return float(match.group(1)) if match else default


def set_x(group, value):
    targets = group.xpath(".//s:text|.//s:line|.//s:rect|.//s:tspan", namespaces=NS)
    if not targets:
        targets = [group]
    for node in targets:
        if local_name(node) == "line":
            node.set("x1", f"{value:.3f}")
            node.set("x2", f"{value:.3f}")
        elif local_name(node) == "tspan" and node.getparent() is not targets[0]:
            continue
        else:
            node.set("x", f"{value:.3f}")


def font_pt(group):
    if local_name(group) == "g":
        text = first_text(group)
        if text is not None:
            return font_pt(text)
    raw = inherited(group, "font-size") or "7"
    match = re.match(r"\s*([0-9.]+)", raw)
    value = float(match.group(1)) if match else 7.0
    if "pt" not in raw.lower() and any(unit in raw.lower() for unit in ("cm", "mm", "in")):
        # Matplotlib-style templates express 6–8 pt text as 6–8 user units/px.
        # Only physical length units require conversion to template points.
        value *= {"mm": 72/25.4, "cm": 72/2.54, "in": 72}[
            next(u for u in ("cm", "mm", "in") if u in raw.lower())]
    return value


def set_font_pt(group, value=7.0):
    node = first_text(group)
    if node is None:
        return
    set_style_property(node, "font-size", f"{value:g}")


def set_y(group, value):
    node = first_text(group)
    if node is not None:
        node.set("y", f"{value:.3f}")


def robust_affine(points):
    """Least-median affine y=a*x+b, then inlier refit. No numpy dependency."""
    if len(points) < 2:
        return None
    slopes = []
    for i, (x1, y1) in enumerate(points):
        for x2, y2 in points[i+1:]:
            if abs(x2 - x1) > 1e-9:
                slopes.append((y2-y1)/(x2-x1))
    if not slopes:
        return None
    slopes.sort()
    a = slopes[len(slopes)//2]
    intercepts = sorted(y-a*x for x, y in points)
    b = intercepts[len(intercepts)//2]
    for _ in range(3):
        residuals = [abs(y-(a*x+b)) for x, y in points]
        scale = max(1e-6, sorted(residuals)[len(residuals)//2] * 3)
        inliers = [(x,y) for x,y in points if abs(y-(a*x+b)) <= scale]
        if len(inliers) < 2:
            break
        mx = sum(x for x,_ in inliers)/len(inliers)
        my = sum(y for _,y in inliers)/len(inliers)
        denom = sum((x-mx)**2 for x,_ in inliers)
        if denom <= 1e-12:
            break
        a = sum((x-mx)*(y-my) for x,y in inliers)/denom
        b = my-a*mx
    return a, b


def affine_inliers(points, model, tolerance):
    a, b = model
    return [(x,y) for x,y in points if abs(y-(a*x+b)) <= tolerance]


def numeric_text(value):
    return f"{value:.10g}"


def decimal_places(values):
    places = 0
    for value in values:
        raw = numeric_text(value)
        if "." in raw:
            places = max(places, len(raw.split(".")[1]))
    return min(places, 4)


def format_tick(value, places):
    if places == 0:
        return str(int(round(value)))
    return f"{value:.{places}f}"


def formula_display(name):
    # Only numbers immediately following an element symbol are stoichiometric subscripts.
    plain = unicodedata.normalize("NFKC", name)
    return re.sub(r"([A-Z][a-z]?)(\d+(?:\.\d+)?)",
                  lambda m: m.group(1)+m.group(2).translate(SUBSCRIPTS), plain)


def clear_card_subscript(group):
    changed = False
    for node in group.xpath(".//s:text|.//s:tspan", namespaces=NS):
        for attr in ("baseline-shift", "dy"):
            value = node.get(attr)
            css = style_map(node).get(attr)
            if value is None:
                value = css
            if value is not None and ("sub" in value.lower() or (attr == "dy" and abs(number(node, attr)) > 1e-9)):
                if attr == "baseline-shift":
                    set_style_property(node, attr, "baseline")
                else:
                    set_style_property(node, attr, "0")
                changed = True
        raw_size = style_map(node).get("font-size") or node.get("font-size")
        if raw_size and font_pt(node) < 6 and "PDF#" in text_of(group):
            set_style_property(node, "font-size", "6")
            changed = True
    return changed


def path_x_spans(raw):
    """Return number-token spans that represent x coordinates in M/L/H paths."""
    tokens = list(re.finditer(r"[A-Za-z]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?", raw or ""))
    spans, i, command = [], 0, None
    counts = {"C": 6, "S": 4, "Q": 4, "T": 2, "A": 7}
    while i < len(tokens):
        token = tokens[i]
        if token.group().isalpha():
            command = token.group()
            i += 1
            if command.upper() == "Z":
                command = None
            continue
        if command in ("M", "m", "L", "l"):
            spans.append(tokens[i].span())
            i += 2
            if command in ("M", "m"):
                command = "L" if command == "M" else "l"
        elif command in ("H", "h"):
            spans.append(token.span())
            i += 1
        elif command in ("V", "v"):
            i += 1
        elif command.upper() in counts:
            i += counts[command.upper()]
        else:
            i += 1
    return spans


def rewrite_path_x(raw, value):
    spans = path_x_spans(raw)
    if not spans:
        raise ContractError("card stick path has no movable x coordinates")
    result, last = [], 0
    for start, end in spans:
        result.extend((raw[last:start], f"{value:.3f}"))
        last = end
    result.append(raw[last:])
    return "".join(result)


def stick_nodes(group):
    return [node for node in group if local_name(node) in ("line", "path")]


def stick_xs(node):
    if local_name(node) == "line":
        return [number(node, "x1"), number(node, "x2")]
    points = path_points(node.get("d"))
    if not points:
        raise ContractError(f"{node.getparent().get('id')}: empty card stick path")
    return [x for x, _ in points]


def set_stick_x(node, value):
    if local_name(node) == "line":
        node.set("x1", f"{value:.3f}")
        node.set("x2", f"{value:.3f}")
    else:
        node.set("d", rewrite_path_x(node.get("d"), value))


def canonicalize_svg(data):
    if not isinstance(data, dict):
        raise ContractError("data.json must contain an object")
    if data.get("column") not in ("single", "double"):
        raise ContractError("column must be single or double")
    expected_width = 8.3 if data["column"] == "single" else 17.1
    if abs(float(data.get("width_cm", 0))-expected_width) > .05:
        raise ContractError("width_cm does not match column")
    samples = data.get("samples")
    if not isinstance(samples, list) or not samples:
        raise ContractError("samples must be a non-empty array")
    for i, sample in enumerate(samples, 1):
        if not isinstance(sample.get("name"), str) or not sample["name"]:
            raise ContractError(f"sample {i}: invalid name")
        xs, ys = sample.get("two_theta"), sample.get("intensity")
        if not isinstance(xs, list) or not isinstance(ys, list) or len(xs) != len(ys) or len(xs) < 2:
            raise ContractError(f"sample {i}: two_theta/intensity must be equal-length arrays")
        if not all(isinstance(v, (int,float)) and math.isfinite(v) for v in xs+ys):
            raise ContractError(f"sample {i}: non-finite curve data")
        if xs != sorted(xs) or len(set(xs)) != len(xs):
            raise ContractError(f"sample {i}: two_theta must be strictly increasing")
        if not isinstance(sample.get("peaks"), list) or not sample["peaks"]:
            raise ContractError(f"sample {i}: peaks missing")
        if not all(isinstance(v, (int,float)) and math.isfinite(v) for v in sample["peaks"]):
            raise ContractError(f"sample {i}: invalid peak")
        card = sample.get("card")
        if card is not None:
            if not isinstance(card.get("name"), str) or not isinstance(card.get("two_theta"), list):
                raise ContractError(f"sample {i}: invalid card")
            if not all(isinstance(v, (int,float)) and math.isfinite(v) for v in card["two_theta"]):
                raise ContractError(f"sample {i}: invalid card positions")
            card_intensity = card.get("intensity", [])
            if not isinstance(card_intensity, list) or len(card_intensity) != len(card["two_theta"]):
                raise ContractError(f"sample {i}: card intensity/positions must be equal-length arrays")
            if not all(isinstance(v, (int,float)) and math.isfinite(v) for v in card_intensity):
                raise ContractError(f"sample {i}: invalid card intensity")
    for panel in ("a", "b"):
        limits = (data.get("panels") or {}).get(panel, {}).get("x_range")
        if (not isinstance(limits, list) or len(limits) != 2
                or not all(isinstance(v, (int,float)) and math.isfinite(v) for v in limits)
                or limits[0] >= limits[1]):
            raise ContractError(f"panel {panel}: invalid x_range")
    return data


def read_case(case):
    try:
        data = canonicalize_svg(json.loads((case / "data.json").read_text(encoding="utf-8")))
    except FileNotFoundError as exc:
        raise ContractError(f"missing input: {exc.filename}") from exc
    svg_path = case / "figure.svg"
    if not svg_path.is_file():
        raise ContractError("missing input: figure.svg")
    parser = etree.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=False)
    tree = etree.parse(str(svg_path), parser)
    root = tree.getroot()
    if local_name(root) != "svg":
        raise ContractError("figure.svg root must be svg")
    ids = root.xpath("//@id")
    if len(ids) != len(set(ids)):
        raise ContractError("duplicate SVG id")
    by_id = {node.get("id"): node for node in root.iter() if node.get("id")}
    required = ["panel-a", "panel-b", "xlabel-a", "xlabel-b", "ylabel-a", "ylabel-b"]
    for i in range(1, len(data["samples"])+1):
        required += [f"curve-a{i}", f"curve-b{i}", f"name-{i}", f"legend-{i}", f"leghandle-{i}"]
        required += [f"plabel-{i}-{j}" for j in range(1, len(data["samples"][i-1]["peaks"])+1)]
        if data["samples"][i-1].get("card"):
            required += [f"card-{i}", f"sticks-{i}"]
    missing = [item for item in required if item not in by_id]
    if missing:
        raise ContractError(f"missing required SVG ids: {', '.join(missing)}")
    return data, tree, by_id


def calibrate(by_id, panel):
    points = []
    for k in range(1, 30):
        group = by_id.get(f"xtick-{panel}{k}")
        if group is None:
            break
        raw = text_of(group)
        try:
            value = float(raw)
        except ValueError:
            return None
        points.append((number(first_text(group), "x"), value))
    if len(points) < 2:
        return None
    model_y = robust_affine(points)  # tick value as a function of x
    model_x = robust_affine([(y,x) for x,y in points])  # x as a function of tick value
    if model_y is None or model_x is None:
        return None
    ay, by = model_y
    span = max(y for _,y in points)-min(y for _,y in points)
    tol = max(.045, abs(span)*.0015)
    good_y = affine_inliers(points, model_y, tol)
    if len(good_y) >= 2:
        mx = sum(x for x,_ in good_y)/len(good_y)
        my = sum(y for _,y in good_y)/len(good_y)
        denom = sum((x-mx)**2 for x,_ in good_y)
        if denom > 1e-12:
            ay = sum((x-mx)*(y-my) for x,y in good_y)/denom
            by = my-ay*mx
            model_y = (ay,by)
    ax, bx = model_x
    good_x = affine_inliers([(y,x) for x,y in points], model_x, tol)
    if len(good_x) >= 2:
        mx = sum(y for y,_ in good_x)/len(good_x)
        my = sum(x for _,x in good_x)/len(good_x)
        denom = sum((y-mx)**2 for y,_ in good_x)
        if denom > 1e-12:
            ax = sum((y-mx)*(x-my) for y,x in good_x)/denom
            bx = my-ax*mx
            model_x = (ax,bx)
    index_model = robust_affine([(k,x) for k,(x,_) in enumerate(points,1)])
    return {"points": points, "model_y": model_y, "model_x": model_x, "model_index": index_model,
            "places": decimal_places([y for _,y in points]), "tol": tol}


def calibrations(by_id):
    result = {panel: calibrate(by_id, panel) for panel in ("a", "b")}
    if result["a"] is None:
        raise ContractError("cannot calibrate panel a from at least two numeric xticks")
    return result


def repair(data, tree, by_id):
    issues = {}
    original = {}
    def note(element, problem, fix):
        entry = issues.setdefault(element, {"problem": [], "fix": []})
        entry["problem"].append(problem)
        entry["fix"].append(fix)
    def change_text(element, expected, reason, display=None):
        group = by_id[element]
        actual = text_of(group)
        if actual == expected:
            return
        original.setdefault(element, actual)
        set_text(group, display or expected)
        note(element, f"{reason}：当前为 {actual!r}，与数据/模板要求不一致",
             f"修正为 {display or expected!r}")
    cals = calibrations(by_id)
    ay, by = cals["a"]["model_y"]
    ax, bx = cals["a"]["model_x"]
    panel_ranges = {p: data["panels"][p]["x_range"] for p in ("a", "b")}
    # Tick text and position are corrected only when the other coordinate supplies independent evidence.
    for panel, cal in cals.items():
        if cal is None:
            continue
        places = cal["places"]
        for k, (x, value) in enumerate(cal["points"], 1):
            element = f"xtick-{panel}{k}"
            expected_y = cal["model_y"][0]*x+cal["model_y"][1]
            expected_x = cal["model_x"][0]*value+cal["model_x"][1]
            # Tick x coordinates should be monotonic and evenly spaced in template order.
            # This independent index model distinguishes a moved tick from a wrong label.
            index_x = cal["model_index"][0]*k+cal["model_index"][1] if cal["model_index"] else x
            pos_bad = abs(index_x-x) > max(.5, cal["tol"]*5)
            text_bad = not pos_bad and abs(expected_y-value) > cal["tol"]
            if text_bad:
                change_text(element, format_tick(expected_y, places), "横轴刻度数字与刻度位置不符")
            if pos_bad:
                old = number(first_text(by_id[element]), "x")
                set_x(by_id[element], expected_x)
                note(element, f"横轴刻度位置不符：x={old:.3f}，数值 {value:g} 对应 x={expected_x:.3f}",
                     f"将刻度移至 x={expected_x:.3f}，保留刻度数字")
    # Explicitly swapped axis roles are unambiguous; noncanonical but valid labels are retained.
    for panel in ("a", "b"):
        xlabel, ylabel = f"xlabel-{panel}", f"ylabel-{panel}"
        xtext, ytext = text_of(by_id[xlabel]).lower(), text_of(by_id[ylabel]).lower()
        if "intensity" in xtext and "2θ" not in xtext and "theta" not in xtext:
            change_text(xlabel, "2θ (°)", "横轴标题内容错误")
            change_text(ylabel, "Intensity (a.u.)", "纵轴标题内容错误")
        elif ("intensity" in ytext and "2θ" in xtext) or ("2θ" in ytext and "intensity" not in ytext):
            change_text(xlabel, "2θ (°)", "横轴标题内容错误")
            change_text(ylabel, "Intensity (a.u.)", "纵轴标题内容错误")
        expected_panel = f"({panel})"
        change_text(f"panel-{panel}", expected_panel, "分图编号错误")
    # Sample labels, peaks, cards, legend text and positions.
    peak_offsets = []
    for i, sample in enumerate(data["samples"], 1):
        points = path_points(by_id[f"curve-a{i}"].xpath(".//s:path/@d", namespaces=NS)[0])
        for j, peak in enumerate(sample["peaks"], 1):
            expected = ax*peak+bx
            near = [y for x, y in points if abs(x-expected) <= .8]
            label = first_text(by_id[f"plabel-{i}-{j}"])
            if near and label is not None:
                peak_offsets.append(number(label, "y")-min(near))
    # The public Matplotlib template puts the baseline 1.6 pt above the local peak.
    # Infer the common offset only when it is plausible; otherwise use the template value.
    peak_offset = median(peak_offsets) if peak_offsets else -1.6
    if not (-6 <= peak_offset <= .5):
        peak_offset = -1.6
    for i, sample in enumerate(data["samples"], 1):
        change_text(f"name-{i}", formula_display(sample["name"]), "样品名与 data.json 不一致")
        change_text(f"legend-{i}", formula_display(sample["name"]), "图例样品名与 data.json 不一致")
        name_group = by_id[f"name-{i}"]
        node = first_text(name_group)
        expected_x = ax*panel_ranges["a"][1]+bx
        # Matplotlib leaves a small right inset for sample names; do not "repair" it.
        if node is not None and abs(number(node,"x")-expected_x) > 3.0:
            old = number(node,"x")
            set_x(name_group, expected_x)
            note(f"name-{i}", f"样品名未对齐分图(a)曲线右端：x={old:.3f}，应为 {expected_x:.3f}",
                 f"右端对齐至 x={expected_x:.3f} 并保持右对齐")
        if node is not None and inherited(node, "text-anchor") not in ("end",):
            node.set("text-anchor", "end")
            note(f"name-{i}", "样品名未按模板右对齐", "设置 text-anchor=end")
        for j, peak in enumerate(sample["peaks"], 1):
            element = f"plabel-{i}-{j}"
            change_text(element, f"{peak:.1f}", "峰位标注与 data.json peaks 不一致")
            expected = ax*peak+bx
            node = first_text(by_id[element])
            if node is not None and abs(number(node,"x")-expected) > max(.35, cals["a"]["tol"]*5):
                old = number(node,"x")
                set_x(by_id[element], expected)
                note(element, f"峰位标注位置不符：x={old:.3f}，峰 {peak:g} 对应 x={expected:.3f}",
                     f"移至峰顶对应 x={expected:.3f}")
            points = path_points(by_id[f"curve-a{i}"].xpath(".//s:path/@d", namespaces=NS)[0])
            near = [y for x, y in points if abs(x-expected) <= .8]
            if near and node is not None:
                expected_y = min(near)+peak_offset
                if abs(number(node, "y")-expected_y) > 2.0:
                    old_y = number(node, "y")
                    set_y(by_id[element], expected_y)
                    note(element, f"峰位标注压线或垂直位置不符：y={old_y:.3f}，应为 {expected_y:.3f}",
                         f"移至峰顶上方 y={expected_y:.3f}，保留峰位数字")
        card = sample.get("card")
        if card:
            card_element = f"card-{i}"
            expected_card = formula_display(card["name"])
            actual_card = text_of(by_id[card_element])
            if actual_card != expected_card and unicodedata.normalize("NFKC", actual_card) == unicodedata.normalize("NFKC", card["name"]):
                original.setdefault(card_element, actual_card)
                set_text(by_id[card_element], expected_card)
                note(card_element, "化学式计量数未按期刊要求写成下标，PDF 卡片号应保持正常",
                     f"将化学式排为 {expected_card!r}，卡片号不下标")
            else:
                change_text(card_element, expected_card, "PDF 标准卡片名称/编号与 data.json 不一致")
            if clear_card_subscript(by_id[f"card-{i}"]):
                note(f"card-{i}", "PDF 卡片号被设为下标或字号小于 6 pt，不符合模板要求",
                     "取消卡片号下标并恢复至少 6 pt 字号")
            sticks = by_id[f"sticks-{i}"]
            lines = stick_nodes(sticks)
            if len(lines) != len(card["two_theta"]):
                raise ContractError(f"sticks-{i}: line count does not match card data")
            wrong = []
            wrong_indices = []
            for index, (line, pos) in enumerate(zip(lines, card["two_theta"])):
                expected = ax*pos+bx
                xs = stick_xs(line)
                if any(abs(x-expected) > max(.35, cals["a"]["tol"]*5) for x in xs):
                    wrong.append((xs[0], expected))
                    wrong_indices.append(index)
            if wrong:
                old_values = [round(x,3) for x,_ in wrong]
                new_values = [round(y,3) for _,y in wrong]
                for index in wrong_indices:
                    line = lines[index]
                    pos = card["two_theta"][index]
                    expected = ax*pos+bx
                    set_stick_x(line, expected)
                note(f"sticks-{i}", f"卡片竖线坐标与 card.two_theta 不符：{old_values}",
                     f"按卡片数据重设为 {new_values}；其余竖线保持不变")
    # Resolve sample colors by unique mode across independent occurrences.
    for i in range(1, len(data["samples"])+1):
        ids = [f"curve-a{i}", f"curve-b{i}", f"name-{i}", f"leghandle-{i}"]
        if f"sticks-{i}" in by_id:
            ids.append(f"sticks-{i}")
        if f"card-{i}" in by_id:
            ids.append(f"card-{i}")
        votes = []
        for element in ids:
            stroke = element.startswith(("curve", "sticks", "leghandle"))
            color = color_of(by_id[element], stroke=stroke)
            if color not in ("none", "currentcolor", "inherit"):
                votes.append(color)
        counts = Counter(votes)
        if not counts:
            continue
        ranked = counts.most_common()
        if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
            continue  # no unique data-independent canonical color
        canonical = ranked[0][0]
        for element in ids:
            stroke = element.startswith(("curve", "sticks", "leghandle"))
            if color_of(by_id[element], stroke=stroke) != canonical:
                old = color_of(by_id[element], stroke=stroke)
                set_color(by_id[element], canonical, stroke=stroke)
                note(element, f"同一样品的曲线/图例/卡片颜色不一致：当前 {old}，多数一致色为 {canonical}",
                     f"统一为 {canonical}，保留曲线路径与坐标")
    # Font range applies to ordinary labels; explicit subscripts may be smaller.
    for element, group in by_id.items():
        if local_name(group) != "g":
            continue
        text = first_text(group)
        if text is None or text.xpath(".//s:tspan[@baseline-shift='sub']", namespaces=NS):
            continue
        size = font_pt(group)
        if size < 6-1e-6 or size > 8+1e-6:
            target = 8 if element.startswith("panel-") else 7
            set_font_pt(group, target)
            note(element, f"文字字号 {size:g} pt 超出模板允许的 6–8 pt", f"设置为 {target} pt，不改动文字内容和位置")
    return issues


def parse_color(value, default=(0,0,0,255)):
    value = normalized_color(value)
    if value == "none":
        return None
    if re.fullmatch(r"#[0-9a-f]{6}", value):
        return tuple(int(value[k:k+2],16) for k in (1,3,5))+(255,)
    return default


def transform_point(x, y, transform):
    # The reference template uses translate/rotate only. Matrix is also supported.
    for kind, args in reversed(transform):
        if kind == "translate":
            x += args[0] if args else 0
            y += args[1] if len(args)>1 else 0
        elif kind == "rotate" and len(args)>=3:
            angle,cx,cy = args[:3]
            rad = math.radians(angle)
            dx,dy = x-cx,y-cy
            x,y = cx+dx*math.cos(rad)-dy*math.sin(rad), cy+dx*math.sin(rad)+dy*math.cos(rad)
        elif kind == "matrix" and len(args)==6:
            a,b,c,d,e,f = args
            x,y = a*x+c*y+e, b*x+d*y+f
    return x,y


def parse_transform(raw):
    result = []
    for name, body in re.findall(r"([A-Za-z]+)\s*\(([^)]*)\)", raw or ""):
        args = [float(v) for v in re.findall(r"[-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?", body)]
        result.append((name,args))
    return result


def font_path():
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/Library/Fonts/Arial.ttf",
    ]
    return next((p for p in candidates if Path(p).is_file()), None)


def path_points(raw):
    tokens = re.findall(r"[A-Za-z]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?", raw or "")
    points, i, cmd = [], 0, None
    x = y = 0.0
    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]; i += 1
        if cmd in ("M","L"):
            if i+1 >= len(tokens): break
            x,y = float(tokens[i]),float(tokens[i+1]); i += 2
            points.append((x,y))
            if cmd == "M": cmd = "L"
        elif cmd in ("H","V"):
            if i >= len(tokens): break
            if cmd == "H": x = float(tokens[i])
            else: y = float(tokens[i])
            i += 1; points.append((x,y))
        elif cmd in ("Z","z"):
            if points: points.append(points[0])
            cmd = None
        elif cmd in ("C","S","Q","T","A"):
            # Approximate curves by their endpoint; template polylines do not use these.
            count = {"C":6,"S":4,"Q":4,"T":2,"A":7}[cmd]
            if i+count >= len(tokens): break
            x,y = float(tokens[i+count-2]),float(tokens[i+count-1]); i += count
            points.append((x,y))
        else:
            i += 1
    return points


class TinyRenderer:
    """Render only geometry used by the declared XRD template, without network/deps."""
    def __init__(self, svg_path, dpi=300):
        parser = etree.XMLParser(resolve_entities=False, no_network=True)
        self.root = etree.parse(str(svg_path), parser).getroot()
        vb = [float(v) for v in re.findall(r"[-+]?[0-9.]+", self.root.get("viewBox",""))]
        if len(vb)!=4: raise ContractError("SVG viewBox required for PNG export")
        self.vx,self.vy,self.vw,self.vh = vb
        self.width_cm = physical_width_cm(self.root)
        self.pixel_width = max(1, round(self.width_cm/2.54*dpi))
        self.pixel_height = max(1, round(self.vh*self.pixel_width/self.vw))
        self.sx,self.sy = self.pixel_width/self.vw,self.pixel_height/self.vh
        self.image = Image.new("RGB",(self.pixel_width,self.pixel_height),"white")
        self.draw = ImageDraw.Draw(self.image,"RGBA")
        self.dpi = dpi

    def render_node(self,node,parent_style=None,parent_transform=None):
        if local_name(node) in ("defs","metadata","title","desc","clipPath","mask"): return
        style = dict(parent_style or {})
        own = style_map(node); style.update(own)
        transform = list(parent_transform or [])+parse_transform(node.get("transform"))
        tag = local_name(node)
        def pt(x,y): return transform_point(x,y,transform)
        def scaled(points): return [(x*self.sx,y*self.sy) for x,y in points]
        stroke = parse_color(style.get("stroke","none"))
        fill = parse_color(style.get("fill","black"))
        opacity = float(style.get("opacity","1") or 1)
        if opacity < 1:
            if stroke: stroke = stroke[:3]+(round(stroke[3]*opacity),)
            if fill: fill = fill[:3]+(round(fill[3]*opacity),)
        width = max(1,round(float(re.match(r"[-+0-9.]+",style.get("stroke-width","1")).group())*self.sx))
        if tag == "rect":
            x,y = pt(number(node,"x"),number(node,"y")); x2,y2=pt(number(node,"x")+number(node,"width"),number(node,"y")+number(node,"height"))
            box=(min(x,x2)*self.sx,min(y,y2)*self.sy,max(x,x2)*self.sx,max(y,y2)*self.sy)
            if fill: self.draw.rectangle(box,fill=fill)
            if stroke: self.draw.rectangle(box,outline=stroke,width=width)
        elif tag == "line":
            pts=scaled([pt(number(node,"x1"),number(node,"y1")),pt(number(node,"x2"),number(node,"y2"))])
            if stroke: self.draw.line(pts,fill=stroke,width=width)
        elif tag in ("path","polyline","polygon"):
            raw = node.get("d") if tag=="path" else node.get("points")
            points=path_points(raw)
            if len(points)>=2:
                pts=scaled([pt(x,y) for x,y in points])
                if tag=="polygon" and fill: self.draw.polygon(pts,fill=fill)
                if stroke: self.draw.line(pts,fill=stroke,width=width,joint="curve")
        elif tag == "circle":
            cx,cy=pt(number(node,"cx"),number(node,"cy")); rx=number(node,"r")*self.sx; ry=number(node,"r")*self.sy
            box=(cx*self.sx-rx,cy*self.sy-ry,cx*self.sx+rx,cy*self.sy+ry)
            if fill:self.draw.ellipse(box,fill=fill)
            if stroke:self.draw.ellipse(box,outline=stroke,width=width)
        elif tag == "text":
            content="".join(node.itertext())
            if not content.strip(): return
            size=max(1,round(font_pt(node)*self.sx))
            font=ImageFont.truetype(font_path(),size) if font_path() else ImageFont.load_default()
            x,y=pt(number(node,"x"),number(node,"y"))
            anchor={"start":"la","middle":"ma","end":"ra"}.get(style.get("text-anchor","start"),"la")
            fill=parse_color(style.get("fill","black")) or (0,0,0,255)
            # Rotated text is rasterized separately to keep its own baseline.
            rotate=next((args[0] for name,args in transform if name=="rotate"),0)
            if abs(rotate)>1e-6:
                layer=Image.new("RGBA",(max(1,round(self.draw.textlength(content,font=font))+12),round(size*1.7)+8),(0,0,0,0))
                draw_text_runs(ImageDraw.Draw(layer),(6,size+2),content,font,fill,"ls")
                layer=layer.rotate(-rotate,expand=True,resample=Image.Resampling.BICUBIC)
                self.image.paste(layer,(round(x*self.sx-layer.width/2),round(y*self.sy-layer.height/2)),layer)
            else:
                draw_text_runs(self.draw,(x*self.sx,y*self.sy),content,font,fill,anchor)
        for child in node:
            if isinstance(child.tag,str): self.render_node(child,style,transform)

    def render(self,path):
        self.render_node(self.root)
        self.image.save(path,dpi=(self.dpi,self.dpi),optimize=True)
        return self.image


def draw_text_runs(draw, xy, content, font, fill, anchor="la"):
    """Draw Unicode subscripts with a smaller baseline-shifted fallback font."""
    reverse = {chr(v):chr(k) for k,v in SUBSCRIPTS.items()}
    runs=[]
    for char in content:
        kind="sub" if char in reverse else "normal"
        if runs and runs[-1][0]==kind:
            runs[-1][1]+=char
        else:
            runs.append([kind,char])
    size=font.size
    measured=[]
    for kind,text in runs:
        if kind == "sub":
            text = "".join(reverse.get(char, char) for char in text)
        runfont=ImageFont.truetype(font_path(),max(1,round(size*.72))) if kind=="sub" and font_path() else font
        measured.append((kind,text,runfont,draw.textlength(text,font=runfont)))
    total=sum(item[3] for item in measured)
    x,y=xy
    if anchor.startswith("m"): x-=total/2
    elif anchor.startswith("r"): x-=total
    baseline={"a":"s","m":"s","s":"s"}.get(anchor[-1],"s")
    for kind,text,runfont,width in measured:
        draw.text((x,y+(size*.18 if kind=="sub" else 0)),text,font=runfont,fill=fill,anchor="l"+baseline)
        x+=width
    return total


def png_info(path):
    with Image.open(path) as image:
        dpi=image.info.get("dpi",(0,0))
        return image.size, float(dpi[0]), float(dpi[1])


def physical_width_cm(root):
    raw = root.get("width", "")
    match = re.match(r"\s*([0-9.]+)\s*(cm|mm|in|pt|px)?", raw)
    if not match:
        raise ContractError("SVG width must have a physical unit")
    value = float(match.group(1))
    unit = match.group(2) or "px"
    return value*{"cm": 1, "mm": .1, "in": 2.54, "pt": 2.54/72, "px": 2.54/96}[unit]


def render_with_pymupdf(svg_path, png_path, dpi=300):
    """Same SVG export path as the supplied reference tool, available offline."""
    import pymupdf
    data = Path(svg_path).read_text(encoding="utf-8").replace("<svg ", '<svg stroke-linejoin="round" ', 1)
    page = pymupdf.open(stream=data.encode("utf-8"), filetype="svg")[0]
    pixmap = page.get_pixmap(dpi=dpi, alpha=False)
    pixmap.set_dpi(dpi, dpi)
    pixmap.save(str(png_path))


def image_difference(a_path,b_path):
    with Image.open(a_path) as a, Image.open(b_path) as b:
        a=a.convert("RGB"); b=b.convert("RGB")
        if a.size!=b.size: b=b.resize(a.size,Image.Resampling.BILINEAR)
        stat=ImageStat.Stat(ImageChops.difference(a,b))
        return sum(stat.mean)/3/255


def export_png(case, output_svg, output_png):
    tool=case/"tools"/"svg2png.py"
    used="reference-tool"
    if tool.is_file():
        try:
            proc=subprocess.run([sys.executable,"-X","utf8",str(tool),str(output_svg),str(output_png),"300"],
                                stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=45,check=False)
            if proc.returncode!=0: raise RuntimeError(proc.stderr.decode("utf-8","replace")[-500:])
            png_info(output_png)
        except Exception:
            try:
                render_with_pymupdf(output_svg, output_png, 300)
                used="pymupdf-fallback"
            except Exception:
                used="pillow-template-fallback"
                TinyRenderer(output_svg,300).render(output_png)
    else:
        try:
            render_with_pymupdf(output_svg, output_png, 300)
            used="pymupdf-fallback"
        except Exception:
            used="pillow-template-fallback"
            TinyRenderer(output_svg,300).render(output_png)
    # Guarantee required DPI metadata even if a reference exporter omits it.
    with Image.open(output_png) as image:
        image.load()
        image.save(output_png,dpi=(300,300),optimize=True)
    return used


def repair_package(case, output):
    data,tree,by_id=read_case(case)
    original_ids=tree.xpath("//@id")
    curve_paths={key: tuple(node.get("d") for node in by_id[key].xpath(".//s:path",namespaces=NS))
                 for key in by_id if re.fullmatch(r"curve-[ab]\d+",key)}
    issues=repair(data,tree,by_id)
    output.mkdir(parents=True,exist_ok=True)
    svg_path=output/"figure.svg"
    tree.write(str(svg_path),encoding="UTF-8",xml_declaration=True,pretty_print=False)
    # PNG defect assessment uses the original package, before replacing the export.
    original_png=case/"figure.png"
    png_bad=False
    details=[]
    if not original_png.is_file():
        png_bad=True; details.append("缺少输入 figure.png")
    else:
        try:
            (w,h),xdpi,ydpi=png_info(original_png)
            if xdpi<299.9 or ydpi<299.9:
                png_bad=True; details.append(f"原 PNG dpi=({xdpi:g},{ydpi:g}) 低于 300")
            target_w=round(data["width_cm"]/2.54*300)
            if abs(w-target_w)>2:
                png_bad=True; details.append(f"原 PNG 像素宽度 {w} 与 300 dpi/宽度 {data['width_cm']} cm 不符")
            # Compare content only at the required resolution. A low-DPI PNG is
            # already a single, unambiguous figure.png defect; resizing it would
            # create false content mismatches from antialiasing alone.
            if not png_bad and (case/"tools"/"svg2png.py").is_file():
                with tempfile.TemporaryDirectory(prefix="xrd-png-audit-") as tmp:
                    original_render=Path(tmp)/"original.png"
                    render_with_pymupdf(case/"figure.svg", original_render, 300)
                    difference=image_difference(original_png,original_render)
                    if difference>.003:
                        png_bad=True; details.append(f"原 PNG 与输入 SVG 渲染内容不一致（归一化平均差 {difference:.3f}）")
        except Exception as exc:
            png_bad=True; details.append(f"原 PNG 无法核验：{exc}")
    renderer=export_png(case,svg_path,output/"figure.png")
    if png_bad:
        issues["figure.png"]={"problem":["；".join(details)],"fix":["以 300 dpi 从修复后的 figure.svg 重新导出，并写入正确 dpi 元数据"]}
    # Internal output gate: never silently drop IDs or rewrite scientific curve geometry.
    result_tree=etree.parse(str(svg_path))
    if result_tree.xpath("//@id")!=original_ids:
        raise ContractError("postcondition failed: SVG IDs/order changed")
    result_by_id={n.get("id"):n for n in result_tree.getroot().iter() if n.get("id")}
    for key,paths in curve_paths.items():
        if tuple(n.get("d") for n in result_by_id[key].xpath(".//s:path",namespaces=NS))!=paths:
            raise ContractError(f"postcondition failed: curve geometry changed: {key}")
    report=[{"element":element,"problem":"；".join(values["problem"]),"fix":"；".join(values["fix"])}
            for element,values in sorted(issues.items(),key=lambda item:([int(p) if p.isdigit() else p for p in re.split(r'(\d+)',item[0])]))]
    (output/"issues.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return report


def validate_result(case,output,report):
    data,tree,by_id=read_case(case)
    result_tree=etree.parse(str(output/"figure.svg"))
    if result_tree.xpath("//@id")!=tree.xpath("//@id"):
        raise ContractError("result IDs differ from input")
    for key in by_id:
        if re.fullmatch(r"curve-[ab]\d+",key):
            a=[n.get("d") for n in by_id[key].xpath(".//s:path",namespaces=NS)]
            b=[n.get("d") for n in result_tree.xpath(f"//*[@id='{key}']//s:path",namespaces=NS)]
            if a!=b: raise ContractError(f"result curve changed: {key}")
    loaded=json.loads((output/"issues.json").read_text(encoding="utf-8"))
    if loaded!=report or not isinstance(loaded,list): raise ContractError("issues report mismatch")
    for item in loaded:
        if set(item)!={"element","problem","fix"} or not all(isinstance(v,str) and v for v in item.values()):
            raise ContractError("invalid issues item")
    (w,h),xdpi,ydpi=png_info(output/"figure.png")
    if xdpi<299.9 or ydpi<299.9: raise ContractError("output PNG dpi below 300")
    target=round(data["width_cm"]/2.54*300)
    if abs(w-target)>2: raise ContractError("output PNG width/dpi does not match width_cm")
    if (case/"tools"/"svg2png.py").is_file():
        with tempfile.TemporaryDirectory(prefix="xrd-png-gate-") as tmp:
            check=Path(tmp)/"check.png"
            render_with_pymupdf(output/"figure.svg", check, 300)
            if image_difference(output/"figure.png", check)>.01:
                raise ContractError("output PNG is not consistent with output SVG")
    # Idempotence is an exact XML/JSON check; PNG bytes are checked by the regression runner.
    return True

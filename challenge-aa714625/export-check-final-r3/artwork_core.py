"""Deterministic artwork normalization, export, and file-backed preflight.

Only the libraries allowed by the challenge are used. No external converters.
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import io
import json
import math
import os
import re
import sys
import tempfile
import warnings
from pathlib import Path

import numpy as np
from PIL import Image

PT_PER_INCH = 72.0
MM_PER_INCH = 25.4
MB = 1024 * 1024
FORMATS = {"TIFF": {".tif", ".tiff"}, "PDF": {".pdf"}, "EPS": {".eps"}}
REQUIRED = ("journal", "file_name", "format", "width_mm", "max_height_mm", "dpi",
            "color_mode", "compression", "transparency_allowed", "fonts",
            "min_line_width_pt", "max_file_size_mb")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_config(path: Path) -> dict:
    cfg = json.loads(path.read_text(encoding="utf-8"))
    missing = [key for key in REQUIRED if key not in cfg]
    if missing:
        raise ValueError(f"missing requirement fields: {missing}")
    fmt = str(cfg["format"]).upper()
    cfg["format"] = fmt
    if fmt not in FORMATS:
        raise ValueError("format must be TIFF, PDF, or EPS")
    name = Path(cfg["file_name"])
    if name.name != cfg["file_name"] or name.suffix.lower() not in FORMATS[fmt]:
        raise ValueError("file_name must be a basename with extension matching format")
    for key in ("width_mm", "max_height_mm", "dpi", "max_file_size_mb"):
        value = float(cfg[key])
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"{key} must be finite and positive")
    if not 300 <= float(cfg["dpi"]) <= 1200:
        raise ValueError("dpi must be between 300 and 1200")
    if cfg["color_mode"] not in ("RGB", "CMYK", "Grayscale", None):
        raise ValueError("color_mode must be RGB, CMYK, Grayscale, or null")
    if fmt == "TIFF" and cfg["color_mode"] not in ("RGB", "CMYK", "Grayscale"):
        raise ValueError("TIFF requires RGB, CMYK, or Grayscale")
    if cfg["compression"] not in ("LZW", None):
        raise ValueError("compression must be LZW or null")
    if cfg["fonts"] not in ("embed", "outline", None):
        raise ValueError("fonts must be embed, outline, or null")
    if fmt != "TIFF" and cfg["fonts"] not in ("embed", "outline"):
        raise ValueError("PDF/EPS require fonts=embed or fonts=outline")
    if fmt != "TIFF" and cfg["min_line_width_pt"] is None:
        raise ValueError("PDF/EPS require a positive min_line_width_pt")
    if cfg["min_line_width_pt"] is not None and float(cfg["min_line_width_pt"]) <= 0:
        raise ValueError("min_line_width_pt must be positive or null")
    if not isinstance(cfg["transparency_allowed"], bool):
        raise ValueError("transparency_allowed must be boolean")
    return cfg


def rgba_on_white(rgba) -> tuple[float, float, float, float]:
    rgba = np.asarray(rgba, dtype=float)
    if rgba.shape[-1] == 3:
        rgba = np.append(rgba, 1.0)
    alpha = np.clip(rgba[..., 3:4], 0.0, 1.0)
    rgb = np.clip(rgba[..., :3], 0.0, 1.0) * alpha + (1.0 - alpha)
    return tuple(rgb.reshape(-1)[:3]) + (1.0,)


def set_artist_color(artist, kind: str, white: bool = True, alpha: float | None = None) -> None:
    from matplotlib.colors import to_rgba
    for attr in (kind + "color", kind + "colors"):
        if not hasattr(artist, "get_" + attr):
            continue
        try:
            value = getattr(artist, "get_" + attr)()
        except Exception:
            continue
        if value is None:
            continue
        if isinstance(value, str):
            rgba = to_rgba(value)
            if alpha is not None:
                rgba = rgba[:3] + (rgba[3] * alpha,)
            if rgba[3] < 1.0 and white:
                try:
                    getattr(artist, "set_" + attr)(rgba_on_white(rgba))
                except (ValueError, TypeError, AttributeError):
                    pass
            continue
        arr = np.asarray(value, dtype=float)
        if arr.size == 0:
            continue
        if alpha is not None and arr.shape[-1] == 4:
            arr = arr.copy()
            arr[..., 3] *= alpha
        converted = np.array([rgba_on_white(v) if white else tuple(v) for v in arr.reshape(-1, 4)]) if arr.shape[-1] == 4 else arr
        converted = converted.reshape(arr.shape)
        try:
            getattr(artist, "set_" + attr)(converted)
        except (ValueError, TypeError, AttributeError):
            pass


def flatten_alpha(fig, preserve: bool) -> None:
    """Composite each artist's RGBA over white, never simply discard alpha."""
    if preserve:
        fig.patch.set_alpha(1.0)
        for ax in fig.axes:
            ax.patch.set_alpha(1.0)
        return
    for artist in fig.findobj():
        # Images can contain an explicit alpha plane as well as artist alpha.
        artist_alpha = artist.get_alpha() if hasattr(artist, "get_alpha") else None
        if hasattr(artist, "get_array") and hasattr(artist, "set_data") and hasattr(artist, "get_cmap"):
            try:
                arr = np.ma.asarray(artist.get_array())
                if arr.ndim == 2:
                    rgba = np.ma.asarray(artist.to_rgba(arr) if artist_alpha is None
                                         else artist.to_rgba(arr, alpha=artist_alpha)).filled(1.0)
                    if np.any(rgba[..., 3] < 1.0):
                        artist.set_data(rgba[..., :3] * rgba[..., 3:4] + (1 - rgba[..., 3:4]))
                        artist.set_cmap(None)
                elif arr.ndim == 3 and arr.shape[-1] in (3, 4):
                    raw = np.ma.asarray(arr)
                    scale = 255.0 if raw.dtype.kind in "ui" and raw.size and float(raw.max()) > 1.0 else 1.0
                    rgb = np.ma.clip(raw[..., :3] / scale, 0, 1)
                    if arr.shape[-1] == 3:
                        rgba = np.ma.concatenate([rgb, np.ones(raw.shape[:-1] + (1,))], axis=-1)
                    else:
                        alpha = np.ma.clip(raw[..., 3:4] / scale, 0, 1)
                        if artist_alpha is not None:
                            alpha = alpha * artist_alpha
                        rgba = np.ma.concatenate([rgb, alpha], axis=-1)
                    rgba = rgba.filled(1.0)
                    flat = rgba[..., :3] * rgba[..., 3:4] + (1 - rgba[..., 3:4])
                    artist.set_data(flat)
                    artist.set_cmap(None)
                artist.set_alpha(None)
                artist.set_interpolation("none")
            except Exception:
                pass
        for attr in ("alpha",):
            if hasattr(artist, "get_" + attr) and hasattr(artist, "set_" + attr):
                try:
                    if artist.get_alpha() is not None:
                        artist.set_alpha(None)
                except Exception:
                    pass
        for kind in ("face", "edge", ""):
            set_artist_color(artist, kind, alpha=artist_alpha)
    fig.patch.set_facecolor("white")
    fig.patch.set_alpha(1.0)
    # Colorbar solids are created before layout but are not always reached by
    # Figure.findobj until draw time. Normalize their inherited alpha explicitly.
    for ax in fig.axes:
        colorbar = getattr(ax, "_colorbar", None)
        if colorbar is None or not hasattr(colorbar, "solids"):
            continue
        solids = colorbar.solids
        alpha = solids.get_alpha()
        try:
            if alpha is not None and alpha < 1:
                arr = np.ma.asarray(solids.get_array())
                rgba = np.ma.asarray(solids.to_rgba(arr, alpha=alpha)).filled(1.0)
                solids.set_array(rgba[..., :3] * rgba[..., 3:4] + (1 - rgba[..., 3:4]))
                solids.set_cmap(None)
                solids.set_alpha(None)
        except Exception:
            pass
    for ax in fig.axes:
        ax.patch.set_facecolor("white")
        ax.patch.set_alpha(1.0)


def thicken_strokes(fig, minimum: float) -> None:
    if minimum is None:
        return
    for artist in fig.findobj():
        # Container collections expose get_linewidths rather than get_linewidth.
        if hasattr(artist, "get_linewidths") and hasattr(artist, "set_linewidths"):
            try:
                widths = np.asarray(artist.get_linewidths(), dtype=float)
                widths[widths < minimum] = minimum
                artist.set_linewidths(widths)
            except Exception:
                pass
        for attr in ("linewidth", "linewidths"):
            if hasattr(artist, "get_" + attr) and hasattr(artist, "set_" + attr):
                try:
                    value = np.asarray(getattr(artist, "get_" + attr)(), dtype=float)
                    getattr(artist, "set_" + attr)(np.maximum(value, minimum))
                except Exception:
                    pass


def _tick_label_visibility(fig) -> dict[int, bool]:
    """Map tick labels to visibility using tick locations, not padded text anchors."""
    visibility = {}
    for ax in fig.axes:
        for axis, limits in ((ax.xaxis, ax.get_xlim()), (ax.yaxis, ax.get_ylim())):
            lower, upper = sorted(map(float, limits))
            tolerance = 1e-12 * max(1.0, abs(lower), abs(upper))
            for tick in list(axis.get_major_ticks()) + list(axis.get_minor_ticks()):
                try:
                    location = float(tick.get_loc())
                    visible = tick.get_visible() and lower - tolerance <= location <= upper + tolerance
                except Exception:
                    # If a custom Tick cannot be inspected, preserve its text rather
                    # than silently dropping potentially visible content.
                    visible = True
                for text in (tick.label1, tick.label2):
                    visibility[id(text)] = visible
    return visibility


def _text_outside(fig, renderer) -> list:
    import matplotlib.text as mtext
    box = fig.bbox
    outside = []
    tick_labels = _tick_label_visibility(fig)
    for text in fig.findobj(mtext.Text):
        if not text.get_visible() or not text.get_text().strip():
            continue
        try:
            if not tick_labels.get(id(text), True):
                # Locators may retain ticks outside the view interval. Their labels
                # are not drawn and therefore cannot be clipped by the canvas.
                continue
            extent = text.get_window_extent(renderer)
            # A tiny tolerance only covers floating point, not visible clipping.
            if extent.x0 < box.x0 - 0.5 or extent.y0 < box.y0 - 0.5 or extent.x1 > box.x1 + 0.5 or extent.y1 > box.y1 + 0.5:
                outside.append(text)
        except Exception:
            continue
    return outside


def fit_figure(fig, max_height_inches: float | None = None) -> None:
    """Resize and relayout without removing any text or axis label."""
    import matplotlib
    matplotlib.rcParams.update({"figure.autolayout": False, "savefig.bbox": None,
                                "figure.constrained_layout.use": False})
    for _ in range(5):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                fig.tight_layout(pad=0.7)
            except Exception:
                pass
        fig.canvas.draw()
        outside = _text_outside(fig, fig.canvas.get_renderer())
        if not outside:
            break
        changed = False
        if max_height_inches is not None and fig.get_size_inches()[1] < max_height_inches * 0.98:
            width, height = fig.get_size_inches()
            fig.set_size_inches(width, min(max_height_inches, height * 1.08), forward=True)
            changed = True
        for text in outside:
            size = text.get_fontsize()
            if size > 4.0:
                text.set_fontsize(max(4.0, size * 0.82))
                changed = True
        if not changed:
            break
    fig.canvas.draw()
    remaining = _text_outside(fig, fig.canvas.get_renderer())
    if remaining:
        raise ValueError(f"{len(remaining)} text objects remain outside canvas after layout")


def outline_text(fig) -> None:
    """Replace every visible Text with equivalent glyph paths for EPS/PDF outline mode."""
    from matplotlib.patches import PathPatch
    from matplotlib.textpath import TextPath
    from matplotlib.transforms import Affine2D
    import matplotlib.text as mtext
    fig.canvas.draw()
    texts = [t for t in fig.findobj(mtext.Text) if t.get_visible() and t.get_text().strip()]
    tick_labels = _tick_label_visibility(fig)
    for text in texts:
        size = text.get_fontsize()
        prop = text.get_fontproperties()
        renderer = fig.canvas.get_renderer()
        if not tick_labels.get(id(text), True):
            text.set_visible(False)
            continue
        _, lines, _ = text._get_layout(renderer)
        anchor = text.get_transform().transform(text.get_position())
        rotation = Affine2D().rotate_deg(text.get_rotation())
        for item in lines:
            # Legacy: (line, size, x, y); Matplotlib 3.11: (line, size, (x, y)).
            if len(item) == 4:
                line, _, x, y = item
            elif len(item) == 3 and len(item[2]) == 2:
                line, _, (x, y) = item
            else:
                raise ValueError(f"unsupported Matplotlib text layout record: {item!r}")
            if not line:
                continue
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    path = TextPath((0, 0), line, size=size, prop=prop, usetex=text.get_usetex())
            except Exception as exc:
                raise ValueError(f"cannot outline text {line!r}: {exc}") from exc
            if path.vertices.size == 0:
                raise ValueError(f"empty glyph outline for {line!r}")
            path = path.transformed(Affine2D().scale(fig.dpi / PT_PER_INCH) + rotation +
                                    Affine2D().translate(anchor[0] + x, anchor[1] + y))
            patch = PathPatch(path, facecolor=text.get_color(), edgecolor="none",
                              linewidth=0, alpha=text.get_alpha(), zorder=text.get_zorder(),
                              transform=Affine2D().scale(PT_PER_INCH / fig.dpi), clip_on=False)
            fig.add_artist(patch)
        text.set_visible(False)


def load_figure(script: Path):
    import matplotlib
    matplotlib.use("Agg", force=True)
    import matplotlib.pyplot as plt
    # Capture rcParams after the user's import-time mutations, then neutralize them.
    module_name = "user_artwork_" + hashlib.sha256(str(script).encode()).hexdigest()[:10]
    sys.path.insert(0, str(script.parent))
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            spec = importlib.util.spec_from_file_location(module_name, script)
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)
        if not callable(getattr(module, "make_figure", None)):
            raise ValueError("plotting script must define make_figure()")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            fig = module.make_figure()
    finally:
        sys.path.pop(0)
    from matplotlib.figure import Figure
    if not isinstance(fig, Figure):
        raise ValueError("make_figure() must return a matplotlib Figure")
    # Keep font family/size, but override destructive import-time export settings.
    matplotlib.rcParams.update({"backend": "Agg", "font.family": "sans-serif",
                                "font.sans-serif": ["DejaVu Sans"], "pdf.fonttype": 42,
                                "ps.fonttype": 42, "ps.usedistiller": False,
                                "text.usetex": False, "savefig.bbox": None,
                                "savefig.pad_inches": 0.0, "figure.dpi": 100,
                                "image.composite_image": False})
    return fig


def prepare_figure(fig, cfg: dict) -> None:
    import matplotlib
    original_w, original_h = fig.get_size_inches()
    width = float(cfg["width_mm"]) / MM_PER_INCH
    height = min(original_h / original_w * width, float(cfg["max_height_mm"]) / MM_PER_INCH)
    fig.set_size_inches(width, height, forward=True)
    fig.set_dpi(float(cfg["dpi"]) if cfg["format"] == "TIFF" else 100)
    matplotlib.rcParams["savefig.dpi"] = float(cfg["dpi"])
    matplotlib.rcParams["pdf.fonttype"] = 42
    matplotlib.rcParams["ps.fonttype"] = 42
    flatten_alpha(fig, bool(cfg["transparency_allowed"]))
    thicken_strokes(fig, cfg["min_line_width_pt"] if cfg["format"] != "TIFF" else None)
    fit_figure(fig, float(cfg["max_height_mm"]) / MM_PER_INCH)
    if cfg["format"] != "TIFF" and cfg["fonts"] == "outline":
        outline_text(fig)


def _pdf_metadata():
    # Fixed timestamps make independent runs byte-identical.
    return {"Title": "", "Author": "", "Subject": "", "Keywords": "",
            "Creator": "export_artwork.py", "Producer": "matplotlib",
            "CreationDate": None, "ModDate": None}


def remove_opaque_pdf_soft_masks(path: Path) -> None:
    """Matplotlib emits all-opaque SMask streams; journals prohibit any soft mask.

    Remove only masks whose every decoded sample is 255. Non-opaque masks remain
    visible to the preflight and therefore fail rather than being hidden.
    """
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DictionaryObject, IndirectObject, NameObject
    reader = PdfReader(path)
    writer = PdfWriter()
    writer.clone_document_from_reader(reader)
    seen = set()

    def walk(resources):
        resources = resources.get_object() if isinstance(resources, IndirectObject) else resources
        if not isinstance(resources, DictionaryObject) or id(resources) in seen:
            return
        seen.add(id(resources))
        xobjects = resources.get("/XObject")
        if xobjects is not None:
            for ref in xobjects.get_object().values():
                obj = ref.get_object() if isinstance(ref, IndirectObject) else ref
                if not isinstance(obj, DictionaryObject):
                    continue
                if obj.get("/Subtype") == NameObject("/Image") and "/SMask" in obj:
                    mask = obj["/SMask"].get_object()
                    if set(mask.get_data()) <= {255}:
                        del obj[NameObject("/SMask")]
                elif obj.get("/Subtype") == NameObject("/Form"):
                    walk(obj.get("/Resources"))

    for page in writer.pages:
        walk(page.get("/Resources"))
    buffer = io.BytesIO()
    writer.write(buffer)
    path.write_bytes(buffer.getvalue())


def export_file(fig, cfg: dict, output: Path) -> None:
    fmt = cfg["format"]
    if fmt == "TIFF":
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=int(cfg["dpi"]), facecolor="white",
                    edgecolor="white", bbox_inches=None, pad_inches=0,
                    transparent=False, metadata={"Software": "export_artwork.py"})
        buf.seek(0)
        image = Image.open(buf)
        image.load()
        if cfg["color_mode"] == "CMYK":
            image = image.convert("CMYK")
        elif cfg["color_mode"] == "Grayscale":
            image = image.convert("L")
        else:
            image = image.convert("RGB")
        options = {"dpi": (int(cfg["dpi"]), int(cfg["dpi"]))}
        if cfg["compression"] == "LZW":
            options["compression"] = "tiff_lzw"
        image.save(output, format="TIFF", **options)
        return
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fig.savefig(output, format=fmt.lower(), dpi=int(cfg["dpi"]),
                    facecolor="white", edgecolor="white", bbox_inches=None,
                    pad_inches=0, transparent=False, metadata=_pdf_metadata())
    if fmt == "PDF":
        remove_opaque_pdf_soft_masks(output)
    if fmt == "EPS":
        # Matplotlib inserts wall-clock CreationDate; fixed value is reproducible.
        raw = output.read_bytes()
        raw = re.sub(rb"%%CreationDate: .*", b"%%CreationDate: Thu Jan 01 00:00:00 1970", raw)
        output.write_bytes(raw)


def _tiff_measure(path: Path) -> dict:
    from PIL import TiffImagePlugin
    with Image.open(path) as image:
        image.load()
        tags = image.tag_v2
        dpi = image.info.get("dpi")
        if not isinstance(dpi, tuple):
            dpi = (dpi, dpi)
        mode = {"RGB": "RGB", "CMYK": "CMYK", "L": "Grayscale"}.get(image.mode, image.mode)
        # Pillow reports LZW as 'tiff_lzw' in TIFF tag 259.
        compression = {1: "null", 5: "LZW", 8: "Adobe Deflate", 32773: "PackBits"}.get(int(tags.get(259, 1)), "unknown")
        return {"width_mm": image.width / float(dpi[0]) * MM_PER_INCH,
                "height_mm": image.height / float(dpi[1]) * MM_PER_INCH,
                "dpi": float(dpi[0]), "dpi_y": float(dpi[1]),
                "pixels": [image.width, image.height], "color_mode": mode,
                "compression": compression, "transparency": "alpha" if "transparency" in image.info else "none",
                "frames": getattr(image, "n_frames", 1), "decoded": True}


def _eps_measure(path: Path) -> dict:
    raw = path.read_bytes()
    text = raw.decode("latin1", errors="replace")
    match = re.search(r"%%HiResBoundingBox:\s+([\d.eE+-]+)\s+([\d.eE+-]+)\s+([\d.eE+-]+)\s+([\d.eE+-]+)", text)
    if not match:
        raise ValueError("EPS lacks HiResBoundingBox")
    x0, y0, x1, y1 = map(float, match.groups())
    # Track current line width and count only actual stroke operators, not fill-only w=0.
    widths = []
    current = 1.0
    for token in re.findall(r"(?<![\w.])(\d*\.?\d+(?:[eE][+-]?\d+)?)\s+(?:w|setlinewidth)\b|\b([Ss]|B\*?)", text):
        if token[0]:
            current = float(token[0])
        elif token[1]:
            widths.append(current)
    embedded = "%%!PS-TrueTypeFont" in text or "%%!PS-Type1Font" in text
    has_text = bool(re.search(r"\b(?:Tj|TJ|show|glyphshow)\b", text))
    # Matplotlib emits PostScript colorimage with an explicit image matrix.
    bitmaps = []
    cursor = 0
    scale_x = scale_y = 1.0
    stack = []
    for match in re.finditer(r"(\d+)\s+(\d+)\s+(\d+)\s*\[\s*([^\]]+)\]\s*\{\s*currentfile\s+.*?\b(?:colorimage|image)\b", text, re.S):
        width, height = int(match.group(1)), int(match.group(2))
        matrix = [float(v) for v in match.group(4).split()]
        # The image matrix maps pixels to the current user space. Matplotlib
        # commonly wraps it in a concat matrix, so using the image matrix alone
        # reports a fictitious 72 dpi. Track gsave/grestore and scale changes in
        # the drawing commands preceding this image to recover physical placement.
        segment = text[cursor:match.start()]
        number = r"[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?"
        events = re.compile(
            rf"\b(gsave|grestore)\b|\[\s*({number}(?:\s+{number}){{5}})\s*\]\s*concat\b|"
            rf"(?<![\w.])({number})\s+({number})\s+scale\b"
        )
        for event in events.finditer(segment):
            if event.group(1) == "gsave":
                stack.append((scale_x, scale_y))
            elif event.group(1) == "grestore":
                if stack:
                    scale_x, scale_y = stack.pop()
            elif event.group(2):
                values = [float(v) for v in event.group(2).split()]
                scale_x *= math.hypot(values[0], values[1])
                scale_y *= math.hypot(values[2], values[3])
            elif event.group(3):
                scale_x *= abs(float(event.group(3)))
                scale_y *= abs(float(event.group(4)))
        width_pt = abs(matrix[0]) / width * scale_x
        height_pt = abs(matrix[3]) / height * scale_y
        bitmaps.append({"pixels": [width, height], "width_pt": width_pt,
                        "height_pt": height_pt,
                        "dpi_x": width / width_pt * PT_PER_INCH if width_pt else None,
                        "dpi_y": height / height_pt * PT_PER_INCH if height_pt else None})
        cursor = match.end()
    return {"width_mm": (x1 - x0) / PT_PER_INCH * MM_PER_INCH,
            "height_mm": (y1 - y0) / PT_PER_INCH * MM_PER_INCH,
            "min_line_width_pt": min(widths) if widths else None,
            "fonts": "embedded-TrueType" if embedded else "none",
            "text_operators": has_text, "bitmaps": bitmaps,
            "transparency": "alpha" if re.search(r"/SMask\b|/ca\s+0?\.\d+|/CA\s+0?\.\d+", text) else "none"}


def _pdf_fonts(page) -> dict:
    from pypdf import PdfReader
    from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject
    # Walk the existing document's page resources.
    seen, embedded, types, names = set(), [], [], []

    def deref(obj):
        return obj.get_object() if isinstance(obj, IndirectObject) else obj

    def walk(resources):
        resources = deref(resources)
        if not isinstance(resources, DictionaryObject) or id(resources) in seen:
            return
        seen.add(id(resources))
        fonts = deref(resources.get("/Font", {}))
        if isinstance(fonts, DictionaryObject):
            for name, ref in fonts.items():
                font = deref(ref)
                if not isinstance(font, DictionaryObject):
                    continue
                key = (name, font.get("/BaseFont"))
                if key in names:
                    continue
                names.append(key)
                subtype = str(font.get("/Subtype"))
                types.append(subtype)
                descriptors = []
                if "/FontDescriptor" in font:
                    descriptors.append(font["/FontDescriptor"])
                if "/DescendantFonts" in font:
                    for descendant in font["/DescendantFonts"]:
                        d = deref(descendant)
                        if isinstance(d, DictionaryObject) and "/FontDescriptor" in d:
                            descriptors.append(d["/FontDescriptor"])
                for descriptor in descriptors:
                    descriptor = deref(descriptor)
                    if isinstance(descriptor, DictionaryObject) and any(k in descriptor for k in ("/FontFile", "/FontFile2", "/FontFile3")):
                        embedded.append(subtype)
        xobjects = deref(resources.get("/XObject", {}))
        if isinstance(xobjects, DictionaryObject):
            for ref in xobjects.values():
                obj = deref(ref)
                if isinstance(obj, DictionaryObject) and obj.get("/Subtype") == "/Form":
                    walk(obj.get("/Resources"))

    walk(page.get("/Resources"))
    return {"embedded": bool(embedded), "types": sorted(set(types)),
            "font_count": len(names), "has_text": bool(page.extract_text().strip())}


def _pdf_measure(path: Path) -> dict:
    import pymupdf
    from pypdf import PdfReader
    from pypdf.generic import DictionaryObject, IndirectObject
    reader = PdfReader(path)
    pages = reader.pages
    if len(pages) != 1:
        raise ValueError(f"PDF has {len(pages)} pages, expected exactly one")
    doc = pymupdf.open(path)
    if len(doc) != 1:
        raise ValueError("PyMuPDF and pypdf disagree on PDF page count")
    page = doc[0]
    rect = page.rect
    widths = []
    has_alpha = False
    for drawing in page.get_drawings():
        if drawing.get("color") is not None or drawing.get("type") in ("s", "fs"):
            width = drawing.get("width")
            if width is not None:
                widths.append(float(width))
        if (drawing.get("fill_opacity") not in (None, 1.0) or drawing.get("stroke_opacity") not in (None, 1.0)):
            has_alpha = True
    bitmaps = []
    for info in page.get_image_info(xrefs=True):
        x0, y0, x1, y1 = info["bbox"]
        physical_w_pt, physical_h_pt = x1 - x0, y1 - y0
        if physical_w_pt <= 0 or physical_h_pt <= 0:
            continue
        bitmaps.append({"pixels": [int(info["width"]), int(info["height"])],
                        "dpi_x": info["width"] / physical_w_pt * PT_PER_INCH,
                        "dpi_y": info["height"] / physical_h_pt * PT_PER_INCH})
    resources = pages[0].get("/Resources")
    ext = resources.get("/ExtGState") if isinstance(resources, DictionaryObject) else None
    if ext is not None:
        ext = ext.get_object()
        for ref in ext.values():
            state = ref.get_object() if isinstance(ref, IndirectObject) else ref
            for key in ("/ca", "/CA"):
                if key in state and float(state[key]) < 1.0:
                    has_alpha = True
            if "/SMask" in state:
                has_alpha = True
    for info in page.get_image_info(xrefs=True):
        xref = info.get("xref", 0)
        if xref and doc.extract_image(xref).get("smask", 0):
            has_alpha = True
    # Rendering catches corrupt streams, missing images, and invalid operators.
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(1, 1), alpha=False)
    result = {"width_mm": rect.width / PT_PER_INCH * MM_PER_INCH,
              "height_mm": rect.height / PT_PER_INCH * MM_PER_INCH,
              "min_line_width_pt": min(widths) if widths else None,
              "bitmaps": bitmaps, "transparency": "alpha" if has_alpha else "none",
              "fonts": _pdf_fonts(pages[0]), "pages": len(pages), "render_pixels": [pixmap.width, pixmap.height],
              "decoded": True}
    doc.close()
    return result


def measure_file(path: Path, cfg: dict) -> dict:
    raw = path.read_bytes()
    fmt = cfg["format"]
    if fmt == "TIFF":
        if not (raw.startswith(b"II*\x00") or raw.startswith(b"MM\x00*")):
            raise ValueError("file is not a TIFF")
        m = _tiff_measure(path)
    elif fmt == "PDF":
        if not raw.startswith(b"%PDF-"):
            raise ValueError("file is not a PDF")
        m = _pdf_measure(path)
    else:
        if not raw.startswith(b"%!PS-Adobe") or b"EPSF" not in raw[:100]:
            raise ValueError("file is not an EPS")
        m = _eps_measure(path)
    m["format"] = fmt
    m["file_size_mb"] = len(raw) / MB
    return m


def _check(required, measured, passed):
    return {"required": required, "measured": measured, "pass": bool(passed)}


def build_preflight(path: Path, cfg: dict) -> dict:
    m = measure_file(path, cfg)
    checks = {}
    checks["format"] = _check(cfg["format"], m["format"], m["format"] == cfg["format"])
    checks["width_mm"] = _check(cfg["width_mm"], round(m["width_mm"], 6), abs(m["width_mm"] - cfg["width_mm"]) <= 0.5)
    checks["height_mm"] = _check(f'<= {cfg["max_height_mm"]}', round(m["height_mm"], 6), m["height_mm"] <= float(cfg["max_height_mm"]) + 0.01)
    checks["file_size_mb"] = _check(f'<= {cfg["max_file_size_mb"]}', round(m["file_size_mb"], 6), m["file_size_mb"] <= float(cfg["max_file_size_mb"]))
    if cfg["format"] == "TIFF":
        checks["dpi"] = _check(cfg["dpi"], m["dpi"], m["dpi"] == cfg["dpi"] and m["dpi_y"] == cfg["dpi"])
        checks["color_mode"] = _check(cfg["color_mode"], m["color_mode"], m["color_mode"] == cfg["color_mode"])
        if cfg["compression"] == "LZW":
            checks["compression"] = _check("LZW", m["compression"], m["compression"] == "LZW")
    else:
        if cfg["fonts"] == "embed":
            if cfg["format"] == "PDF":
                f = m["fonts"]
                passed = f["embedded"] and bool(f["font_count"]) and "/Type3" not in f["types"] and f["has_text"]
                measured = "embedded TrueType" if passed else json.dumps(f, sort_keys=True)
            else:
                passed = m["fonts"] == "embedded-TrueType" and m["text_operators"]
                measured = m["fonts"] if passed else "not embedded or no text"
        else:
            passed = (m["fonts"]["font_count"] == 0 and not m["fonts"]["has_text"]) if cfg["format"] == "PDF" else (m["fonts"] == "none" and not m["text_operators"])
            measured = "outlined, no fonts/text" if passed else "font/text remains"
        checks["fonts"] = _check(cfg["fonts"], measured, passed)
        checks["min_line_width_pt"] = _check(f'>= {cfg["min_line_width_pt"]}', m["min_line_width_pt"],
                                             m["min_line_width_pt"] is not None and m["min_line_width_pt"] + 1e-6 >= float(cfg["min_line_width_pt"]))
        if cfg["format"] in ("PDF", "EPS") and m["bitmaps"]:
            effective = min(min(b["dpi_x"], b["dpi_y"]) for b in m["bitmaps"]
                            if b.get("dpi_x") is not None and b.get("dpi_y") is not None)
            checks["dpi"] = _check(cfg["dpi"], round(effective, 3), effective + 0.5 >= float(cfg["dpi"]))
    if not cfg["transparency_allowed"]:
        checks["transparency"] = _check("none", m["transparency"], m["transparency"] == "none")
    # Evidence is intentionally retained separately from the required checks.
    evidence = {k: v for k, v in m.items() if k not in ("format", "width_mm", "height_mm", "file_size_mb")}
    return {"file": cfg["file_name"], "checks": checks,
            "all_pass": all(item["pass"] for item in checks.values()),
            "measurement": evidence}

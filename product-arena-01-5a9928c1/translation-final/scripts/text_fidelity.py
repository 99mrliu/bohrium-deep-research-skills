#!/usr/bin/env python3
"""Shared deterministic text normalization for translation fidelity checks.

Only Python's standard library is used. These helpers normalize typographic
equivalence; they never translate, paraphrase, or rewrite source evidence.
"""

from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal, InvalidOperation
from typing import List, Sequence, Tuple

_SUPERSCRIPT = str.maketrans({
    "⁰": "^0", "¹": "^1", "²": "^2", "³": "^3", "⁴": "^4",
    "⁵": "^5", "⁶": "^6", "⁷": "^7", "⁸": "^8", "⁹": "^9",
    "⁺": "^+", "⁻": "^-",
})
_SUBSCRIPT = str.maketrans({
    "₀": "_0", "₁": "_1", "₂": "_2", "₃": "_3", "₄": "_4",
    "₅": "_5", "₆": "_6", "₇": "_7", "₈": "_8", "₉": "_9",
    "₊": "_+", "₋": "_-",
})
_ABBREVIATION_RE = re.compile(
    r"(?i)\b(?:e\.g\.|i\.e\.|et\s+al\.|fig\.|eq\.|ref\.|no\.|vs\.|"
    r"dr\.|mr\.|mrs\.|ms\.|prof\.|approx\.|cf\.)"
)
_CLOSING = set("\"'”’）)]】}")
_INLINE_FORMULA_RE = re.compile(
    r"\$\$(.+?)\$\$|(?<!\\)\$(.+?)\$(?!\\)|\\\((.+?)\\\)|\\\[(.+?)\\\]",
    re.DOTALL,
)


def split_sentences(text: str) -> List[str]:
    """Split English/Chinese sentences while keeping terminal punctuation.

    Decimals, URLs, common abbreviations, and closing quotes do not create
    false boundaries. A block without terminal punctuation remains one
    sentence so cross-page continuation blocks are not silently dropped.
    """
    if not text or not text.strip():
        return []
    protected = _ABBREVIATION_RE.sub(lambda match: match.group(0).replace(".", "\ue000"), text)
    sentences: List[str] = []
    start = 0
    index = 0
    while index < len(protected):
        char = protected[index]
        boundary = False
        end = index + 1
        if char in "。！？":
            boundary = True
        elif char in ".!?":
            while end < len(protected) and protected[end] in _CLOSING:
                end += 1
            if end == len(protected) or protected[end].isspace():
                prefix = protected[start:index + 1].strip()
                label = re.match(r"^(?:figure|fig\.?|table|图|表)\s*\d+\.$", prefix, re.IGNORECASE)
                initial = re.match(r"^(?:\[\d+\]\s*)?(?:[A-Z]\.|[A-Z][a-z]\.)$", prefix)
                next_nonspace = protected[end:].lstrip()[:1]
                if label or (initial and next_nonspace.isupper()):
                    boundary = False
                else:
                    boundary = True
        if boundary:
            piece = protected[start:end].strip().replace("\ue000", ".")
            if piece:
                sentences.append(piece)
            start = end
            index = end
            continue
        index += 1
    tail = protected[start:].strip().replace("\ue000", ".")
    if tail:
        sentences.append(tail)
    return sentences


def sentence_records(text: str, unit_id: str) -> List[dict]:
    return [
        {"sentence_id": f"{unit_id}:s{index:02d}", "text": sentence}
        for index, sentence in enumerate(split_sentences(text), start=1)
    ]


def normalize_unicode_math(text: str) -> str:
    """Normalize common Unicode/LaTeX typographic math equivalents."""
    value = text.translate(_SUPERSCRIPT).translate(_SUBSCRIPT)
    replacements = {
        "−": "-", "–": "-", "—": "-", "﹣": "-", "－": "-",
        "×": "*", "·": "*", "⋅": "*", "÷": "/",
        "≤": "<=", "≥": ">=", "≠": "!=",
        "\\times": "*", "\\cdot": "*", "\\div": "/",
        "\\mu": "µ", "\\mathrm": "", "\\operatorname": "",
    }
    for old, new in replacements.items():
        value = value.replace(old, new)
    value = re.sub(r"\\(?:left|right|big|Big|bigl|bigr)\b", "", value)
    value = value.replace("\\(", "").replace("\\)", "").replace("\\[", "").replace("\\]", "")
    value = value.replace("$", "")
    return value


def normalized_formula_body(text: str) -> str:
    value = normalize_unicode_math(text)
    value = re.sub(r"\s*\(\d+(?:\.\d+)*\)\s*$", "", value)
    return "".join(value.split())


def canonical_citation(token: str) -> str:
    value = re.sub(r"\s+", "", token)
    return value.replace("–", "-").replace("—", "-").replace("−", "-")


def canonical_number(token: str) -> str:
    value = re.sub(r"\s+", "", token).replace(",", "").replace("−", "-").replace("–", "-")
    value = value.replace("＋", "+").replace("－", "-")
    try:
        number = Decimal(value)
    except InvalidOperation:
        return value
    if number == 0:
        return "0"
    return format(number.normalize(), "f")


def canonical_unit(token: str) -> str:
    value = normalize_unicode_math(token)
    value = re.sub(r"\s+", "", value)
    value = re.sub(r"([A-Za-zµμ%‰]+)\^-1", r"/\1", value)
    return value


def inline_formula_tokens(text: str) -> Tuple[Counter[str], List[str], List[Tuple[int, int]]]:
    tokens: List[str] = []
    spans: List[Tuple[int, int]] = []
    for match in _INLINE_FORMULA_RE.finditer(text):
        raw = next(group for group in match.groups() if group is not None)
        tokens.append(normalized_formula_body(raw))
        spans.append(match.span())
    return Counter(tokens), tokens, spans


def sentence_alignment_pairs(
    source_sentences: Sequence[dict], target_sentences: Sequence[str], alignment: Sequence[dict],
) -> List[dict]:
    """Expand a validated compact mapping into inspectable sentence pairs."""
    source_by_id = {item["sentence_id"]: item["text"] for item in source_sentences}
    pairs: List[dict] = []
    for mapping in alignment:
        target_indexes = mapping.get("target_sentence_indexes", [])
        target_text = " ".join(target_sentences[index - 1] for index in target_indexes)
        for source_id in mapping.get("source_sentence_ids", []):
            pairs.append({
                "source_sentence_id": source_id,
                "source": source_by_id.get(source_id, "[未知源句]"),
                "target_sentence_indexes": list(target_indexes),
                "translation": target_text,
            })
    return pairs

#!/usr/bin/env python3
"""Conservative dimensional parser for numeric witnesses; no unit conversion."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Dict, Iterable, List, Tuple

BASE = ("m", "kg", "s", "A", "K", "mol", "cd")
Dimension = Tuple[int, ...]


class UnitError(ValueError):
    pass


def _vec(values: Iterable[int]) -> Dimension:
    items = list(values)
    if len(items) != len(BASE):
        raise UnitError("internal dimension vector has wrong length")
    return tuple(items)


ZERO = _vec([0] * len(BASE))
ALIASES: Dict[str, Dimension] = {
    "1": ZERO, "": ZERO, "dimensionless": ZERO,
    "m": _vec([1, 0, 0, 0, 0, 0, 0]), "g": _vec([0, 1, 0, 0, 0, 0, 0]),
    "kg": _vec([0, 1, 0, 0, 0, 0, 0]), "s": _vec([0, 0, 1, 0, 0, 0, 0]),
    "A": _vec([0, 0, 0, 1, 0, 0, 0]), "K": _vec([0, 0, 0, 0, 1, 0, 0]),
    "mol": _vec([0, 0, 0, 0, 0, 1, 0]), "cd": _vec([0, 0, 0, 0, 0, 0, 1]),
    # M denotes molar concentration (mol/L); prefixes change scale, not dimension.
    "M": _vec([-3, 0, 0, 0, 0, 1, 0]),
    "Hz": _vec([0, 0, -1, 0, 0, 0, 0]), "N": _vec([1, 1, -2, 0, 0, 0, 0]),
    "J": _vec([2, 1, -2, 0, 0, 0, 0]), "W": _vec([2, 1, -3, 0, 0, 0, 0]),
    "Pa": _vec([-1, 1, -2, 0, 0, 0, 0]), "V": _vec([2, 1, -3, -1, 0, 0, 0]),
    "C": _vec([0, 0, 1, 1, 0, 0, 0]), "Ω": _vec([2, 1, -3, -2, 0, 0, 0]),
    "ohm": _vec([2, 1, -3, -2, 0, 0, 0]), "S": _vec([-2, -1, 3, 2, 0, 0, 0]),
    "F": _vec([-2, -1, 4, 2, 0, 0, 0]), "T": _vec([0, 1, -2, -1, 0, 0, 0]),
    "Wb": _vec([2, 1, -2, -1, 0, 0, 0]), "H": _vec([2, 1, -2, -2, 0, 0, 0]),
    "lm": _vec([0, 0, 0, 0, 0, 0, 1]), "lx": _vec([-2, 0, 0, 0, 0, 0, 1]),
    "Bq": _vec([0, 0, -1, 0, 0, 0, 0]), "Gy": _vec([2, 0, -2, 0, 0, 0, 0]),
    "Sv": _vec([2, 0, -2, 0, 0, 0, 0]), "kat": _vec([0, 0, -1, 0, 0, 1, 0]),
    "L": _vec([3, 0, 0, 0, 0, 0, 0]), "l": _vec([3, 0, 0, 0, 0, 0, 0]),
    "min": _vec([0, 0, 1, 0, 0, 0, 0]), "h": _vec([0, 0, 1, 0, 0, 0, 0]),
    "day": _vec([0, 0, 1, 0, 0, 0, 0]), "eV": _vec([2, 1, -2, 0, 0, 0, 0]),
    "rad": ZERO, "sr": ZERO, "%": ZERO,
}
SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
# Recognition only: dimensional checks deliberately ignore prefix scale factors.
SI_PREFIXES = ("da", "T", "G", "M", "k", "h", "d", "c", "m", "µ", "μ", "u", "n", "p", "f", "a")


def symbol_dimension(token: str) -> Dimension:
    if token in ALIASES:
        return ALIASES[token]
    for prefix in SI_PREFIXES:
        if token.startswith(prefix) and token[len(prefix):] in ALIASES:
            return ALIASES[token[len(prefix):]]
    raise UnitError("unknown unit symbol: " + token)


def add(left: Dimension, right: Dimension) -> Dimension:
    return _vec(a + b for a, b in zip(left, right))


def sub(left: Dimension, right: Dimension) -> Dimension:
    return _vec(a - b for a, b in zip(left, right))


def mul(left: Dimension, right: Dimension) -> Dimension:
    return add(left, right)


def div(left: Dimension, right: Dimension) -> Dimension:
    return sub(left, right)


def power(value: Dimension, exponent: int) -> Dimension:
    return _vec(item * exponent for item in value)


def format_dimension(value: Dimension) -> str:
    if value == ZERO:
        return "1"
    parts = []
    for name, exponent in zip(BASE, value):
        if exponent:
            parts.append(name if exponent == 1 else "%s^%d" % (name, exponent))
    return " ".join(parts)


def parse_unit(value: str) -> Dimension:
    if not isinstance(value, str) or not value.strip():
        raise UnitError("unit must be a non-empty string")
    text = value.strip().translate(SUPERSCRIPTS)
    text = text.replace("·", "*").replace("⋅", "*").replace("×", "*")
    text = re.sub(r"\bper\b", "/", text, flags=re.I)
    text = re.sub(r"\s*([*/])\s*", r"\1", text)
    text = re.sub(r"(?<=[A-Za-z%Ωµμ])\s+(?=[A-Za-z%Ωµμ(])", "*", text)
    text = re.sub(r"\s+", "", text)
    tokens = re.findall(r"[A-Za-z%Ωµμ]+|\d+|[*/^()+-]", text)
    if "".join(tokens) != text:
        raise UnitError("unsupported unit syntax: " + value)
    index = 0

    def peek() -> str:
        return tokens[index] if index < len(tokens) else ""

    def take() -> str:
        nonlocal index
        if index >= len(tokens):
            raise UnitError("unexpected end of unit: " + value)
        token = tokens[index]
        index += 1
        return token

    def atom() -> Dimension:
        token = take()
        if token == "(":
            result = expression()
            if take() != ")":
                raise UnitError("unclosed unit parenthesis: " + value)
        elif re.fullmatch(r"\d+", token):
            result = ZERO
        else:
            result = symbol_dimension(token)
        if peek() == "^":
            take()
            sign = 1
            if peek() in {"+", "-"}:
                sign = -1 if take() == "-" else 1
            exponent_text = take()
            if not re.fullmatch(r"\d+", exponent_text):
                raise UnitError("unit exponent must be an integer: " + value)
            result = power(result, sign * int(exponent_text))
        return result

    def product() -> Dimension:
        result = atom()
        while peek() in {"*", "/"}:
            operator = take()
            right = atom()
            result = mul(result, right) if operator == "*" else div(result, right)
        return result

    def expression() -> Dimension:
        result = product()
        while peek() in {"+", "-"}:
            operator = take()
            right = product()
            if result != right:
                raise UnitError("units can only be added or subtracted when dimensions match")
            result = right
        return result

    result = expression()
    if index != len(tokens):
        raise UnitError("unsupported unit expression: " + value)
    return result

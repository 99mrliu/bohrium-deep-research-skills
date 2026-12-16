#!/usr/bin/env python3
"""Small, dependency-free exact expression engine used by check_derivation.py.

Expressions are zero-forms: ``a - b`` represents the claim ``a = b``.  Exact
arithmetic uses Fraction and sparse polynomials.  exp/log/sqrt subexpressions
are opaque atomic symbols; the engine never rewrites their mathematics.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple, Union

MAX_EXPRESSION_CHARS = 10000
MAX_TOKENS = 2000
MAX_POWER = 64
MAX_TERMS = 20000
MAX_PRODUCT_WORK = 2000000
MAX_DEPTH = 100

Monomial = Tuple[Tuple[str, int], ...]
Polynomial = Dict[Monomial, Fraction]
Number = Union[Fraction, float]
Node = Tuple


class ExpressionError(ValueError):
    """Invalid, unsupported, or excessively expensive expression."""


class EvaluationError(ValueError):
    """A numeric sample cannot be evaluated."""


_TOKEN = re.compile(
    r"(?P<SPACE>\s+)|"
    r"(?P<NUMBER>(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)|"
    r"(?P<IDENT>[A-Za-z_][A-Za-z0-9_]*)|"
    r"(?P<OP>[+\-*/^(),])"
)
_FUNCTIONS = {"exp", "log", "sqrt"}


def tokenize(text: str) -> List[Tuple[str, str, int]]:
    if not isinstance(text, str) or not text.strip():
        raise ExpressionError("expression must be a non-empty string")
    if len(text) > MAX_EXPRESSION_CHARS:
        raise ExpressionError("expression exceeds character limit")
    tokens: List[Tuple[str, str, int]] = []
    pos = 0
    while pos < len(text):
        match = _TOKEN.match(text, pos)
        if not match:
            raise ExpressionError("unexpected character at offset %d" % pos)
        kind = match.lastgroup or ""
        value = match.group()
        if kind != "SPACE":
            tokens.append((kind, value, pos))
        pos = match.end()
    if len(tokens) > MAX_TOKENS:
        raise ExpressionError("expression exceeds token limit")
    tokens.append(("EOF", "", len(text)))
    return tokens


class Parser:
    def __init__(self, text: str):
        self.tokens = tokenize(text)
        self.index = 0
        self.depth = 0

    def current(self) -> Tuple[str, str, int]:
        return self.tokens[self.index]

    def accept(self, value: str) -> bool:
        if self.current()[1] == value:
            self.index += 1
            return True
        return False

    def expect(self, value: str) -> None:
        if not self.accept(value):
            raise ExpressionError(
                "expected %r at offset %d" % (value, self.current()[2])
            )

    def parse(self) -> Node:
        node = self.parse_sum()
        if self.current()[0] != "EOF":
            raise ExpressionError("unexpected token at offset %d" % self.current()[2])
        return node

    def parse_sum(self) -> Node:
        node = self.parse_product()
        while self.current()[1] in ("+", "-"):
            op = self.current()[1]
            self.index += 1
            node = ("bin", op, node, self.parse_product())
        return node

    def parse_product(self) -> Node:
        node = self.parse_unary()
        while self.current()[1] in ("*", "/"):
            op = self.current()[1]
            self.index += 1
            node = ("bin", op, node, self.parse_unary())
        return node

    def parse_unary(self) -> Node:
        if self.accept("+"):
            return self.parse_unary()
        if self.accept("-"):
            return ("neg", self.parse_unary())
        return self.parse_power()

    def parse_power(self) -> Node:
        node = self.parse_primary()
        if self.accept("^"):
            kind, value, offset = self.current()
            if kind != "NUMBER":
                raise ExpressionError(
                    "power must be a literal non-negative integer at offset %d" % offset
                )
            self.index += 1
            exponent = Fraction(value)
            if exponent.denominator != 1 or exponent < 0:
                raise ExpressionError("power must be a non-negative integer")
            if exponent > MAX_POWER:
                raise ExpressionError("power exceeds safety limit")
            node = ("bin", "^", node, ("num", exponent))
            if self.current()[1] == "^":
                raise ExpressionError("chained powers are not supported")
        return node

    def parse_primary(self) -> Node:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise ExpressionError("expression nesting exceeds safety limit")
        try:
            kind, value, offset = self.current()
            if kind == "NUMBER":
                self.index += 1
                try:
                    return ("num", Fraction(value))
                except ValueError as exc:
                    raise ExpressionError("invalid number at offset %d" % offset) from exc
            if kind == "IDENT":
                self.index += 1
                if not self.accept("("):
                    return ("sym", value)
                if value not in _FUNCTIONS:
                    raise ExpressionError("unsupported function %r" % value)
                argument = self.parse_sum()
                self.expect(")")
                return ("func", value, argument)
            if self.accept("("):
                node = self.parse_sum()
                self.expect(")")
                return node
            raise ExpressionError("expected a number, identifier, or '(' at offset %d" % offset)
        finally:
            self.depth -= 1


def parse(text: str) -> Node:
    return Parser(text).parse()


def poly_constant(value: Fraction) -> Polynomial:
    return {(): value} if value else {}


def poly_symbol(name: str) -> Polynomial:
    return {((name, 1),): Fraction(1)}


def poly_clean(poly: Polynomial) -> Polynomial:
    return {key: value for key, value in poly.items() if value}


def poly_add(left: Polynomial, right: Polynomial, sign: int = 1) -> Polynomial:
    result = dict(left)
    for monomial, coefficient in right.items():
        result[monomial] = result.get(monomial, Fraction(0)) + sign * coefficient
        if not result[monomial]:
            del result[monomial]
    return result


def poly_neg(poly: Polynomial) -> Polynomial:
    return {key: -value for key, value in poly.items()}


def poly_mul(left: Polynomial, right: Polynomial) -> Polynomial:
    if not left or not right:
        return {}
    if len(left) * len(right) > MAX_PRODUCT_WORK:
        raise ExpressionError("polynomial multiplication exceeds work limit")
    result: Polynomial = {}
    for left_mono, left_coeff in left.items():
        for right_mono, right_coeff in right.items():
            powers = dict(left_mono)
            for name, exponent in right_mono:
                powers[name] = powers.get(name, 0) + exponent
            monomial = tuple(sorted(powers.items()))
            result[monomial] = result.get(monomial, Fraction(0)) + left_coeff * right_coeff
            if not result[monomial]:
                del result[monomial]
    if len(result) > MAX_TERMS:
        raise ExpressionError("polynomial exceeds term limit")
    return result


def poly_pow(poly: Polynomial, exponent: int) -> Polynomial:
    result = poly_constant(Fraction(1))
    base = poly
    while exponent:
        if exponent & 1:
            result = poly_mul(result, base)
        exponent >>= 1
        if exponent:
            base = poly_mul(base, base)
    return result


def coefficient_content(coefficients: Iterable[Fraction]) -> Fraction:
    numerator_gcd = 0
    denominator_lcm = 1
    found = False
    for coefficient in coefficients:
        found = True
        numerator_gcd = math.gcd(numerator_gcd, coefficient.numerator)
        denominator_lcm = (
            denominator_lcm
            * coefficient.denominator
            // math.gcd(denominator_lcm, coefficient.denominator)
        )
    return Fraction(numerator_gcd, denominator_lcm) if found else Fraction(1)


def poly_scale(poly: Polynomial, factor: Fraction) -> Polynomial:
    if not factor:
        raise ExpressionError("internal zero polynomial scale")
    return poly_clean({key: value * factor for key, value in poly.items()})


def monomial_sort_key(monomial: Monomial) -> Tuple[int, Monomial]:
    return (sum(exponent for _, exponent in monomial), monomial)


def polynomial_leading_coefficient(poly: Polynomial) -> Fraction:
    return poly[max(poly, key=monomial_sort_key)]


@dataclass(frozen=True)
class Rational:
    numerator: Polynomial
    denominator: Polynomial


def rational(numerator: Polynomial, denominator: Optional[Polynomial] = None) -> Rational:
    denominator = denominator if denominator is not None else poly_constant(Fraction(1))
    if not denominator:
        raise ExpressionError("exact zero denominator")
    if not numerator:
        return Rational({}, poly_constant(Fraction(1)))
    common = coefficient_content(list(numerator.values()) + list(denominator.values()))
    numerator = poly_scale(numerator, 1 / common)
    denominator = poly_scale(denominator, 1 / common)
    if polynomial_leading_coefficient(denominator) < 0:
        numerator = poly_neg(numerator)
        denominator = poly_neg(denominator)
    return Rational(numerator, denominator)


def rat_constant(value: Fraction) -> Rational:
    return rational(poly_constant(value))


def rat_symbol(name: str) -> Rational:
    return rational(poly_symbol(name))


def rat_add(left: Rational, right: Rational, sign: int = 1) -> Rational:
    numerator = poly_add(
        poly_mul(left.numerator, right.denominator),
        poly_mul(right.numerator, left.denominator),
        sign,
    )
    return rational(numerator, poly_mul(left.denominator, right.denominator))


def rat_mul(left: Rational, right: Rational) -> Rational:
    return rational(
        poly_mul(left.numerator, right.numerator),
        poly_mul(left.denominator, right.denominator),
    )


def rat_div(left: Rational, right: Rational) -> Rational:
    if not right.numerator:
        raise ExpressionError("division by an exact zero expression")
    return rational(
        poly_mul(left.numerator, right.denominator),
        poly_mul(left.denominator, right.numerator),
    )


def rat_pow(value: Rational, exponent: int) -> Rational:
    return rational(
        poly_pow(value.numerator, exponent), poly_pow(value.denominator, exponent)
    )


def poly_string(poly: Polynomial) -> str:
    if not poly:
        return "0"
    pieces: List[str] = []
    for index, monomial in enumerate(sorted(poly, key=monomial_sort_key)):
        coefficient = poly[monomial]
        negative = coefficient < 0
        magnitude = -coefficient if negative else coefficient
        variables = "*".join(
            name if exponent == 1 else "%s^%d" % (name, exponent)
            for name, exponent in monomial
        )
        if variables and magnitude == 1:
            body = variables
        elif variables:
            body = "%s*%s" % (magnitude, variables)
        else:
            body = str(magnitude)
        if index == 0:
            pieces.append(("-" if negative else "") + body)
        else:
            pieces.append((" - " if negative else " + ") + body)
    return "".join(pieces)


def rat_string(value: Rational) -> str:
    if value.denominator == poly_constant(Fraction(1)):
        return poly_string(value.numerator)
    return "(%s)/(%s)" % (
        poly_string(value.numerator),
        poly_string(value.denominator),
    )


def to_rational(node: Node) -> Rational:
    kind = node[0]
    if kind == "num":
        return rat_constant(node[1])
    if kind == "sym":
        return rat_symbol(node[1])
    if kind == "neg":
        value = to_rational(node[1])
        return rational(poly_neg(value.numerator), value.denominator)
    if kind == "func":
        # Deliberately opaque: canonicalizing the argument only gives a stable
        # identity for the same atom; it does not assert function properties.
        argument = rat_string(to_rational(node[2]))
        return rat_symbol("%s(%s)" % (node[1], argument))
    if kind == "bin":
        op = node[1]
        if op == "^":
            return rat_pow(to_rational(node[2]), int(node[3][1]))
        left = to_rational(node[2])
        right = to_rational(node[3])
        if op == "+":
            return rat_add(left, right)
        if op == "-":
            return rat_add(left, right, -1)
        if op == "*":
            return rat_mul(left, right)
        if op == "/":
            return rat_div(left, right)
    raise ExpressionError("unknown expression node")


def normalize(text_or_node: Union[str, Node]) -> Rational:
    return to_rational(parse(text_or_node) if isinstance(text_or_node, str) else text_or_node)


def exact_equal(left: Rational, right: Rational) -> bool:
    if left == right:
        return True
    # Cross multiplication is the exact equality test even when a non-trivial
    # polynomial common factor was not cancelled in the stored pair.
    return poly_mul(left.numerator, right.denominator) == poly_mul(
        right.numerator, left.denominator
    )


def canonical(text_or_node: Union[str, Node]) -> str:
    return rat_string(normalize(text_or_node))


def substitute(node: Node, replacements: Mapping[str, Node]) -> Node:
    kind = node[0]
    if kind == "sym":
        return replacements.get(node[1], node)
    if kind in ("num",):
        return node
    if kind == "neg":
        return ("neg", substitute(node[1], replacements))
    if kind == "func":
        return ("func", node[1], substitute(node[2], replacements))
    if kind == "bin":
        return (
            "bin",
            node[1],
            substitute(node[2], replacements),
            substitute(node[3], replacements),
        )
    raise ExpressionError("unknown expression node")


def symbols(node: Node) -> set:
    kind = node[0]
    if kind == "sym":
        return {node[1]}
    if kind == "num":
        return set()
    if kind == "neg":
        return symbols(node[1])
    if kind == "func":
        return symbols(node[2])
    if kind == "bin":
        return symbols(node[2]) | symbols(node[3])
    return set()


def denominators(node: Node) -> List[Node]:
    """Return syntactic divisors, including nested divisors."""
    kind = node[0]
    if kind in ("num", "sym"):
        return []
    if kind == "neg":
        return denominators(node[1])
    if kind == "func":
        return denominators(node[2])
    if kind == "bin":
        found = denominators(node[2]) + denominators(node[3])
        if node[1] == "/":
            found.append(node[3])
        return found
    return []


def is_constant(value: Rational) -> bool:
    return all(not monomial for monomial in value.numerator) and all(
        not monomial for monomial in value.denominator
    )


def evaluate(node: Node, values: Mapping[str, Fraction]) -> Number:
    kind = node[0]
    if kind == "num":
        return node[1]
    if kind == "sym":
        if node[1] not in values:
            raise EvaluationError("missing numeric value for %s" % node[1])
        return values[node[1]]
    if kind == "neg":
        return -evaluate(node[1], values)
    if kind == "func":
        argument = evaluate(node[2], values)
        try:
            if node[1] == "exp":
                result = math.exp(float(argument))
            elif node[1] == "log":
                if argument <= 0:
                    raise EvaluationError("log domain violation")
                result = math.log(float(argument))
            elif node[1] == "sqrt":
                if argument < 0:
                    raise EvaluationError("sqrt domain violation")
                result = math.sqrt(float(argument))
            else:
                raise EvaluationError("unsupported function")
        except (OverflowError, ValueError) as exc:
            raise EvaluationError("function evaluation failed: %s" % exc) from exc
        if not math.isfinite(result):
            raise EvaluationError("non-finite function value")
        return result
    if kind == "bin":
        op = node[1]
        if op == "^":
            base = evaluate(node[2], values)
            return base ** int(node[3][1])
        left = evaluate(node[2], values)
        right = evaluate(node[3], values)
        if op == "+":
            return left + right
        if op == "-":
            return left - right
        if op == "*":
            return left * right
        if op == "/":
            if right == 0:
                raise EvaluationError("numeric division by zero")
            return left / right
    raise EvaluationError("unknown expression node")


def number_string(value: Number) -> str:
    if isinstance(value, Fraction):
        return str(value)
    if not math.isfinite(value):
        raise EvaluationError("non-finite sample value")
    return repr(value)


def numeric_distance(left: Number, right: Number) -> float:
    difference = float(left - right)
    scale = max(1.0, abs(float(left)), abs(float(right)))
    return abs(difference) / scale

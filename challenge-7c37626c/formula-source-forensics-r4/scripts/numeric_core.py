#!/usr/bin/env python3
"""Evaluate supported publisher MathML with exact rationals and dimensions."""
from __future__ import annotations

from fractions import Fraction
import json
import math
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple
import xml.etree.ElementTree as ET

from forensics_common import local_name
from units import Dimension, UnitError, ZERO, add, div, format_dimension, mul, parse_unit, power, sub


class NumericError(ValueError):
    pass


def _text(node: ET.Element) -> str:
    return "".join(node.itertext()).strip()


def _number(value: Any) -> Fraction:
    if isinstance(value, bool):
        raise NumericError("boolean is not a numeric value")
    try:
        result = Fraction(str(value))
    except (ValueError, ZeroDivisionError) as exc:
        raise NumericError("invalid exact numeric value: %r" % (value,)) from exc
    return result


def _op(value: str) -> str:
    return {"−": "-", "–": "-", "×": "*", "·": "*", "⋅": "*", "⁢": "*",
            "÷": "/", "⁄": "/"}.get(value, value)


def _integer_literal(ast: Any) -> Optional[int]:
    """Return an integer literal, including a unary-minus mrow exponent."""
    if ast[0] == "number" and ast[1].denominator == 1:
        return int(ast[1])
    if ast[0] == "neg":
        value = _integer_literal(ast[1])
        return None if value is None else -value
    return None


def mathml_ast(node: ET.Element) -> Tuple[Any, Set[str]]:
    """Translate a deliberately small, safe MathML subset to an AST."""
    tag = local_name(node.tag)
    kids = list(node)
    if tag == "semantics":
        presentation = [x for x in kids if local_name(x.tag) not in {"annotation", "annotation-xml"}]
        if len(presentation) != 1:
            raise NumericError("semantics must have exactly one presentation child")
        return mathml_ast(presentation[0])
    if tag in {"math", "mrow", "mstyle", "mpadded", "merror"}:
        items: List[Tuple[str, Any]] = []
        symbols: Set[str] = set()
        for child in kids:
            if local_name(child.tag) == "mo":
                operator = _op(_text(child))
                if operator in {"+", "-", "*", "/", "=", "(", ")"}:
                    items.append(("op", operator))
                elif operator in {"<", ">", "≤", "≥", "≠", "≈"}:
                    raise NumericError("relational operator is not a numeric result: " + operator)
                else:
                    raise NumericError("unsupported numeric operator: " + operator)
            elif local_name(child.tag) == "mi" and _text(child) in {"exp", "log", "sqrt", "sin", "cos", "tan"}:
                items.append(("function", _text(child)))
            else:
                ast, used = mathml_ast(child)
                items.append(("operand", ast))
                symbols.update(used)
        return _sequence(items), symbols
    if tag in {"mtable", "mtr", "mtd"}:
        if tag == "mtable" and len(kids) != 1:
            raise NumericError("numeric evaluation supports only a single-row table")
        if tag == "mtr" and len(kids) != 1:
            raise NumericError("numeric evaluation supports only a single-cell table row")
        temporary = ET.Element("mrow")
        temporary.extend(kids)
        return mathml_ast(temporary)
    if tag == "mn":
        return ("number", _number(_text(node))), set()
    if tag == "mi":
        symbol = _text(node)
        if not symbol:
            raise NumericError("empty identifier")
        return ("variable", symbol), {symbol}
    if tag in {"mtext", "ms", "mspace", "none"}:
        raise NumericError("non-numeric MathML node: " + tag)
    if tag == "msub":
        if len(kids) != 2:
            raise NumericError("msub requires two children")
        base, base_symbols = mathml_ast(kids[0])
        subscript, sub_symbols = mathml_ast(kids[1])
        if base[0] != "variable" or subscript[0] not in {"variable", "number"}:
            raise NumericError("unsupported subscript base")
        symbol = base[1] + "_" + str(subscript[1])
        return ("variable", symbol), (base_symbols | (sub_symbols - {base[1], subscript[1]})) | {symbol}
    if tag == "msup":
        if len(kids) != 2:
            raise NumericError("msup requires two children")
        base, symbols = mathml_ast(kids[0])
        exponent_ast, exponent_symbols = mathml_ast(kids[1])
        exponent = _integer_literal(exponent_ast)
        if exponent is None or abs(exponent) > 64:
            raise NumericError("only integer literal exponents with absolute value up to 64 are supported")
        return ("power", base, exponent), symbols | exponent_symbols
    if tag == "msubsup":
        if len(kids) != 3:
            raise NumericError("msubsup requires three children")
        temporary = ET.Element("msub")
        temporary.extend([kids[0], kids[1]])
        combined, symbols = mathml_ast(temporary)
        exponent_ast, exponent_symbols = mathml_ast(kids[2])
        exponent = _integer_literal(exponent_ast)
        if exponent is None or abs(exponent) > 64:
            raise NumericError("only integer literal exponents with absolute value up to 64 are supported")
        return ("power", combined, exponent), symbols | exponent_symbols
    if tag == "mfrac":
        if len(kids) != 2:
            raise NumericError("mfrac requires two children")
        numerator, left_symbols = mathml_ast(kids[0])
        denominator, right_symbols = mathml_ast(kids[1])
        return ("div", numerator, denominator), left_symbols | right_symbols
    if tag == "msqrt":
        if not kids:
            raise NumericError("msqrt requires at least one child")
        if len(kids) == 1:
            child, symbols = mathml_ast(kids[0])
        else:
            temporary = ET.Element("mrow")
            temporary.extend(kids)
            child, symbols = mathml_ast(temporary)
        return ("sqrt", child), symbols
    if tag == "mroot":
        if len(kids) != 2:
            raise NumericError("mroot requires two children")
        child, symbols = mathml_ast(kids[0])
        index, index_symbols = mathml_ast(kids[1])
        if index[0] != "number" or index[1] != 2:
            raise NumericError("only square roots are supported exactly")
        return ("sqrt", child), symbols | index_symbols
    if tag == "mfenced":
        separators = node.get("separators", ",")
        if len(kids) > 1 and separators and not any(local_name(x.tag) == "mo" for x in kids):
            raise NumericError("mfenced sequences are outside the scalar numeric subset")
        temporary = ET.Element("mrow")
        temporary.extend(kids)
        return mathml_ast(temporary)
    raise NumericError("unsupported numeric MathML node: " + tag)


def _sequence(items: List[Tuple[str, Any]]) -> Any:
    equality = [index for index, item in enumerate(items) if item == ("op", "=")]
    if equality:
        if len(equality) != 1:
            raise NumericError("chained equations are not supported")
        index = equality[0]
        return ("eq", _parse(items[:index]), _parse(items[index + 1:]))
    return _parse(items)


def _parse(items: List[Tuple[str, Any]]) -> Any:
    position = 0

    def peek() -> Tuple[str, Any]:
        return items[position] if position < len(items) else ("end", None)

    def take() -> Tuple[str, Any]:
        nonlocal position
        if position >= len(items):
            raise NumericError("unexpected end of formula")
        item = items[position]
        position += 1
        return item

    def primary() -> Any:
        kind, value = take()
        if kind == "operand":
            return value
        if kind == "op" and value == "(":
            result = expression()
            if take() != ("op", ")"):
                raise NumericError("unclosed numeric parenthesis")
            return result
        if kind == "function":
            next_kind, next_value = take()
            if next_kind != "operand":
                raise NumericError("function requires one argument")
            if value == "sqrt":
                return ("sqrt", next_value)
            raise NumericError("function is outside exact rational subset: " + value)
        if kind == "op" and value in {"+", "-"}:
            return ("neg", primary()) if value == "-" else primary()
        raise NumericError("expected operand, found " + repr(value))

    def power_node() -> Any:
        return primary()

    def product() -> Any:
        result = power_node()
        while True:
            kind, value = peek()
            if kind == "op" and value in {"*", "/"}:
                take()
                right = power_node()
                result = ("mul", result, right) if value == "*" else ("div", result, right)
            elif kind in {"operand", "function"} or (kind == "op" and value == "("):
                result = ("mul", result, power_node())
            else:
                break
        return result

    def expression() -> Any:
        result = product()
        while peek() == ("op", "+") or peek() == ("op", "-"):
            operator = take()[1]
            right = product()
            result = ("add", result, right) if operator == "+" else ("sub", result, right)
        return result

    if not items:
        raise NumericError("empty numeric expression")
    result = expression()
    if position != len(items):
        raise NumericError("unparsed numeric tokens remain")
    return result


def _sqrt(value: Fraction) -> Fraction:
    if value < 0:
        raise NumericError("square root of a negative rational")
    numerator = math.isqrt(value.numerator)
    denominator = math.isqrt(value.denominator)
    if numerator * numerator != value.numerator or denominator * denominator != value.denominator:
        raise NumericError("square root is not an exact rational")
    return Fraction(numerator, denominator)


def evaluate(ast: Any, values: Dict[str, Fraction]) -> Fraction:
    kind = ast[0]
    if kind == "number":
        return ast[1]
    if kind == "variable":
        if ast[1] not in values:
            raise NumericError("missing numeric value for " + ast[1])
        return values[ast[1]]
    if kind == "neg":
        return -evaluate(ast[1], values)
    if kind == "add":
        return evaluate(ast[1], values) + evaluate(ast[2], values)
    if kind == "sub":
        return evaluate(ast[1], values) - evaluate(ast[2], values)
    if kind == "mul":
        return evaluate(ast[1], values) * evaluate(ast[2], values)
    if kind == "div":
        denominator = evaluate(ast[2], values)
        if denominator == 0:
            raise NumericError("division by zero")
        return evaluate(ast[1], values) / denominator
    if kind == "power":
        base = evaluate(ast[1], values)
        if base == 0 and ast[2] < 0:
            raise NumericError("zero cannot be raised to a negative power")
        return base ** ast[2]
    if kind == "sqrt":
        return _sqrt(evaluate(ast[1], values))
    if kind == "eq":
        return evaluate(ast[2], values)
    raise NumericError("unsupported AST node: " + kind)


def equation_residual(ast: Any, values: Dict[str, Fraction]) -> Optional[Fraction]:
    if ast[0] != "eq":
        return None
    return evaluate(ast[1], values) - evaluate(ast[2], values)


def dimension(ast: Any, units: Dict[str, Dimension]) -> Dimension:
    kind = ast[0]
    if kind in {"number", "variable"}:
        return ZERO if kind == "number" else units[ast[1]]
    if kind == "neg":
        return dimension(ast[1], units)
    if kind in {"add", "sub"}:
        left, right = dimension(ast[1], units), dimension(ast[2], units)
        if left != right:
            raise NumericError("dimension mismatch in addition/subtraction")
        return left
    if kind == "mul":
        return mul(dimension(ast[1], units), dimension(ast[2], units))
    if kind == "div":
        return div(dimension(ast[1], units), dimension(ast[2], units))
    if kind == "power":
        return power(dimension(ast[1], units), ast[2])
    if kind == "sqrt":
        value = dimension(ast[1], units)
        if any(item % 2 for item in value):
            raise NumericError("square root has non-integral base dimensions")
        return power(value, 0) if all(item == 0 for item in value) else tuple(item // 2 for item in value)
    if kind == "eq":
        left, right = dimension(ast[1], units), dimension(ast[2], units)
        if left != right:
            raise NumericError("equation sides have different dimensions")
        return right
    raise NumericError("unsupported dimension node: " + kind)


def used_variables(ast: Any) -> Set[str]:
    kind = ast[0]
    if kind == "variable":
        return {ast[1]}
    if kind == "number":
        return set()
    result: Set[str] = set()
    for child in ast[1:]:
        if isinstance(child, tuple):
            result.update(used_variables(child))
    return result


def _formula(catalog: Dict[str, Any], reference: Any) -> Dict[str, Any]:
    candidates = [item for item in catalog.get("formulas", [])
                  if item.get("source_id") == reference or item.get("structure_hash") == reference]
    publisher = catalog.get("publisher_file_index")
    if publisher is not None:
        preferred = [item for item in candidates if item.get("file_index") == publisher]
        if preferred:
            candidates = preferred
    if not candidates:
        raise NumericError("unknown formula reference: " + str(reference))
    hashes = {item.get("structure_hash") for item in candidates}
    if len(candidates) > 1 and len(hashes) > 1:
        raise NumericError("ambiguous formula reference: " + str(reference))
    return candidates[0]


def check_numeric_checks(checks: Any, catalog: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    if checks is None:
        return {"status": "not_requested", "checks": [], "counts": {}}, []
    if not isinstance(checks, list):
        return {"status": "failed", "checks": [], "counts": {}, "errors": ["numeric_checks must be an array"]}, ["numeric_checks must be an array"]
    output: List[Dict[str, Any]] = []
    errors: List[str] = []
    seen = set()
    for index, check in enumerate(checks):
        if not isinstance(check, dict):
            errors.append("numeric_checks[%d] must be an object" % index)
            continue
        check_id = str(check.get("id", "numeric-%d" % (index + 1)))
        if check_id in seen:
            errors.append("duplicate numeric check id: " + check_id)
            continue
        seen.add(check_id)
        record: Dict[str, Any] = {"id": check_id, "formula_id": check.get("formula_id"), "status": "blocked", "reasons": []}
        try:
            formula = _formula(catalog, check.get("formula_id"))
            record["formula_reference"] = {"source_id": formula.get("source_id"),
                                           "structure_hash": formula.get("structure_hash"),
                                           "xpath": formula["source_locator"]["xpath"]}
            root = ET.fromstring(formula["mathml"])
            ast, _ = mathml_ast(root)
            raw_values = check.get("values", {})
            if not isinstance(raw_values, dict):
                raise NumericError("values must be an object")
            values = {str(key): _number(value) for key, value in raw_values.items()}
            exact_value = evaluate(ast, values)
            record["exact_value"] = str(exact_value)
            residual = equation_residual(ast, values)
            record["equation_residual"] = None if residual is None else str(residual)
            record["status"] = "verified"
            if residual not in (None, 0):
                record["status"] = "violated"
                record["reasons"].append("supplied values do not satisfy the formula equation")
            if "expected_value" in check:
                expected = _number(check["expected_value"])
                record["expected_value"] = str(expected)
                tolerance = _number(check.get("tolerance", "0"))
                if tolerance < 0:
                    raise NumericError("tolerance must be nonnegative")
                difference = abs(exact_value - expected)
                record["absolute_error"] = str(difference)
                if difference > tolerance:
                    record["status"] = "violated"
                    record["reasons"].append("exact value exceeds expected value/tolerance")
            if "expected_unit" in check or "input_units" in check:
                raw_units = check.get("input_units", {})
                if not isinstance(raw_units, dict):
                    raise NumericError("input_units must be an object")
                needed = used_variables(ast)
                missing_units = sorted(symbol for symbol in needed if symbol not in raw_units)
                if missing_units:
                    record["status"] = "blocked"
                    record["reasons"].append("missing input units for: " + ", ".join(missing_units))
                else:
                    parsed_units = {symbol: parse_unit(str(raw_units[symbol])) for symbol in needed}
                    actual_dimension = dimension(ast, parsed_units)
                    record["computed_dimension"] = format_dimension(actual_dimension)
                    if "expected_unit" in check:
                        expected_dimension = parse_unit(str(check["expected_unit"]))
                        record["expected_dimension"] = format_dimension(expected_dimension)
                        if actual_dimension != expected_dimension:
                            record["status"] = "violated"
                            record["reasons"].append("computed dimension does not match expected_unit")
            if record["status"] == "blocked" and not record["reasons"]:
                record["reasons"].append("numeric check was not completed")
            if record["status"] == "verified":
                record["reasons"].append("exact rational substitution and requested dimension checks passed")
        except (NumericError, UnitError, ET.ParseError, ValueError, KeyError) as exc:
            if str(exc).startswith(("unknown formula reference:", "ambiguous formula reference:")):
                errors.append("numeric check %s: %s" % (check_id, exc))
            record["status"] = "blocked"
            record["reasons"].append(str(exc))
        output.append(record)
    counts = {status: sum(item["status"] == status for item in output)
              for status in ("verified", "violated", "blocked")}
    overall = "failed" if errors else ("complete" if output and counts["blocked"] == 0 and counts["violated"] == 0
                                       else "partial" if output else "not_requested")
    summary = {"status": overall, "checks": output, "counts": counts}
    if errors:
        summary["errors"] = errors
    return summary, errors

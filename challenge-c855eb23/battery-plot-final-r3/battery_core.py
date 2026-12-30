"""Deterministic parsing and metric calculation for battery cycling CSV files."""
from __future__ import annotations

from dataclasses import dataclass
import csv
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any, Iterable


class InputError(ValueError):
    """Raised when an input is outside the declared battery-plot contract."""


@dataclass(frozen=True)
class Columns:
    cycle: str
    step: str | None
    voltage: str
    current: str | None
    capacity_single: str | None
    capacity_charge: str | None
    capacity_discharge: str | None
    voltage_to_v: float
    capacity_single_to_mah: float
    capacity_charge_to_mah: float
    capacity_discharge_to_mah: float


@dataclass
class HalfCurve:
    cycle: int
    phase: str
    capacity_mah: list[float]
    voltage_v: list[float]
    source_rows: int

    @property
    def total_mah(self) -> float:
        return max(self.capacity_mah) if self.capacity_mah else 0.0


@dataclass
class CycleMetrics:
    cycle: int
    charge_mah_g: float | None
    discharge_mah_g: float | None
    retention_pct: float | None
    coulombic_efficiency_pct: float | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "cycle": self.cycle,
            "charge_mAh_g": self.charge_mah_g,
            "discharge_mAh_g": self.discharge_mah_g,
            "retention_pct": self.retention_pct,
            "coulombic_efficiency_pct": self.coulombic_efficiency_pct,
        }


@dataclass
class ParsedBatteryData:
    curves: dict[int, dict[str, HalfCurve]]
    metrics: list[CycleMetrics]
    columns: Columns
    row_count: int
    skipped_nonfinite_rows: int


def _normalise_header(value: str) -> str:
    value = value.lstrip("\ufeff").strip().lower()
    return re.sub(r"[\s_\-./\\()\[\]{}:：]+", "", value)


def _unit_factor(header: str, kind: str) -> float:
    text = _normalise_header(header)
    if kind == "voltage":
        if text.endswith("mv"):
            return 1e-3
        if text.endswith("kv"):
            raise InputError(f"unsupported voltage unit in column {header!r}")
        if text.endswith("v"):
            return 1.0
        if any(token in text for token in ("volt", "电压")):
            return 1.0
        raise InputError(f"unsupported or missing voltage unit in column {header!r}")
    if kind == "capacity":
        if text.endswith("mah"):
            return 1.0
        if text.endswith("ah"):
            return 1000.0
        if any(token in text for token in ("capacity", "capacities", "容量")):
            return 1.0
        raise InputError(f"unsupported or missing capacity unit in column {header!r}")
    raise AssertionError(kind)


def identify_columns(fieldnames: Iterable[str]) -> Columns:
    names = list(fieldnames)
    normalised = {_normalise_header(name): name for name in names}

    def find(exact: set[str], contains: tuple[str, ...] = ()) -> str | None:
        for key in exact:
            if key in normalised:
                return normalised[key]
        for name in names:
            key = _normalise_header(name)
            if any(token in key for token in contains):
                return name
        return None

    cycle = find(
        {"cycleid", "cycleindex", "cyclenumber", "cycleno", "cycle", "循环号", "循环编号", "循环", "圈号"},
        ("cycleid", "cycleindex", "cyclenumber", "cycleno", "循环编号"),
    )
    if cycle is None:
        raise InputError("CSV is missing a recognised cycle-number column")
    voltage = find({"voltage", "电压", "电压v", "电压mv"}, ("voltage", "电压"))
    if voltage is None:
        raise InputError("CSV is missing a recognised voltage column")
    current = find({"current", "电流", "电流a", "电流ma"}, ("current", "电流"))
    step = find(
        {
            "steptype", "step", "stepname", "stepstatus", "currentstep",
            "工步状态", "工步类型", "工步名称", "工步", "步骤类型", "步骤名称", "步骤",
        },
        ("steptype", "stepname", "stepstatus", "currentstep", "工步状态", "工步类型", "步骤类型"),
    )

    single: str | None = None
    charge: str | None = None
    discharge: str | None = None
    for name in names:
        key = _normalise_header(name)
        if not any(token in key for token in ("capacity", "capacities", "容量")):
            continue
        is_charge = any(token in key for token in ("charge", "chg", "充电"))
        is_discharge = any(token in key for token in ("discharge", "dchg", "放电"))
        if is_discharge:
            discharge = name
        elif is_charge:
            charge = name
        elif single is None:
            single = name
    if single is None and charge is None and discharge is None:
        raise InputError("CSV is missing a recognised capacity column")
    if step is None and current is None:
        raise InputError("CSV needs either a step-type column or a current column")

    return Columns(
        cycle=cycle,
        step=step,
        voltage=voltage,
        current=current,
        capacity_single=single,
        capacity_charge=charge,
        capacity_discharge=discharge,
        voltage_to_v=_unit_factor(voltage, "voltage"),
        capacity_single_to_mah=_unit_factor(single, "capacity") if single else 1.0,
        capacity_charge_to_mah=_unit_factor(charge, "capacity") if charge else 1.0,
        capacity_discharge_to_mah=_unit_factor(discharge, "capacity") if discharge else 1.0,
    )


def _finite_float(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _row_value(row: dict[str, Any], aliases: set[str]) -> Any:
    """Read a row value by normalized header alias, independent of spacing."""
    for key, value in row.items():
        if key is not None and _normalise_header(str(key)) in aliases:
            return value
    return None


def _phase_from_step(value: Any, current: float | None, current_tolerance: float) -> str | None:
    text = re.sub(r"[\s_\-./\\()\[\]{}:：]+", "", str(value or "")).lower()
    if any(token in text for token in ("rest", "静置", "休息", "搁置", "休眠")):
        return "rest"
    if any(token in text for token in ("discharge", "dchg", "放电")):
        return "discharge"
    if any(token in text for token in ("charge", "chg", "充电")):
        return "charge"
    if current is None:
        return None
    if abs(current) <= current_tolerance:
        return "rest"
    return "charge" if current > 0 else "discharge"


def _deduplicate_capacity(capacity: list[float], voltage: list[float]) -> tuple[list[float], list[float]]:
    out_capacity: list[float] = []
    out_voltage: list[float] = []
    for x, y in zip(capacity, voltage):
        if out_capacity and abs(x - out_capacity[-1]) <= 1e-12:
            out_voltage[-1] = y
        else:
            out_capacity.append(x)
            out_voltage.append(y)
    return out_capacity, out_voltage


def _single_column_curve(rows: list[dict[str, Any]]) -> tuple[list[float], list[float]]:
    """Join step-reset capacity values into one zero-based half-cycle curve."""
    points: list[tuple[float, float, Any]] = []
    for row in rows:
        cap = abs(float(row["_capacity"]))
        points.append((cap, float(row["_voltage"]), row["_step_key"]))
    if not points:
        return [], []

    # Split only when the record actually resets. A CC->CV transition commonly
    # starts near zero; a continuing cumulative column must not be split merely
    # because Step ID changed.
    segments: list[list[tuple[float, float, Any]]] = [[points[0]]]
    for point in points[1:]:
        previous = segments[-1][-1]
        reset = point[0] + 1e-12 < previous[0]
        if point[2] != previous[2] and point[0] <= max(1e-9, previous[0] * 1e-6) and previous[0] > 1e-9:
            reset = True
        if reset:
            segments.append([point])
        else:
            segments[-1].append(point)

    capacity: list[float] = []
    voltage: list[float] = []
    cumulative = 0.0
    for segment in segments:
        minimum = min(point[0] for point in segment)
        maximum = max(point[0] for point in segment)
        for cap, volt, _ in segment:
            capacity.append(cumulative + cap - minimum)
            voltage.append(volt)
        cumulative += maximum - minimum
    return _deduplicate_capacity(capacity, voltage)


def _dual_column_curve(rows: list[dict[str, Any]]) -> tuple[list[float], list[float]]:
    capacity = [abs(float(row["_capacity"])) for row in rows]
    voltage = [float(row["_voltage"]) for row in rows]
    if capacity:
        base = min(capacity)
        capacity = [value - base for value in capacity]
    return _deduplicate_capacity(capacity, voltage)


def parse_battery_csv(path: str | Path, request: dict[str, Any]) -> ParsedBatteryData:
    path = Path(path)
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise InputError("CSV has no header")
        columns = identify_columns(reader.fieldnames)
        raw_rows = list(reader)

    current_values = [_finite_float(row.get(columns.current)) for row in raw_rows] if columns.current else []
    finite_currents = [abs(value) for value in current_values if value is not None]
    current_tolerance = max(1e-12, max(finite_currents, default=0.0) * 1e-9)
    by_cycle: dict[int, list[dict[str, Any]]] = {}
    skipped = 0
    for index, row in enumerate(raw_rows):
        cycle_value = _finite_float(row.get(columns.cycle))
        if cycle_value is None or cycle_value < 1 or abs(cycle_value - round(cycle_value)) > 1e-9:
            skipped += 1
            continue
        cycle = int(round(cycle_value))
        voltage = _finite_float(row.get(columns.voltage))
        current = _finite_float(row.get(columns.current)) if columns.current else None
        if voltage is None:
            skipped += 1
            continue
        phase = _phase_from_step(row.get(columns.step), current, current_tolerance)
        if phase is None:
            skipped += 1
            continue
        step_key = (
            _row_value(row, {"stepid", "stepindex", "stepno", "step", "工步编号", "工步索引"})
            or index
        )
        by_cycle.setdefault(cycle, []).append({
            "_phase": phase,
            "_voltage": voltage * columns.voltage_to_v,
            "_step_key": step_key,
            "_row": row,
        })

    curves: dict[int, dict[str, HalfCurve]] = {}
    for cycle in sorted(by_cycle):
        cycle_curves: dict[str, HalfCurve] = {}
        for phase in ("charge", "discharge"):
            selected: list[dict[str, Any]] = []
            for row in by_cycle[cycle]:
                if row["_phase"] != phase:
                    continue
                source = row["_row"]
                if phase == "charge" and columns.capacity_charge:
                    raw_capacity = _finite_float(source.get(columns.capacity_charge))
                    factor = columns.capacity_charge_to_mah
                elif phase == "discharge" and columns.capacity_discharge:
                    raw_capacity = _finite_float(source.get(columns.capacity_discharge))
                    factor = columns.capacity_discharge_to_mah
                elif columns.capacity_single:
                    raw_capacity = _finite_float(source.get(columns.capacity_single))
                    factor = columns.capacity_single_to_mah
                else:
                    raw_capacity = None
                    factor = 1.0
                if raw_capacity is None:
                    continue
                copied = dict(row)
                copied["_capacity"] = raw_capacity * factor
                selected.append(copied)
            if not selected:
                continue
            used_phase_column = (
                (phase == "charge" and columns.capacity_charge)
                or (phase == "discharge" and columns.capacity_discharge)
            )
            if columns.capacity_single and not used_phase_column:
                capacity, voltage = _single_column_curve(selected)
            else:
                capacity, voltage = _dual_column_curve(selected)
            if capacity:
                cycle_curves[phase] = HalfCurve(cycle, phase, capacity, voltage, len(selected))
        if cycle_curves:
            curves[cycle] = cycle_curves

    if not curves:
        raise InputError("CSV contains no valid charge/discharge capacity curves")

    mass_mg = validate_request(request)["active_mass_mg"]
    base_cycle = int(request["retention_base_cycle"])
    retention_of = request["retention_of"]
    ce_definition = request["coulombic_efficiency"]
    base_curve = curves.get(base_cycle, {}).get(retention_of)
    base_specific = (
        base_curve.total_mah * 1000.0 / mass_mg
        if base_curve is not None and base_curve.total_mah > 0
        else None
    )

    metrics: list[CycleMetrics] = []
    for cycle, halves in curves.items():
        charge = halves["charge"].total_mah * 1000.0 / mass_mg if "charge" in halves else None
        discharge = halves["discharge"].total_mah * 1000.0 / mass_mg if "discharge" in halves else None
        selected = charge if retention_of == "charge" else discharge
        retention = (
            selected / base_specific * 100.0
            if selected is not None and base_specific is not None
            else None
        )
        if charge is not None and discharge is not None and charge > 0 and discharge > 0:
            if ce_definition == "discharge/charge":
                ce = discharge / charge * 100.0
            else:
                ce = charge / discharge * 100.0
        else:
            ce = None
        metrics.append(CycleMetrics(cycle, charge, discharge, retention, ce))
    return ParsedBatteryData(curves, metrics, columns, len(raw_rows), skipped)


def validate_request(request: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(request, dict):
        raise InputError("request JSON must be an object")
    required = {
        "active_mass", "active_mass_unit", "cycles", "retention_base_cycle",
        "retention_of", "coulombic_efficiency", "width_cm",
    }
    missing = sorted(required - set(request))
    if missing:
        raise InputError(f"request JSON is missing fields: {', '.join(missing)}")
    mass = _finite_float(request["active_mass"])
    if mass is None or mass <= 0:
        raise InputError("active_mass must be a positive finite number")
    unit = str(request["active_mass_unit"]).strip().lower()
    if unit not in {"mg", "g"}:
        raise InputError("active_mass_unit must be 'mg' or 'g'")
    mass_mg = mass if unit == "mg" else mass * 1000.0
    cycles = request["cycles"]
    if not isinstance(cycles, list) or not cycles:
        raise InputError("cycles must be a non-empty list")
    clean_cycles: list[int] = []
    for value in cycles:
        number = _finite_float(value)
        if number is None or number < 1 or abs(number - round(number)) > 1e-9:
            raise InputError("every requested cycle must be a positive integer")
        clean_cycles.append(int(round(number)))
    base = _finite_float(request["retention_base_cycle"])
    if base is None or base < 1 or abs(base - round(base)) > 1e-9:
        raise InputError("retention_base_cycle must be a positive integer")
    if request["retention_of"] not in {"discharge", "charge"}:
        raise InputError("retention_of must be 'discharge' or 'charge'")
    if request["coulombic_efficiency"] not in {"discharge/charge", "charge/discharge"}:
        raise InputError("coulombic_efficiency must be 'discharge/charge' or 'charge/discharge'")
    width = _finite_float(request["width_cm"])
    if width is None or not (abs(width - 8.3) < 1e-9 or abs(width - 17.1) < 1e-9):
        raise InputError("width_cm must be 8.3 or 17.1")
    return {
        "active_mass_mg": mass_mg,
        "cycles": list(dict.fromkeys(clean_cycles)),
        "retention_base_cycle": int(round(base)),
        "retention_of": request["retention_of"],
        "coulombic_efficiency": request["coulombic_efficiency"],
        "width_cm": width,
    }


def metrics_document(parsed: ParsedBatteryData, request: dict[str, Any], data_path: str | Path) -> dict[str, Any]:
    clean = validate_request(request)
    available = set(parsed.curves)
    base_curve = parsed.curves.get(clean["retention_base_cycle"], {}).get(clean["retention_of"])
    base_mah = base_curve.total_mah if base_curve is not None else None
    derivations: list[dict[str, Any]] = []
    for metric in parsed.metrics:
        halves = parsed.curves[metric.cycle]
        charge_mah = halves["charge"].total_mah if "charge" in halves else None
        discharge_mah = halves["discharge"].total_mah if "discharge" in halves else None
        selected_mah = charge_mah if clean["retention_of"] == "charge" else discharge_mah
        if clean["coulombic_efficiency"] == "discharge/charge":
            ce_numerator, ce_denominator = discharge_mah, charge_mah
        else:
            ce_numerator, ce_denominator = charge_mah, discharge_mah
        derivations.append({
            "cycle": metric.cycle,
            "active_mass_mg": clean["active_mass_mg"],
            "charge_mAh": charge_mah,
            "discharge_mAh": discharge_mah,
            "charge_specific_capacity_mAh_g": metric.charge_mah_g,
            "discharge_specific_capacity_mAh_g": metric.discharge_mah_g,
            "retention_capacity_type": clean["retention_of"],
            "retention_capacity_mAh": selected_mah,
            "retention_base_cycle": clean["retention_base_cycle"],
            "retention_base_capacity_mAh": base_mah,
            "retention_pct": metric.retention_pct,
            "retention_calculation": (
                f"{selected_mah} / {base_mah} * 100"
                if selected_mah is not None and base_mah is not None and base_mah > 0
                else None
            ),
            "ce_definition": clean["coulombic_efficiency"],
            "ce_numerator_mAh": ce_numerator,
            "ce_denominator_mAh": ce_denominator,
            "coulombic_efficiency_pct": metric.coulombic_efficiency_pct,
            "ce_calculation": (
                f"{ce_numerator} / {ce_denominator} * 100"
                if ce_numerator is not None and ce_denominator is not None
                and ce_numerator > 0 and ce_denominator > 0
                else None
            ),
        })
    return {
        "schema": "battery-plot-metrics/v2",
        "source_csv": Path(data_path).name,
        "source_csv_sha256": hashlib.sha256(Path(data_path).read_bytes()).hexdigest(),
        "active_mass_mg": clean["active_mass_mg"],
        "active_mass_unit_original": request["active_mass_unit"],
        "retention_base_cycle": clean["retention_base_cycle"],
        "retention_base_available": any(
            metric.cycle == clean["retention_base_cycle"]
            and (
                metric.charge_mah_g if clean["retention_of"] == "charge"
                else metric.discharge_mah_g
            ) is not None
            for metric in parsed.metrics
        ),
        "retention_of": clean["retention_of"],
        "coulombic_efficiency": clean["coulombic_efficiency"],
        "formulas": {
            "specific_capacity_mAh_g": "capacity_mAh * 1000 / active_mass_mg",
            "retention_pct": "selected_capacity_mAh / base_selected_capacity_mAh * 100",
            "coulombic_efficiency_pct": clean["coulombic_efficiency"] + " * 100",
        },
        "requested_cycles": clean["cycles"],
        "available_requested_cycles": [cycle for cycle in clean["cycles"] if cycle in available],
        "skipped_requested_cycles": [cycle for cycle in clean["cycles"] if cycle not in available],
        "source_rows": parsed.row_count,
        "skipped_nonfinite_or_unclassified_rows": parsed.skipped_nonfinite_rows,
        "detected_columns": {
            "cycle": parsed.columns.cycle,
            "step": parsed.columns.step,
            "voltage": parsed.columns.voltage,
            "current": parsed.columns.current,
            "capacity_single": parsed.columns.capacity_single,
            "capacity_charge": parsed.columns.capacity_charge,
            "capacity_discharge": parsed.columns.capacity_discharge,
            "voltage_to_v": parsed.columns.voltage_to_v,
            "capacity_single_to_mAh": parsed.columns.capacity_single_to_mah,
            "capacity_charge_to_mAh": parsed.columns.capacity_charge_to_mah,
            "capacity_discharge_to_mAh": parsed.columns.capacity_discharge_to_mah,
        },
        "cycles": [metric.as_dict() for metric in parsed.metrics],
        "derivations": derivations,
    }


def load_request(path: str | Path) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        request = json.load(handle)
    validate_request(request)
    return request

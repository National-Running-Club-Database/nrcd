"""Input validation helpers with clear error messages."""

from __future__ import annotations

import math
from typing import TypeVar

T = TypeVar("T")


def _validate_choice(name: str, value: str, allowed: set[str]) -> None:
    if value not in allowed:
        opts = ", ".join(f"'{x}'" for x in sorted(allowed))
        raise ValueError(f"invalid {name} {value!r}: use {opts}")


def validate_distance_unit(unit: str) -> None:
    _validate_choice("distance_unit", unit, {"m", "km", "mi"})


def validate_temp_unit(unit: str) -> None:
    _validate_choice("temp_unit", unit, {"F", "C"})


def validate_venue_altitude_unit(unit: str) -> None:
    _validate_choice("venue_altitude_unit", unit, {"ft", "m"})


def validate_venue_elevation_unit(unit: str) -> None:
    """Alias for :func:`validate_venue_altitude_unit`."""
    validate_venue_altitude_unit(unit)


def resolve_optional_alias(primary, alias, *, primary_name: str, alias_name: str):
    """Return ``primary`` if set, otherwise ``alias``. Reject conflicting values."""
    if primary is not None and alias is not None and primary != alias:
        raise ValueError(f"pass {primary_name} or {alias_name}, not both")
    return primary if primary is not None else alias


def resolve_unit_alias(
    primary: str | None,
    alias: str | None,
    *,
    default: str,
    primary_name: str,
    alias_name: str,
) -> str:
    """Resolve a unit kwarg and its legacy alias (defaults when both omitted)."""
    if primary is not None and alias is not None and primary != alias:
        raise ValueError(f"pass {primary_name} or {alias_name}, not both")
    if primary is not None:
        return primary
    if alias is not None:
        return alias
    return default


def resolve_flag_alias(
    primary: bool,
    alias: bool | None,
    *,
    default: bool = True,
    primary_name: str,
    alias_name: str,
) -> bool:
    """Resolve a boolean flag and its legacy alias."""
    if alias is not None and primary != default and primary != alias:
        raise ValueError(f"pass {primary_name} or {alias_name}, not both")
    return primary if alias is None else alias


def validate_grade_input(grade_input: str) -> None:
    _validate_choice("grade_input", grade_input, {"percent", "feet", "m"})


def validate_positive_distance_m(value: float, *, field: str) -> None:
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"invalid {field} {value!r}: must be a positive finite distance in meters")


def normalize_gender(gender: str) -> str:
    """Return ``M``, ``F``, or ``MIXED`` after stripping surrounding whitespace."""
    return str(gender).strip().upper()


def validate_gender(gender: str) -> None:
    g = normalize_gender(gender)
    if g not in ("M", "F", "MIXED"):
        raise ValueError(
            f"invalid gender {gender!r}: use 'M', 'F', or 'MIXED' (altitude averaging only)"
        )


def validate_standardize_gender(gender: str) -> None:
    """Require M or F for full standardization pipelines."""
    validate_gender(gender)
    if normalize_gender(gender) == "MIXED":
        raise ValueError(
            "gender 'MIXED' is only supported for meet-altitude (Peronnet) helpers, "
            "not standardize_xc / standardize_result; use 'M' or 'F'"
        )

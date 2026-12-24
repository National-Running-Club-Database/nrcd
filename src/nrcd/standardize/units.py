"""Unit conventions and conversions for NRCD standardization."""

from __future__ import annotations

import math
import re
import warnings
from typing import Literal

from nrcd.standardize.validation import (
    validate_distance_unit,
)

TemperatureUnit = Literal["F", "C"]
VenueAltitudeUnit = Literal["ft", "m"]
VenueElevationUnit = VenueAltitudeUnit  # legacy alias
GradeInput = Literal["percent", "feet", "m"]
DistanceUnit = Literal["m", "km", "mi"]

METERS_PER_KM = 1000.0
METERS_PER_MILE = 1609.34
# Earth's exposed land surface, with a small survey margin.
# Dead Sea shore is about −430 m; Everest is 8,848.86 m.
MIN_VENUE_ALTITUDE_M = -450.0
MAX_VENUE_ALTITUDE_M = 8850.0
MIN_VENUE_ALTITUDE_FT = MIN_VENUE_ALTITUDE_M / 0.3048
MAX_VENUE_ALTITUDE_FT = MAX_VENUE_ALTITUDE_M / 0.3048


def c_to_f(celsius: float) -> float:
    return celsius * 9.0 / 5.0 + 32.0


def f_to_c(fahrenheit: float) -> float:
    return (fahrenheit - 32.0) * 5.0 / 9.0


def feet_to_meters(feet: float) -> float:
    return feet * 0.3048


def meters_to_feet(meters: float) -> float:
    return meters / 0.3048


def temperature_to_fahrenheit(value: float | None, unit: TemperatureUnit) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    return float(value) if unit == "F" else c_to_f(float(value))


def validate_venue_altitude(
    value: float | None,
    unit: VenueAltitudeUnit = "ft",
    *,
    warn_high_meters: bool = True,
) -> None:
    """Raise if a supplied meet altitude is outside Earth's land-surface range."""
    if value is None:
        return
    try:
        altitude = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"invalid meet_altitude {value!r}: use a finite altitude from "
            f"{MIN_VENUE_ALTITUDE_M:g} m to {MAX_VENUE_ALTITUDE_M:g} m"
        ) from exc
    if not math.isfinite(altitude):
        raise ValueError(
            f"invalid meet_altitude {value!r}: use a finite altitude from "
            f"{MIN_VENUE_ALTITUDE_M:g} m to {MAX_VENUE_ALTITUDE_M:g} m"
        )
    meters = altitude if unit == "m" else feet_to_meters(altitude)
    if meters < MIN_VENUE_ALTITUDE_M or meters > MAX_VENUE_ALTITUDE_M:
        raise ValueError(
            f"meet_altitude {value!r} {unit} is outside Earth's land surface "
            f"({MIN_VENUE_ALTITUDE_M:g} m to {MAX_VENUE_ALTITUDE_M:g} m; "
            f"{MIN_VENUE_ALTITUDE_FT:.0f} ft to {MAX_VENUE_ALTITUDE_FT:.0f} ft; "
            f"Dead Sea shore to Everest)"
        )
    # Collegiate venues are rarely above 3,000 m. A larger meter value is often feet.
    if warn_high_meters and unit == "m" and meters >= 3000.0:
        warnings.warn(
            f"meet_altitude {altitude:g} m is unusually high for a meet venue. "
            "NRCD meet.altitude is stored in feet; pass venue_altitude_unit='ft' "
            "if this value is feet.",
            UserWarning,
            stacklevel=3,
        )


def venue_altitude_to_feet(value: float | None, unit: VenueAltitudeUnit) -> float | None:
    """Venue altitude in feet, including below-sea-level venues.

    Returns None when the value is missing, non-finite, or outside Earth's
    land-surface range. Use :func:`validate_venue_altitude` to raise instead.
    """
    if value is None or not math.isfinite(value):
        return None
    feet = float(value) if unit == "ft" else meters_to_feet(float(value))
    meters = feet_to_meters(feet)
    if meters < MIN_VENUE_ALTITUDE_M or meters > MAX_VENUE_ALTITUDE_M:
        return None
    return feet


def venue_elevation_to_feet(value: float | None, unit: VenueElevationUnit) -> float | None:
    """Alias for :func:`venue_altitude_to_feet`."""
    return venue_altitude_to_feet(value, unit)


def grade_percent_from_feet(
    gain_feet: float | None,
    loss_feet: float | None,
    course_distance_m: float | None,
) -> tuple[float | None, float | None]:
    """Convert vertical feet over a course to average grade percent (100 × rise / run)."""
    if course_distance_m is None or course_distance_m <= 0:
        return None, None
    gain_pct = None
    loss_pct = None
    if gain_feet is not None and math.isfinite(gain_feet):
        gain_pct = 100.0 * feet_to_meters(float(gain_feet)) / float(course_distance_m)
    if loss_feet is not None and math.isfinite(loss_feet):
        loss_pct = 100.0 * feet_to_meters(float(loss_feet)) / float(course_distance_m)
    return gain_pct, loss_pct


def grade_percent_from_meters(
    gain_m: float | None,
    loss_m: float | None,
    course_distance_m: float | None,
) -> tuple[float | None, float | None]:
    """Convert vertical meters over a course to average grade percent (100 × rise / run)."""
    if course_distance_m is None or course_distance_m <= 0:
        return None, None
    gain_pct = None
    loss_pct = None
    if gain_m is not None and math.isfinite(gain_m):
        gain_pct = 100.0 * float(gain_m) / float(course_distance_m)
    if loss_m is not None and math.isfinite(loss_m):
        loss_pct = 100.0 * float(loss_m) / float(course_distance_m)
    return gain_pct, loss_pct


def _finite_nonneg(value: float | None) -> float | None:
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v) or v < 0:
        return None
    return v


def allocate_grade_runs_m(
    gain: float | None,
    loss: float | None,
    course_distance_m: float | None,
    *,
    uphill_distance_m: float | None = None,
    downhill_distance_m: float | None = None,
) -> tuple[float | None, float | None]:
    """Uphill/downhill run lengths used to convert vertical gain/loss to grade.

    Explicit climb/descent distances win. If only one side is given, the other
    side uses the remaining course length. Otherwise a rolling course splits
    the measured length by gain vs loss, so climb grade and descent grade stay
    independent. One-sided gain or loss uses the full course length.
    """
    course = _finite_nonneg(course_distance_m)
    up = _finite_nonneg(uphill_distance_m)
    down = _finite_nonneg(downhill_distance_m)
    gain_v = _finite_nonneg(gain) or 0.0
    loss_v = _finite_nonneg(loss) or 0.0

    if up is None and down is not None and course is not None and gain_v > 0:
        up = course - down
    if down is None and up is not None and course is not None and loss_v > 0:
        down = course - up

    if up is None:
        if course is None or course <= 0:
            up = None
        elif gain_v > 0 and loss_v > 0:
            up = course * gain_v / (gain_v + loss_v)
        elif gain_v > 0:
            up = course
    if down is None:
        if course is None or course <= 0:
            down = None
        elif gain_v > 0 and loss_v > 0:
            down = course * loss_v / (gain_v + loss_v)
        elif loss_v > 0:
            down = course
    if up is not None and up <= 0:
        up = None
    if down is not None and down <= 0:
        down = None
    if (
        course is not None
        and course > 0
        and up is not None
        and down is not None
        and up + down > course + 1e-6
    ):
        raise ValueError(
            "uphill_distance_m + downhill_distance_m cannot exceed the measured course length"
        )
    return up, down


def resolve_grade_percent(
    gain: float | None,
    loss: float | None,
    *,
    grade_input: GradeInput,
    course_distance_m: float | None,
    uphill_distance_m: float | None = None,
    downhill_distance_m: float | None = None,
) -> tuple[float | None, float | None]:
    """Normalize gain/loss to percent grade for the Maurer grade factors."""
    if grade_input == "percent":
        return gain, loss
    up_run, down_run = allocate_grade_runs_m(
        gain,
        loss,
        course_distance_m,
        uphill_distance_m=uphill_distance_m,
        downhill_distance_m=downhill_distance_m,
    )
    if grade_input == "m":
        gain_pct, _ = grade_percent_from_meters(gain, None, up_run)
        _, loss_pct = grade_percent_from_meters(None, loss, down_run)
        return gain_pct, loss_pct
    gain_pct, _ = grade_percent_from_feet(gain, None, up_run)
    _, loss_pct = grade_percent_from_feet(None, loss, down_run)
    return gain_pct, loss_pct


_DISTANCE_HELP = (
    "use a positive number with distance_unit='m'|'km'|'mi', "
    "or a label like '5k', '8000m', '8', '5 mile'"
)


def distance_to_meters(value: float, unit: DistanceUnit) -> float:
    """Convert a numeric distance to meters."""
    validate_distance_unit(unit)
    v = float(value)
    if not math.isfinite(v) or v <= 0:
        raise ValueError(f"invalid distance {value!r}: must be a positive finite number")
    if unit == "km":
        return v * METERS_PER_KM
    if unit == "mi":
        return v * METERS_PER_MILE
    return v


# Bare course lengths at or below this can be miles or kilometers, not meters.
_UNLABELED_DISTANCE_UNIT_MAX = 100.0
# Measured length within this fraction of the listed distance is treated as meters.
_COURSE_DISTANCE_MATCH = 0.25
# Unlabeled meter distances this short are usually kilometers or miles.
_SHORT_METER_DISTANCE_M = 50.0
# Sprints and hurdles, including 55/60/100/110/200/300/400 m, are meter distances.
_SPRINT_EVENT_MAX_M = 400.0
# Standard dashes and hurdles that are meters even when written as a bare number.
_TRACK_METER_DISTANCES = frozenset(
    {50.0, 55.0, 60.0, 100.0, 110.0, 200.0, 300.0, 400.0, 500.0, 600.0, 800.0, 1000.0, 1500.0, 1600.0}
)
# Longer match window used only when a metric listing makes kilometers the likely unit.
_KM_LISTED_MATCH = 0.50
# A converted length this close to a standard race is treated as that unit.
_KNOWN_RACE_MATCH = 0.03
_KNOWN_RACE_DISTANCES_M = (
    800.0,
    1000.0,
    1500.0,
    1600.0,
    1609.34,
    2000.0,
    3000.0,
    3200.0,
    3218.68,
    4000.0,
    4200.0,
    5000.0,
    6000.0,
    6437.36,
    7000.0,
    8000.0,
    8046.7,
    10000.0,
    12000.0,
    15000.0,
    16093.4,
    20000.0,
    21097.5,
    22530.76,
    25000.0,
    30000.0,
    42195.0,
)
_CLASSIC_MILE_RACES = (3.1, 6.2, 13.1, 13.3, 26.2)


def _nearest_known_race_rel_err(distance_m: float) -> float:
    return min(abs(distance_m - known) / known for known in _KNOWN_RACE_DISTANCES_M)


def _looks_like_mile_race(value: float) -> bool:
    """True for unlabeled mile listings such as 3.1, 4.97, 9.3, 13.1, and 26.2."""
    fractional = abs(value - round(value)) > 1e-9
    if not fractional:
        return False
    if any(abs(value - mile) <= 0.15 for mile in _CLASSIC_MILE_RACES):
        return True
    mile_err = _nearest_known_race_rel_err(value * METERS_PER_MILE)
    km_err = _nearest_known_race_rel_err(value * METERS_PER_KM)
    return mile_err <= _KNOWN_RACE_MATCH and mile_err < km_err


def _unlabeled_unit_choice(number: float) -> tuple[str, float, bool]:
    """Choose km or miles for a short unlabeled listing.

    Returns ``(unit, meters, ambiguous)``. Integers such as ``5`` and ``10``
    prefer kilometers when both units land on a standard race.
    """
    km_m = number * METERS_PER_KM
    mi_m = number * METERS_PER_MILE
    km_err = _nearest_known_race_rel_err(km_m)
    mi_err = _nearest_known_race_rel_err(mi_m)
    km_known = km_err <= _KNOWN_RACE_MATCH
    mi_known = mi_err <= _KNOWN_RACE_MATCH
    integer = abs(number - round(number)) <= 1e-9

    if _looks_like_mile_race(number):
        return "mi", mi_m, False
    if mi_known and not km_known:
        return "mi", mi_m, False
    if km_known and mi_known:
        if not integer and mi_err < km_err:
            return "mi", mi_m, False
        return "km", km_m, True
    if km_known:
        return "km", km_m, False
    return "km", km_m, False


def infer_listed_distance_m(
    value: float | int | str | None,
    *,
    unit: DistanceUnit,
    field: str,
    warn: bool = True,
    stacklevel: int = 3,
) -> float | None:
    """Read a short unlabeled meter distance as kilometers or miles.

    Track lengths such as ``60`` and ``200`` stay in meters. A listed ``5`` or
    ``8`` is read as kilometers; ``4.97``, ``13.1``, and ``26.2`` are read as
    miles when that lands on a standard race.
    """
    if value is None:
        return None
    number = unlabeled_distance_number(value)
    if unit != "m":
        return number
    if number is None or number <= 0 or number > _UNLABELED_DISTANCE_UNIT_MAX:
        return number
    if number in _TRACK_METER_DISTANCES:
        return number
    inferred, converted, ambiguous = _unlabeled_unit_choice(number)
    if warn:
        message = (
            f"{field} {number:g} with distance unit 'm' looks like {inferred}; "
            f"converted to {converted:g} m."
        )
        if ambiguous:
            alt_m = number * METERS_PER_MILE
            message += (
                f" {number:g} mi would be {alt_m:g} m; pass distance_unit='mi' "
                "if this is miles."
            )
        warnings.warn(message, UserWarning, stacklevel=stacklevel)
    return converted


def unlabeled_distance_number(value: float | int | str | None) -> float | None:
    """Return a bare numeric distance, or None when the value has a unit label."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def warn_short_meter_distance(
    value: float | int | str | None,
    *,
    unit: DistanceUnit,
    field: str,
    stacklevel: int = 3,
) -> None:
    """Warn when an unlabeled meter distance is short enough to be km or miles."""
    if unit != "m":
        return
    number = unlabeled_distance_number(value)
    if number is None or number <= 0 or number > _SHORT_METER_DISTANCE_M:
        return
    if number in _TRACK_METER_DISTANCES:
        return
    warnings.warn(
        f"{field} {number:g} with distance unit 'm' is {number:g} m. "
        "If this is kilometers or miles, pass distance_unit='km' or 'mi', "
        "or a label such as '5k' or '13.1 mile'.",
        UserWarning,
        stacklevel=stacklevel,
    )


def reconcile_course_distance_m(
    measured_m: float | None,
    reference_m: float | None,
    *,
    field: str = "actual_distance",
    warn: bool = True,
    stacklevel: int = 3,
) -> float | None:
    """Interpret a measured course length against the listed event distance.

    Values already close to the listed meters stay in meters. Sprint and hurdle
    lengths such as ``60`` or ``200`` stay in meters. A bare length such as
    ``13.3`` for a half marathon is converted from miles or kilometers when
    that unit matches the listed distance, and a warning is issued. If no unit
    fits, the measured length is dropped so Riegel does not use an implausible
    distance.
    """
    if measured_m is None:
        return None
    measured = float(measured_m)
    if reference_m is None or reference_m <= 0 or not math.isfinite(measured) or measured <= 0:
        return measured

    def _rel_err(candidate_m: float) -> float:
        return abs(candidate_m - reference_m) / reference_m

    if _rel_err(measured) <= _COURSE_DISTANCE_MATCH:
        return measured

    def _warn_convert(unit: str, converted: float) -> float:
        if warn:
            warnings.warn(
                f"{field} {measured:g} looks like {unit} for a {reference_m:g} m event; "
                f"converted to {converted:g} m.",
                UserWarning,
                stacklevel=stacklevel,
            )
        return converted

    def _convert_km_or_miles(*, km_match: float = _COURSE_DISTANCE_MATCH) -> float | None:
        km_m = measured * METERS_PER_KM
        mi_m = measured * METERS_PER_MILE
        km_ok = _rel_err(km_m) <= km_match
        mi_ok = _rel_err(mi_m) <= _COURSE_DISTANCE_MATCH
        if _looks_like_mile_race(measured) and mi_ok:
            return _warn_convert("mi", mi_m)
        if km_ok and (not mi_ok or _rel_err(km_m) <= _rel_err(mi_m) or not _looks_like_mile_race(measured)):
            return _warn_convert("km", km_m)
        if mi_ok:
            return _warn_convert("mi", mi_m)
        return None

    def _skip() -> None:
        if warn:
            warnings.warn(
                f"{field} {measured:g} is far from the {reference_m:g} m event distance "
                "as meters, kilometers, or miles; measured-length conversion skipped.",
                UserWarning,
                stacklevel=stacklevel,
            )

    # Sprint and hurdle lengths stay in meters when they already matched above.
    # A far value such as 50 on a 400 m race is skipped; 0.06 can still be km.
    if reference_m <= _SPRINT_EVENT_MAX_M:
        converted = _convert_km_or_miles()
        if converted is not None:
            return converted
        _skip()
        return None

    # Lengths above 100 are already on a meter scale for road, distance track, and XC.
    if measured > _UNLABELED_DISTANCE_UNIT_MAX:
        return measured

    km_window = _KM_LISTED_MATCH if not _looks_like_mile_race(measured) else _COURSE_DISTANCE_MATCH
    converted = _convert_km_or_miles(km_match=km_window)
    if converted is not None:
        return converted
    _skip()
    return None


def reconcile_lap_length_m(
    lap_length_m: float | None,
    *,
    warn: bool = True,
    stacklevel: int = 3,
) -> float | None:
    """Read a short unlabeled lap length as kilometers when that matches a track oval."""
    if lap_length_m is None:
        return None
    lap = float(lap_length_m)
    if not math.isfinite(lap) or lap <= 0:
        return lap_length_m
    if lap >= 40.0:
        return lap
    for unit, converted in (("km", lap * METERS_PER_KM), ("mi", lap * METERS_PER_MILE)):
        if any(abs(converted - oval) <= 1.0 for oval in (200.0, 400.0)):
            if warn:
                warnings.warn(
                    f"lap_length_m {lap:g} looks like {unit}; converted to {converted:g} m.",
                    UserWarning,
                    stacklevel=stacklevel,
                )
            return converted
    return lap


def parse_distance(
    value: float | int | str | None,
    *,
    unit: DistanceUnit = "m",
) -> float:
    """Parse distance labels (``5k``, ``8000m``, ``8``, ``5 mile``) to meters.

    Numeric values use ``unit`` (``m``, ``km``, or ``mi``). String labels with an
    explicit suffix ignore ``unit`` (e.g. ``"5k"`` → 5000 m).

    Raises
    ------
    ValueError
        If ``value`` or ``unit`` is invalid.
    """
    validate_distance_unit(unit)
    if value is None:
        raise ValueError(f"distance is required; {_DISTANCE_HELP}")

    if isinstance(value, (int, float)):
        return distance_to_meters(float(value), unit)

    s = str(value).strip().lower()
    if not s:
        raise ValueError(f"invalid distance {value!r}: empty string; {_DISTANCE_HELP}")

    from nrcd.standardize.events import parse_event_distance_m

    parsed = parse_event_distance_m(s)
    if parsed is not None:
        if parsed <= 0:
            raise ValueError(f"invalid distance {value!r}; {_DISTANCE_HELP}")
        return parsed

    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*k(?:m)?", s)
    if m:
        return float(m.group(1)) * METERS_PER_KM
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*mi(?:le)?s?", s)
    if m:
        return float(m.group(1)) * METERS_PER_MILE
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*m", s)
    if m:
        return float(m.group(1))

    try:
        v = float(s)
    except ValueError as exc:
        raise ValueError(f"invalid distance {value!r}; {_DISTANCE_HELP}") from exc
    return distance_to_meters(v, unit)

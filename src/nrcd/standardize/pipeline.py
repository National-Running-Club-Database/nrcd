"""End-to-end standardization pipelines.

Entry points (one per sport)
----------------------------
``standardize_xc``
    Cross country. Weather, course grade, meet altitude; optional Riegel to
    ``target_distance_m``. **Required:** ``time``, ``gender``, reported distance.

``standardize_road``
    Road / marathon. Same weather, grade, and altitude corrections as XC, but
    distance from ``event_name`` and **no Riegel target conversion**.

``standardize_outdoor_track``
    Outdoor track. Sprint wind (when ``wind_mps`` set), weather on mid-distance
    and longer events, grade, meet altitude. **Required:** ``time``, ``gender``,
    ``event_name``.

``standardize_indoor_track``
    Indoor track. NCAA facility indexing (undersized / flat / banked-oversized),
    grade, meet altitude. Wind and weather are ignored.
    **Required:** ``time``, ``gender``, ``event_name``.

``standardize_result``
    Low-level path when you supply ``sport_name`` yourself (custom NRCD strings).

``standardize_seconds``
    Dispatches from :class:`~nrcd.standardize.context.RaceContext` using distances
    and sport.

Full parameter tables: :data:`nrcd.standardize.reference.PARAMETERS_DOC`.
"""

from __future__ import annotations

import math
import warnings

from nrcd.standardize.altitude import apply_meet_altitude, barometric_pressure_hpa_from_record
from nrcd.standardize.config import StandardizeConfig
from nrcd.standardize.context import RaceContext, XCRaceContext
from nrcd.standardize.detail import (
    StandardizeDetail,
    StandardizeStep,
    _step_additive,
    _step_multiplicative,
)
from nrcd.standardize.events import applies_weather_conversion, parse_event_distance_m
from nrcd.standardize.factors import riegel_convert, warn_incomplete_weather, weather_factor
from nrcd.standardize.grade import apply_course_grade_factor
from nrcd.standardize.sport import is_cross_country
from nrcd.standardize.time import parse_time
from nrcd.standardize.track import track_venue_factor
from nrcd.standardize.units import (
    DistanceUnit,
    GradeInput,
    TemperatureUnit,
    VenueAltitudeUnit,
    infer_listed_distance_m,
    parse_distance,
    reconcile_course_distance_m,
    temperature_to_fahrenheit,
    unlabeled_distance_number,
)
from nrcd.standardize.validation import (
    resolve_flag_alias,
    resolve_optional_alias,
    resolve_unit_alias,
    validate_distance_unit,
    validate_grade_input,
    validate_positive_distance_m,
    validate_standardize_gender,
    validate_temp_unit,
    validate_venue_altitude_unit,
)
from nrcd.standardize.wind import apply_wind


def apply_factors(
    time_sec: float,
    *,
    weather: float = 1.0,
    elevation: float = 1.0,
    altitude: float = 1.0,
    track: float = 1.0,
    wind: float = 1.0,
    wind_seconds: float = 0.0,
) -> float:
    """Multiply time by each multiplicative factor (pass 1.0 to skip).

    Pipeline wind is additive seconds, not a multiplier. Pass ``wind_seconds``
    for that calm-equivalent delta (positive = slower std after a tailwind).
    ``wind`` remains a multiplicative factor for callers that already use it.
    """
    if not math.isfinite(time_sec):
        return float("nan")
    t = time_sec
    for f in (weather, elevation, altitude, track, wind):
        t *= f
    return t + wind_seconds


def _resolve_time(time: float | int | str) -> float:
    return parse_time(time)


_XC_DISTANCE_HELP = (
    "pass reported_distance_m=8000, reported_distance=5 with distance_unit='km', "
    "or reported_distance='5k'"
)

_TARGET_DISTANCE_HELP = (
    "pass target_distance_m=8000, target_distance='8k', "
    "target_distance=8 with target_distance_unit='km', or target_distance=4.97 with target_distance_unit='mi'"
)


def _resolve_target_distance_m(
    *,
    target_distance_m: float | None,
    target_distance: float | int | str | None,
    target_distance_unit: DistanceUnit,
) -> float | None:
    if target_distance_m is not None and target_distance is not None:
        raise ValueError(
            "pass target_distance_m or target_distance for Riegel target, not both; "
            f"{_TARGET_DISTANCE_HELP}"
        )
    if target_distance_m is not None:
        validate_positive_distance_m(target_distance_m, field="target_distance_m")
        return target_distance_m
    if target_distance is not None:
        return parse_distance(target_distance, unit=target_distance_unit)
    return None


def _maybe_infer_listed_m(
    resolved_m: float | None,
    raw_value: float | int | str | None,
    *,
    unit: DistanceUnit,
    field: str,
    explicit_m: float | None,
) -> float | None:
    """Convert a short unlabeled meter listing such as 5 or 8 into race meters."""
    if resolved_m is None:
        return None
    raw = explicit_m if explicit_m is not None else raw_value
    if unit != "m" and explicit_m is None:
        return resolved_m
    if unlabeled_distance_number(raw) is None:
        return resolved_m
    inferred = infer_listed_distance_m(raw, unit="m", field=field, stacklevel=5)
    return resolved_m if inferred is None else inferred


def _reconcile_course_length_m(
    course_distance_m: float | None,
    reference_m: float | None,
) -> float | None:
    if course_distance_m is None:
        return None
    if reference_m is None:
        inferred = infer_listed_distance_m(
            course_distance_m, unit="m", field="course_distance_m", stacklevel=5
        )
        return course_distance_m if inferred is None else inferred
    reconciled = reconcile_course_distance_m(
        course_distance_m, reference_m, field="course_distance_m", stacklevel=5
    )
    return reference_m if reconciled is None else reconciled


def warn_disagreeing_times(time_sec: float | None, time_str: str | None) -> None:
    """Warn when both clock fields are set and they differ by more than 0.05 s."""
    if time_sec is None or time_str is None:
        return
    parsed = parse_time(time_str)
    if abs(float(time_sec) - parsed) > 0.05:
        warnings.warn(
            f"time_sec {float(time_sec):g} and time_str {time_str!r} disagree; using time_sec.",
            UserWarning,
            stacklevel=3,
        )


def _resolve_xc_distances(
    *,
    reported_distance_m: float | None,
    actual_distance_m: float | None,
    reported_distance: float | int | str | None,
    actual_distance: float | int | str | None,
    distance_unit: DistanceUnit,
    event_name: str | None = None,
) -> tuple[float, float]:
    if (
        reported_distance_m is None
        and actual_distance_m is None
        and reported_distance is None
        and actual_distance is None
        and not event_name
    ):
        raise ValueError(f"reported distance is required; {_XC_DISTANCE_HELP}")

    if reported_distance_m is not None and reported_distance is not None:
        raise ValueError("pass reported_distance_m or reported_distance, not both")
    if actual_distance_m is not None and actual_distance is not None:
        raise ValueError("pass actual_distance_m or actual_distance, not both")

    d_reported = reported_distance_m
    if d_reported is not None:
        validate_positive_distance_m(d_reported, field="reported_distance_m")
        d_reported = _maybe_infer_listed_m(
            d_reported,
            reported_distance_m,
            unit="m",
            field="reported_distance",
            explicit_m=reported_distance_m,
        )
    elif reported_distance is not None:
        d_reported = parse_distance(reported_distance, unit=distance_unit)
        d_reported = _maybe_infer_listed_m(
            d_reported,
            reported_distance,
            unit=distance_unit,
            field="reported_distance",
            explicit_m=None,
        )
    elif event_name:
        from nrcd.standardize.events import parse_event_distance_m

        d_reported = parse_event_distance_m(event_name)

    d_actual = actual_distance_m
    if d_actual is not None:
        validate_positive_distance_m(d_actual, field="actual_distance_m")
    elif actual_distance is not None:
        d_actual = parse_distance(actual_distance, unit=distance_unit)
    elif d_actual is None:
        d_actual = d_reported

    if d_reported is None and d_actual is not None:
        d_reported = d_actual
    if d_reported is None or d_actual is None:
        raise ValueError(f"reported distance is required; {_XC_DISTANCE_HELP}")
    return d_reported, d_actual


def _reconcile_actual_distance_m(
    actual_m: float | None,
    reference_m: float | None,
    *,
    actual_distance_m: float | None,
    actual_distance: float | int | str | None,
    distance_unit: DistanceUnit,
) -> float | None:
    """Reconcile a measured length that was supplied as unlabeled meters."""
    if actual_m is None:
        return None
    unlabeled_meters = actual_distance_m is not None or (
        actual_distance is not None
        and distance_unit == "m"
        and unlabeled_distance_number(actual_distance) is not None
    )
    if not unlabeled_meters:
        return actual_m
    return reconcile_course_distance_m(actual_m, reference_m, field="actual_distance")


def _resolve_optional_actual_distance_m(
    *,
    actual_distance_m: float | None,
    actual_distance: float | int | str | None,
    distance_unit: DistanceUnit,
) -> float | None:
    if actual_distance_m is not None and actual_distance is not None:
        raise ValueError("pass actual_distance_m or actual_distance, not both")
    if actual_distance_m is not None:
        validate_positive_distance_m(actual_distance_m, field="actual_distance_m")
        return float(actual_distance_m)
    if actual_distance is not None:
        return parse_distance(actual_distance, unit=distance_unit)
    return None


def _standardize_xc_core(
    time: float | int | str,
    *,
    gender: str,
    reported_distance_m: float | None = None,
    actual_distance_m: float | None = None,
    reported_distance: float | int | str | None = None,
    actual_distance: float | int | str | None = None,
    distance_unit: DistanceUnit = "m",
    temperature: float | None = None,
    dew_point: float | None = None,
    elevation_gain: float | None = None,
    elevation_loss: float | None = None,
    meet_altitude: float | None = None,
    meet_elevation: float | None = None,
    barometric_pressure: float | None = None,
    barometric_pressure_hpa: float | None = None,
    event_name: str | None = None,
    temp_unit: TemperatureUnit = "F",
    venue_altitude_unit: VenueAltitudeUnit | None = None,
    venue_elevation_unit: VenueAltitudeUnit | None = None,
    grade_input: GradeInput = "feet",
    course_distance_m: float | None = None,
    uphill_distance_m: float | None = None,
    downhill_distance_m: float | None = None,
    apply_weather: bool = True,
    apply_course_grade: bool = True,
    apply_elevation_grade: bool | None = None,
    apply_meet_altitude_correction: bool = True,
    target_distance_m: float | None = None,
    target_distance: float | int | str | None = None,
    target_distance_unit: DistanceUnit = "m",
    config: StandardizeConfig | None = None,
    collect_steps: bool = False,
) -> float | tuple[float, list[StandardizeStep]]:
    """Internal XC pipeline; set ``collect_steps=True`` for :func:`standardize_xc_detail`."""
    cfg = config or StandardizeConfig()
    meet_altitude = resolve_optional_alias(
        meet_altitude, meet_elevation, primary_name="meet_altitude", alias_name="meet_elevation"
    )
    venue_altitude_unit = resolve_unit_alias(
        venue_altitude_unit,
        venue_elevation_unit,
        default="ft",
        primary_name="venue_altitude_unit",
        alias_name="venue_elevation_unit",
    )
    apply_course_grade = resolve_flag_alias(
        apply_course_grade,
        apply_elevation_grade,
        primary_name="apply_course_grade",
        alias_name="apply_elevation_grade",
    )
    validate_standardize_gender(gender)
    validate_distance_unit(distance_unit)
    validate_distance_unit(target_distance_unit)
    validate_temp_unit(temp_unit)
    validate_venue_altitude_unit(venue_altitude_unit)
    validate_grade_input(grade_input)

    steps: list[StandardizeStep] = []
    t = _resolve_time(time)
    d_reported, d_actual = _resolve_xc_distances(
        reported_distance_m=reported_distance_m,
        actual_distance_m=actual_distance_m,
        reported_distance=reported_distance,
        actual_distance=actual_distance,
        distance_unit=distance_unit,
        event_name=event_name,
    )
    if actual_distance_m is not None or actual_distance is not None:
        reconciled = _reconcile_actual_distance_m(
            d_actual,
            d_reported,
            actual_distance_m=actual_distance_m,
            actual_distance=actual_distance,
            distance_unit=distance_unit,
        )
        d_actual = d_reported if reconciled is None else reconciled

    b = cfg.riegel_b(gender)

    if apply_weather:
        warn_incomplete_weather(temperature, dew_point, stacklevel=4)
        temp_f = temperature_to_fahrenheit(temperature, temp_unit)
        dew_f = temperature_to_fahrenheit(dew_point, temp_unit)
        wf = weather_factor(
            temp_f, dew_f, k=cfg.heat_k, threshold_f=cfg.heat_index_threshold_f
        )
        t_after = t * wf
        if collect_steps:
            steps.append(_step_multiplicative("weather", t, t_after))
        t = t_after

    course_distance_m = _reconcile_course_length_m(course_distance_m, d_actual)
    if apply_course_grade:
        t_after = apply_course_grade_factor(
            t,
            elevation_gain,
            elevation_loss,
            course_distance_m=d_actual if course_distance_m is None else course_distance_m,
            grade_input=grade_input,
            config=cfg,
            uphill_distance_m=uphill_distance_m,
            downhill_distance_m=downhill_distance_m,
        )
        if collect_steps:
            steps.append(_step_multiplicative("grade", t, t_after))
        t = t_after

    pb_hpa = barometric_pressure_hpa_from_record(
        {"barometric_pressure": barometric_pressure, "barometric_pressure_hpa": barometric_pressure_hpa}
    )
    if apply_meet_altitude_correction and meet_altitude is not None:
        # Peronnet uses the distance actually run, not the listed/event label.
        alt_event = f"{d_actual:g}m"
        t_after = apply_meet_altitude(
            t,
            alt_event,
            meet_altitude,
            gender,
            elevation_unit=venue_altitude_unit,
            barometric_pressure_hpa=pb_hpa,
        )
        if collect_steps:
            steps.append(_step_multiplicative("altitude", t, t_after))
        t = t_after

    # Time currently corresponds to the distance actually run.
    d_equiv = d_actual
    if d_reported > 0 and d_actual > 0 and abs(d_actual - d_reported) > 1:
        t_after = riegel_convert(t, d_actual, d_reported, b)
        if collect_steps:
            steps.append(
                _step_multiplicative(
                    "actual_distance",
                    t,
                    t_after,
                    note=f"{d_actual:.0f}m → {d_reported:.0f}m",
                )
            )
        t = t_after
        d_equiv = d_reported

    d_target = _resolve_target_distance_m(
        target_distance_m=target_distance_m,
        target_distance=target_distance,
        target_distance_unit=target_distance_unit,
    )
    if d_target is not None:
        d_target = _maybe_infer_listed_m(
            d_target,
            target_distance if target_distance_m is None else target_distance_m,
            unit="m" if target_distance_m is not None else target_distance_unit,
            field="target_distance",
            explicit_m=target_distance_m,
        )
    if d_target is not None:
        t_after = riegel_convert(t, d_equiv, d_target, b)
        if collect_steps:
            steps.append(
                _step_multiplicative(
                    "target_distance",
                    t,
                    t_after,
                    note=f"{d_equiv:.0f}m → {d_target:.0f}m",
                )
            )
        t = t_after

    if collect_steps:
        return t, steps
    return t


def standardize_xc(
    time: float | int | str,
    *,
    gender: str,
    reported_distance_m: float | None = None,
    actual_distance_m: float | None = None,
    reported_distance: float | int | str | None = None,
    actual_distance: float | int | str | None = None,
    distance_unit: DistanceUnit = "m",
    temperature: float | None = None,
    dew_point: float | None = None,
    elevation_gain: float | None = None,
    elevation_loss: float | None = None,
    meet_altitude: float | None = None,
    meet_elevation: float | None = None,
    barometric_pressure: float | None = None,
    barometric_pressure_hpa: float | None = None,
    event_name: str | None = None,
    temp_unit: TemperatureUnit = "F",
    venue_altitude_unit: VenueAltitudeUnit | None = None,
    venue_elevation_unit: VenueAltitudeUnit | None = None,
    grade_input: GradeInput = "feet",
    course_distance_m: float | None = None,
    uphill_distance_m: float | None = None,
    downhill_distance_m: float | None = None,
    apply_weather: bool = True,
    apply_course_grade: bool = True,
    apply_elevation_grade: bool | None = None,
    apply_meet_altitude_correction: bool = True,
    target_distance_m: float | None = None,
    target_distance: float | int | str | None = None,
    target_distance_unit: DistanceUnit = "m",
    config: StandardizeConfig | None = None,
) -> float:
    """Cross-country pipeline: weather → grade → altitude → optional Riegel target.

    XC and :func:`standardize_road` share weather, course grade, and meet-altitude
    steps. If measured length differs from the listed distance by more than 1 m,
    the time is Riegel-converted actual → reported first. Pass a **target
    distance** to then convert that listed-distance time to the target
    (e.g. a 5200 m women's course listed as 5000 m, then standardized to 6000 m).
    When omitted, the result stays at the reported race distance.

    Required
    --------
    time, gender, and a reported distance (``reported_distance_m``,
    ``reported_distance`` + ``distance_unit``, or ``event_name`` such as ``8000m``).

    ``time`` may be seconds or a clock string (``"22:15"``, ``"1:10:13"``).
    Distances accept meters (default), kilometers, or miles via ``distance_unit``,
    or string labels like ``"5k"`` and ``"8000m"``.

    Optional (factor = 1.0 if omitted)
    --------------------------------
    actual_distance_m / actual_distance, temperature, dew_point,
    elevation_gain, elevation_loss, meet_altitude, event_name,
    target_distance_m, target_distance, target_distance_unit,
    temp_unit, venue_altitude_unit, grade_input,
    course_distance_m, apply_* flags, config.

    Units (defaults match the NRCD database)
    ----------------------------------------
    temperature, dew_point     °F — pass ``temp_unit="C"`` for Celsius
    meet_altitude             feet (venue altitude) — ``venue_altitude_unit="m"`` for meters
    elevation_gain/loss        vertical feet over the course (default) —
                               ``grade_input="percent"`` or ``"m"`` for percent grade or meters
                               (not meet altitude)

    ``sport_name`` is not a parameter here; set it on :class:`RaceContext` when using
    :func:`standardize_seconds`. This function does not apply track wind or venue factors.

    See :func:`standardize_xc_detail` for a step-by-step breakdown.
    """
    result = _standardize_xc_core(
        time,
        gender=gender,
        reported_distance_m=reported_distance_m,
        actual_distance_m=actual_distance_m,
        reported_distance=reported_distance,
        actual_distance=actual_distance,
        distance_unit=distance_unit,
        temperature=temperature,
        dew_point=dew_point,
        elevation_gain=elevation_gain,
        elevation_loss=elevation_loss,
        meet_altitude=meet_altitude,
        meet_elevation=meet_elevation,
        barometric_pressure=barometric_pressure,
        barometric_pressure_hpa=barometric_pressure_hpa,
        event_name=event_name,
        temp_unit=temp_unit,
        venue_altitude_unit=venue_altitude_unit,
        venue_elevation_unit=venue_elevation_unit,
        grade_input=grade_input,
        course_distance_m=course_distance_m,
        uphill_distance_m=uphill_distance_m,
        downhill_distance_m=downhill_distance_m,
        apply_weather=apply_weather,
        apply_course_grade=apply_course_grade,
        apply_elevation_grade=apply_elevation_grade,
        apply_meet_altitude_correction=apply_meet_altitude_correction,
        target_distance_m=target_distance_m,
        target_distance=target_distance,
        target_distance_unit=target_distance_unit,
        config=config,
        collect_steps=False,
    )
    assert isinstance(result, float)
    return result


def standardize_xc_detail(
    time: float | int | str,
    *,
    gender: str,
    reported_distance_m: float | None = None,
    actual_distance_m: float | None = None,
    reported_distance: float | int | str | None = None,
    actual_distance: float | int | str | None = None,
    distance_unit: DistanceUnit = "m",
    temperature: float | None = None,
    dew_point: float | None = None,
    elevation_gain: float | None = None,
    elevation_loss: float | None = None,
    meet_altitude: float | None = None,
    meet_elevation: float | None = None,
    barometric_pressure: float | None = None,
    barometric_pressure_hpa: float | None = None,
    event_name: str | None = None,
    temp_unit: TemperatureUnit = "F",
    venue_altitude_unit: VenueAltitudeUnit | None = None,
    venue_elevation_unit: VenueAltitudeUnit | None = None,
    grade_input: GradeInput = "feet",
    course_distance_m: float | None = None,
    uphill_distance_m: float | None = None,
    downhill_distance_m: float | None = None,
    apply_weather: bool = True,
    apply_course_grade: bool = True,
    apply_elevation_grade: bool | None = None,
    apply_meet_altitude_correction: bool = True,
    target_distance_m: float | None = None,
    target_distance: float | int | str | None = None,
    target_distance_unit: DistanceUnit = "m",
    config: StandardizeConfig | None = None,
) -> StandardizeDetail:
    """Like :func:`standardize_xc`, returning each pipeline step."""
    raw = _resolve_time(time)
    result = _standardize_xc_core(
        time,
        gender=gender,
        reported_distance_m=reported_distance_m,
        actual_distance_m=actual_distance_m,
        reported_distance=reported_distance,
        actual_distance=actual_distance,
        distance_unit=distance_unit,
        temperature=temperature,
        dew_point=dew_point,
        elevation_gain=elevation_gain,
        elevation_loss=elevation_loss,
        meet_altitude=meet_altitude,
        meet_elevation=meet_elevation,
        barometric_pressure=barometric_pressure,
        barometric_pressure_hpa=barometric_pressure_hpa,
        event_name=event_name,
        temp_unit=temp_unit,
        venue_altitude_unit=venue_altitude_unit,
        venue_elevation_unit=venue_elevation_unit,
        grade_input=grade_input,
        course_distance_m=course_distance_m,
        uphill_distance_m=uphill_distance_m,
        downhill_distance_m=downhill_distance_m,
        apply_weather=apply_weather,
        apply_course_grade=apply_course_grade,
        apply_elevation_grade=apply_elevation_grade,
        apply_meet_altitude_correction=apply_meet_altitude_correction,
        target_distance_m=target_distance_m,
        target_distance=target_distance,
        target_distance_unit=target_distance_unit,
        config=config,
        collect_steps=True,
    )
    assert isinstance(result, tuple)
    std_sec, steps = result
    return StandardizeDetail(raw_sec=raw, std_sec=std_sec, steps=tuple(steps))


def _standardize_result_core(
    time: float | int | str,
    *,
    gender: str,
    event_name: str,
    sport_name: str,
    temperature: float | None = None,
    dew_point: float | None = None,
    elevation_gain: float | None = None,
    elevation_loss: float | None = None,
    meet_altitude: float | None = None,
    meet_elevation: float | None = None,
    barometric_pressure: float | None = None,
    barometric_pressure_hpa: float | None = None,
    lap_length_m: float | None = None,
    banked: bool | str | None = None,
    wind_mps: float | None = None,
    temp_unit: TemperatureUnit = "F",
    venue_altitude_unit: VenueAltitudeUnit | None = None,
    venue_elevation_unit: VenueAltitudeUnit | None = None,
    grade_input: GradeInput = "feet",
    course_distance_m: float | None = None,
    uphill_distance_m: float | None = None,
    downhill_distance_m: float | None = None,
    apply_weather: bool = True,
    apply_course_grade: bool = True,
    apply_elevation_grade: bool | None = None,
    apply_meet_altitude_correction: bool = True,
    venue_reference: str | None = None,
    actual_distance_m: float | None = None,
    actual_distance: float | int | str | None = None,
    distance_unit: DistanceUnit = "m",
    config: StandardizeConfig | None = None,
    collect_steps: bool = False,
) -> float | tuple[float, list[StandardizeStep]]:
    cfg = config or StandardizeConfig()
    meet_altitude = resolve_optional_alias(
        meet_altitude, meet_elevation, primary_name="meet_altitude", alias_name="meet_elevation"
    )
    venue_altitude_unit = resolve_unit_alias(
        venue_altitude_unit,
        venue_elevation_unit,
        default="ft",
        primary_name="venue_altitude_unit",
        alias_name="venue_elevation_unit",
    )
    apply_course_grade = resolve_flag_alias(
        apply_course_grade,
        apply_elevation_grade,
        primary_name="apply_course_grade",
        alias_name="apply_elevation_grade",
    )
    validate_standardize_gender(gender)
    validate_temp_unit(temp_unit)
    validate_venue_altitude_unit(venue_altitude_unit)
    validate_grade_input(grade_input)
    validate_distance_unit(distance_unit)
    if is_cross_country(sport_name):
        warnings.warn(
            "standardize_result does not apply XC distance conversion; "
            "use standardize_xc or standardize_seconds.",
            UserWarning,
            stacklevel=4,
        )

    steps: list[StandardizeStep] = []
    t = _resolve_time(time)
    d_event = parse_event_distance_m(event_name)
    d_actual = _resolve_optional_actual_distance_m(
        actual_distance_m=actual_distance_m,
        actual_distance=actual_distance,
        distance_unit=distance_unit,
    )
    if d_actual is not None:
        d_actual = _reconcile_actual_distance_m(
            d_actual,
            d_event,
            actual_distance_m=actual_distance_m,
            actual_distance=actual_distance,
            distance_unit=distance_unit,
        )
    if d_actual is None:
        d_actual = d_event

    t_after = apply_wind(t, event_name, gender, wind_mps, sport_name, config=cfg)
    if collect_steps:
        note = f"wind {wind_mps} m/s" if wind_mps is not None else None
        steps.append(_step_additive("wind", t, t_after, note=note))
    t = t_after

    if apply_weather and applies_weather_conversion(sport_name, event_name):
        warn_incomplete_weather(temperature, dew_point, stacklevel=4)
        temp_f = temperature_to_fahrenheit(temperature, temp_unit)
        dew_f = temperature_to_fahrenheit(dew_point, temp_unit)
        wf = weather_factor(
            temp_f, dew_f, k=cfg.heat_k, threshold_f=cfg.heat_index_threshold_f
        )
        t_after = t * wf
        if collect_steps:
            steps.append(_step_multiplicative("weather", t, t_after))
        t = t_after

    course_distance_m = _reconcile_course_length_m(
        course_distance_m, d_actual if d_actual is not None else d_event
    )
    if apply_course_grade and (elevation_gain is not None or elevation_loss is not None):
        if course_distance_m is not None and (
            not math.isfinite(course_distance_m) or course_distance_m <= 0
        ):
            raise ValueError(
                f"invalid course_distance_m {course_distance_m!r}: must be a positive finite distance"
            )
        d_course = course_distance_m
        if d_course is None:
            d_course = d_actual if d_actual is not None else d_event
        if d_course is not None and d_course > 0:
            t_after = apply_course_grade_factor(
                t,
                elevation_gain,
                elevation_loss,
                course_distance_m=d_course,
                grade_input=grade_input,
                config=cfg,
                uphill_distance_m=uphill_distance_m,
                downhill_distance_m=downhill_distance_m,
            )
            if collect_steps:
                steps.append(_step_multiplicative("grade", t, t_after))
            t = t_after
        else:
            warnings.warn(
                "Course grade skipped: set course_distance_m or an event_name that parses to meters.",
                UserWarning,
                stacklevel=4,
            )

    tvf = track_venue_factor(
        event_name,
        gender,
        lap_length_m=lap_length_m,
        banked=banked,
        sport_name=sport_name,
        venue_reference=venue_reference,
        config=cfg,
    )
    t_after = t * tvf
    if collect_steps:
        from nrcd.standardize.sport import is_indoor_track
        from nrcd.standardize.track import resolve_venue_reference

        ref_name = resolve_venue_reference(
            venue_reference,
            indoor=is_indoor_track(sport_name),
        )
        note = f"reference={ref_name}" if tvf != 1.0 else f"reference={ref_name} (unity)"
        steps.append(_step_multiplicative("track_venue", t, t_after, note=note))
    t = t_after

    pb_hpa = barometric_pressure_hpa_from_record(
        {"barometric_pressure": barometric_pressure, "barometric_pressure_hpa": barometric_pressure_hpa}
    )
    if apply_meet_altitude_correction and meet_altitude is not None:
        alt_event = f"{d_actual:g}m" if d_actual is not None else event_name
        t_after = apply_meet_altitude(
            t,
            alt_event,
            meet_altitude,
            gender,
            elevation_unit=venue_altitude_unit,
            barometric_pressure_hpa=pb_hpa,
        )
        if collect_steps:
            steps.append(_step_multiplicative("altitude", t, t_after))
        t = t_after

    if (
        d_event is not None
        and d_actual is not None
        and d_event > 0
        and d_actual > 0
        and abs(d_actual - d_event) > 1
    ):
        b = cfg.riegel_b(gender)
        t_after = riegel_convert(t, d_actual, d_event, b)
        if collect_steps:
            steps.append(
                _step_multiplicative(
                    "actual_distance",
                    t,
                    t_after,
                    note=f"{d_actual:.0f}m → {d_event:.0f}m",
                )
            )
        t = t_after

    if collect_steps:
        return t, steps
    return t


def standardize_result(
    time: float | int | str,
    *,
    gender: str,
    event_name: str,
    sport_name: str,
    temperature: float | None = None,
    dew_point: float | None = None,
    elevation_gain: float | None = None,
    elevation_loss: float | None = None,
    meet_altitude: float | None = None,
    meet_elevation: float | None = None,
    barometric_pressure: float | None = None,
    barometric_pressure_hpa: float | None = None,
    lap_length_m: float | None = None,
    banked: bool | str | None = None,
    wind_mps: float | None = None,
    temp_unit: TemperatureUnit = "F",
    venue_altitude_unit: VenueAltitudeUnit | None = None,
    venue_elevation_unit: VenueAltitudeUnit | None = None,
    grade_input: GradeInput = "feet",
    course_distance_m: float | None = None,
    uphill_distance_m: float | None = None,
    downhill_distance_m: float | None = None,
    apply_weather: bool = True,
    apply_course_grade: bool = True,
    apply_elevation_grade: bool | None = None,
    apply_meet_altitude_correction: bool = True,
    venue_reference: str | None = None,
    actual_distance_m: float | None = None,
    actual_distance: float | int | str | None = None,
    distance_unit: DistanceUnit = "m",
    config: StandardizeConfig | None = None,
) -> float:
    """Low-level pipeline: wind → weather → course grade → track venue → meet altitude.

    Prefer the sport-specific helpers — :func:`standardize_road`,
    :func:`standardize_outdoor_track`, :func:`standardize_indoor_track` — instead of
    passing ``sport_name`` yourself. Cross country uses :func:`standardize_xc`.

    Required
    --------
    time, gender, event_name, sport_name

    ``time`` may be seconds (``10.5``), a clock string (``"4:12.00"``, ``"15:30.00"``),
    or a numeric string (``"10.52"``).

    ``sport_name`` controls which steps run:

    - **Outdoor Track** (contains ``outdoor`` and ``track``): sprint wind when ``wind_mps`` set;
      weather on mid-distance and longer events only.
    - **Indoor Track** (contains ``indoor``): NCAA track type from ``lap_length_m`` /
      ``banked``; reference = banked/oversized; no wind; no weather.
    - **Road** (contains ``road`` or ``marathon``): weather, grade, altitude; optional
      measured-length Riegel to the listed event distance.

    Optional
    --------
    temperature + dew_point (both required for weather step),
    elevation_gain / elevation_loss (road and XC-style courses; vertical feet default),
    meet_altitude (venue altitude ft),     lap_length_m, banked, wind_mps,
    venue_reference (``banked_oversized`` | ``indoor_flat`` | ``outdoor_flat_400m``),
    grade_input, course_distance_m (defaults from event_name distance),
    actual_distance_m / actual_distance (measured length), apply_weather, config.

    See :func:`standardize_result_detail` for a step-by-step breakdown.
    """
    result = _standardize_result_core(
        time,
        gender=gender,
        event_name=event_name,
        sport_name=sport_name,
        temperature=temperature,
        dew_point=dew_point,
        elevation_gain=elevation_gain,
        elevation_loss=elevation_loss,
        meet_altitude=meet_altitude,
        meet_elevation=meet_elevation,
        barometric_pressure=barometric_pressure,
        barometric_pressure_hpa=barometric_pressure_hpa,
        lap_length_m=lap_length_m,
        banked=banked,
        wind_mps=wind_mps,
        temp_unit=temp_unit,
        venue_altitude_unit=venue_altitude_unit,
        venue_elevation_unit=venue_elevation_unit,
        grade_input=grade_input,
        course_distance_m=course_distance_m,
        uphill_distance_m=uphill_distance_m,
        downhill_distance_m=downhill_distance_m,
        apply_weather=apply_weather,
        apply_course_grade=apply_course_grade,
        apply_elevation_grade=apply_elevation_grade,
        apply_meet_altitude_correction=apply_meet_altitude_correction,
        venue_reference=venue_reference,
        actual_distance_m=actual_distance_m,
        actual_distance=actual_distance,
        distance_unit=distance_unit,
        config=config,
        collect_steps=False,
    )
    assert isinstance(result, float)
    return result


def standardize_result_detail(
    time: float | int | str,
    *,
    gender: str,
    event_name: str,
    sport_name: str,
    temperature: float | None = None,
    dew_point: float | None = None,
    elevation_gain: float | None = None,
    elevation_loss: float | None = None,
    meet_altitude: float | None = None,
    meet_elevation: float | None = None,
    barometric_pressure: float | None = None,
    barometric_pressure_hpa: float | None = None,
    lap_length_m: float | None = None,
    banked: bool | str | None = None,
    wind_mps: float | None = None,
    temp_unit: TemperatureUnit = "F",
    venue_altitude_unit: VenueAltitudeUnit | None = None,
    venue_elevation_unit: VenueAltitudeUnit | None = None,
    grade_input: GradeInput = "feet",
    course_distance_m: float | None = None,
    uphill_distance_m: float | None = None,
    downhill_distance_m: float | None = None,
    apply_weather: bool = True,
    apply_course_grade: bool = True,
    apply_elevation_grade: bool | None = None,
    apply_meet_altitude_correction: bool = True,
    venue_reference: str | None = None,
    actual_distance_m: float | None = None,
    actual_distance: float | int | str | None = None,
    distance_unit: DistanceUnit = "m",
    config: StandardizeConfig | None = None,
) -> StandardizeDetail:
    """Like :func:`standardize_result`, returning each pipeline step."""
    raw = _resolve_time(time)
    result = _standardize_result_core(
        time,
        gender=gender,
        event_name=event_name,
        sport_name=sport_name,
        temperature=temperature,
        dew_point=dew_point,
        elevation_gain=elevation_gain,
        elevation_loss=elevation_loss,
        meet_altitude=meet_altitude,
        meet_elevation=meet_elevation,
        barometric_pressure=barometric_pressure,
        barometric_pressure_hpa=barometric_pressure_hpa,
        lap_length_m=lap_length_m,
        banked=banked,
        wind_mps=wind_mps,
        temp_unit=temp_unit,
        venue_altitude_unit=venue_altitude_unit,
        venue_elevation_unit=venue_elevation_unit,
        grade_input=grade_input,
        course_distance_m=course_distance_m,
        uphill_distance_m=uphill_distance_m,
        downhill_distance_m=downhill_distance_m,
        apply_weather=apply_weather,
        apply_course_grade=apply_course_grade,
        apply_elevation_grade=apply_elevation_grade,
        apply_meet_altitude_correction=apply_meet_altitude_correction,
        venue_reference=venue_reference,
        actual_distance_m=actual_distance_m,
        actual_distance=actual_distance,
        distance_unit=distance_unit,
        config=config,
        collect_steps=True,
    )
    assert isinstance(result, tuple)
    std_sec, steps = result
    return StandardizeDetail(raw_sec=raw, std_sec=std_sec, steps=tuple(steps))


def standardize_road(
    time: float | int | str,
    *,
    gender: str,
    event_name: str,
    sport_name: str = "Road",
    **kwargs: object,
) -> float:
    """Road / marathon: weather → course grade → meet altitude.

    Same weather, grade, and altitude corrections as :func:`standardize_xc`, but
    distance comes from ``event_name`` and there is **no Riegel target step**.
    Pass ``actual_distance`` when the measured course length differs from the
    listed event distance. Use :func:`standardize_xc` for cross country.
    """
    kwargs.pop("sport_name", None)
    return standardize_result(
        time,
        gender=gender,
        event_name=event_name,
        sport_name=sport_name,
        **kwargs,  # type: ignore[arg-type]
    )


def standardize_outdoor_track(
    time: float | int | str,
    *,
    gender: str,
    event_name: str,
    **kwargs: object,
) -> float:
    """Outdoor track: wind → weather → grade → venue → meet altitude.

    Sprint wind applies when ``wind_mps`` is set and ``event_name`` is a sprint
    (≤400 m). Weather applies to mid-distance and longer outdoor events.
    Default venue reference is outdoor 400 m flat; pass
    ``venue_reference`` to compare to NCAA banked/oversized or indoor flat.
    Use :func:`~nrcd.standardize.compare_venue_references` for all refs at once.
    """
    kwargs.pop("sport_name", None)
    return standardize_result(
        time,
        gender=gender,
        event_name=event_name,
        sport_name="Outdoor Track",
        **kwargs,  # type: ignore[arg-type]
    )


def standardize_indoor_track(
    time: float | int | str,
    *,
    gender: str,
    event_name: str,
    **kwargs: object,
) -> float:
    """Indoor track: grade → NCAA venue → meet altitude.

    ``lap_length_m`` and ``banked`` select NCAA track type (undersized / flat /
    banked-oversized). Default reference is banked/oversized; pass
    ``venue_reference`` (``indoor_flat`` | ``outdoor_flat_400m``) to compare or
    override. Use :func:`~nrcd.standardize.compare_venue_references` for all refs
    at once. Wind is ignored even if passed.
    """
    kwargs.pop("sport_name", None)
    return standardize_result(
        time,
        gender=gender,
        event_name=event_name,
        sport_name="Indoor Track",
        **kwargs,  # type: ignore[arg-type]
    )


def standardize_seconds(ctx: RaceContext) -> float:
    """Standardize from :class:`RaceContext` — XC, road, or track."""
    validate_standardize_gender(ctx.gender)
    warn_disagreeing_times(ctx.time_sec, ctx.time_str)
    t = ctx.time_sec
    if t is None and ctx.time_str is not None:
        t = parse_time(ctx.time_str)
    if t is None:
        raise ValueError("time is required: set time_sec or time_str on RaceContext")

    use_xc = ctx.pipeline() == "xc"

    if use_xc:
        xc_kwargs: dict = {
            "reported_distance_m": ctx.reported_distance_m,
            "actual_distance_m": ctx.actual_distance_m,
            "reported_distance": ctx.reported_distance,
            "actual_distance": ctx.actual_distance,
            "distance_unit": ctx.distance_unit,
        }
        if isinstance(ctx, XCRaceContext):
            if ctx.reported_distance_m is not None and ctx.reported_distance is not None:
                raise ValueError("pass reported_distance_m or reported_distance, not both")
            if ctx.actual_distance_m is not None and ctx.actual_distance is not None:
                raise ValueError("pass actual_distance_m or actual_distance, not both")
            d_rep = ctx.reported_or_event_m()
            if d_rep is not None:
                xc_kwargs["reported_distance_m"] = d_rep
                xc_kwargs["actual_distance_m"] = ctx.actual_or_reported_m()
                xc_kwargs["reported_distance"] = None
                xc_kwargs["actual_distance"] = None
        elif xc_kwargs["reported_distance_m"] is None and xc_kwargs["reported_distance"] is None and ctx.event_name:
            parsed = parse_event_distance_m(ctx.event_name)
            if parsed is not None:
                xc_kwargs["reported_distance_m"] = parsed

        has_xc_distance = (
            xc_kwargs["reported_distance_m"] is not None
            or xc_kwargs["reported_distance"] is not None
        )
        if has_xc_distance:
            return standardize_xc(
                t,
                gender=ctx.gender,
                temperature=ctx.temperature,
                dew_point=ctx.dew_point,
                elevation_gain=ctx.elevation_gain,
                elevation_loss=ctx.elevation_loss,
                meet_altitude=ctx.meet_altitude,
                barometric_pressure=ctx.barometric_pressure,
                barometric_pressure_hpa=ctx.barometric_pressure_hpa,
                event_name=ctx.event_name,
                temp_unit=ctx.temp_unit,
                venue_altitude_unit=ctx.venue_altitude_unit,
                grade_input=ctx.grade_input,
                course_distance_m=ctx.course_distance_m,
                uphill_distance_m=ctx.uphill_distance_m,
                downhill_distance_m=ctx.downhill_distance_m,
                target_distance_m=ctx.target_distance_m,
                target_distance=ctx.target_distance,
                target_distance_unit=ctx.target_distance_unit,
                apply_weather=ctx.apply_weather,
                apply_course_grade=ctx.apply_course_grade,
                apply_meet_altitude_correction=ctx.apply_meet_altitude_correction,
                config=ctx.config,
                **xc_kwargs,
            )
        if is_cross_country(ctx.sport_name) or isinstance(ctx, XCRaceContext):
            raise ValueError(
                "cannot resolve XC distance: set reported_distance_m, reported_distance "
                "(e.g. '5k'), or an event_name that parses to meters"
            )

    if ctx.event_name and ctx.sport_name:
        return standardize_result(
            t,
            gender=ctx.gender,
            event_name=ctx.event_name,
            sport_name=ctx.sport_name,
            temperature=ctx.temperature,
            dew_point=ctx.dew_point,
            meet_altitude=ctx.meet_altitude,
            barometric_pressure=ctx.barometric_pressure,
            barometric_pressure_hpa=ctx.barometric_pressure_hpa,
            lap_length_m=ctx.lap_length_m,
            banked=ctx.banked,
            wind_mps=ctx.wind_mps,
            venue_reference=ctx.venue_reference,
            elevation_gain=ctx.elevation_gain,
            elevation_loss=ctx.elevation_loss,
            grade_input=ctx.grade_input,
            course_distance_m=ctx.course_distance_m,
            uphill_distance_m=ctx.uphill_distance_m,
            downhill_distance_m=ctx.downhill_distance_m,
            actual_distance_m=ctx.actual_distance_m,
            actual_distance=ctx.actual_distance,
            distance_unit=ctx.distance_unit,
            temp_unit=ctx.temp_unit,
            venue_altitude_unit=ctx.venue_altitude_unit,
            apply_weather=ctx.apply_weather,
            apply_course_grade=ctx.apply_course_grade,
            apply_meet_altitude_correction=ctx.apply_meet_altitude_correction,
            config=ctx.config,
        )

    raise ValueError(
        "cannot standardize RaceContext: for XC set reported_distance_m, reported_distance, "
        "or event_name with sport_name='Cross Country'; for road/outdoor/indoor track set "
        "event_name and sport_name (or use standardize_road / standardize_outdoor_track / "
        "standardize_indoor_track directly)"
    )


def standardize_seconds_detail(ctx: RaceContext) -> StandardizeDetail:
    """Like :func:`standardize_seconds`, returning each pipeline step."""
    validate_standardize_gender(ctx.gender)
    warn_disagreeing_times(ctx.time_sec, ctx.time_str)
    t = ctx.time_sec
    if t is None and ctx.time_str is not None:
        t = parse_time(ctx.time_str)
    if t is None:
        raise ValueError("time is required: set time_sec or time_str on RaceContext")

    use_xc = ctx.pipeline() == "xc"

    if use_xc:
        xc_kwargs: dict = {
            "reported_distance_m": ctx.reported_distance_m,
            "actual_distance_m": ctx.actual_distance_m,
            "reported_distance": ctx.reported_distance,
            "actual_distance": ctx.actual_distance,
            "distance_unit": ctx.distance_unit,
        }
        if isinstance(ctx, XCRaceContext):
            if ctx.reported_distance_m is not None and ctx.reported_distance is not None:
                raise ValueError("pass reported_distance_m or reported_distance, not both")
            if ctx.actual_distance_m is not None and ctx.actual_distance is not None:
                raise ValueError("pass actual_distance_m or actual_distance, not both")
            d_rep = ctx.reported_or_event_m()
            if d_rep is not None:
                xc_kwargs["reported_distance_m"] = d_rep
                xc_kwargs["actual_distance_m"] = ctx.actual_or_reported_m()
                xc_kwargs["reported_distance"] = None
                xc_kwargs["actual_distance"] = None
        elif xc_kwargs["reported_distance_m"] is None and xc_kwargs["reported_distance"] is None and ctx.event_name:
            parsed = parse_event_distance_m(ctx.event_name)
            if parsed is not None:
                xc_kwargs["reported_distance_m"] = parsed

        has_xc_distance = (
            xc_kwargs["reported_distance_m"] is not None
            or xc_kwargs["reported_distance"] is not None
        )
        if has_xc_distance:
            return standardize_xc_detail(
                t,
                gender=ctx.gender,
                temperature=ctx.temperature,
                dew_point=ctx.dew_point,
                elevation_gain=ctx.elevation_gain,
                elevation_loss=ctx.elevation_loss,
                meet_altitude=ctx.meet_altitude,
                barometric_pressure=ctx.barometric_pressure,
                barometric_pressure_hpa=ctx.barometric_pressure_hpa,
                event_name=ctx.event_name,
                temp_unit=ctx.temp_unit,
                venue_altitude_unit=ctx.venue_altitude_unit,
                grade_input=ctx.grade_input,
                course_distance_m=ctx.course_distance_m,
                uphill_distance_m=ctx.uphill_distance_m,
                downhill_distance_m=ctx.downhill_distance_m,
                target_distance_m=ctx.target_distance_m,
                target_distance=ctx.target_distance,
                target_distance_unit=ctx.target_distance_unit,
                apply_weather=ctx.apply_weather,
                apply_course_grade=ctx.apply_course_grade,
                apply_meet_altitude_correction=ctx.apply_meet_altitude_correction,
                config=ctx.config,
                **xc_kwargs,
            )
        if is_cross_country(ctx.sport_name) or isinstance(ctx, XCRaceContext):
            raise ValueError(
                "cannot resolve XC distance: set reported_distance_m, reported_distance "
                "(e.g. '5k'), or an event_name that parses to meters"
            )

    if ctx.event_name and ctx.sport_name:
        return standardize_result_detail(
            t,
            gender=ctx.gender,
            event_name=ctx.event_name,
            sport_name=ctx.sport_name,
            temperature=ctx.temperature,
            dew_point=ctx.dew_point,
            meet_altitude=ctx.meet_altitude,
            barometric_pressure=ctx.barometric_pressure,
            barometric_pressure_hpa=ctx.barometric_pressure_hpa,
            lap_length_m=ctx.lap_length_m,
            banked=ctx.banked,
            wind_mps=ctx.wind_mps,
            venue_reference=ctx.venue_reference,
            elevation_gain=ctx.elevation_gain,
            elevation_loss=ctx.elevation_loss,
            grade_input=ctx.grade_input,
            course_distance_m=ctx.course_distance_m,
            uphill_distance_m=ctx.uphill_distance_m,
            downhill_distance_m=ctx.downhill_distance_m,
            actual_distance_m=ctx.actual_distance_m,
            actual_distance=ctx.actual_distance,
            distance_unit=ctx.distance_unit,
            temp_unit=ctx.temp_unit,
            venue_altitude_unit=ctx.venue_altitude_unit,
            apply_weather=ctx.apply_weather,
            apply_course_grade=ctx.apply_course_grade,
            apply_meet_altitude_correction=ctx.apply_meet_altitude_correction,
            config=ctx.config,
        )

    raise ValueError(
        "cannot standardize RaceContext: for XC set reported_distance_m, reported_distance, "
        "or event_name with sport_name='Cross Country'; for road/outdoor/indoor track set "
        "event_name and sport_name (or use standardize_road / standardize_outdoor_track / "
        "standardize_indoor_track directly)"
    )

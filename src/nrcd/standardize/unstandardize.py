"""Inverse standardization — convert a std time to expected raw time at a meet."""

from __future__ import annotations

import math

from nrcd.standardize.altitude import barometric_pressure_hpa_from_record, meet_altitude_factor
from nrcd.standardize.config import StandardizeConfig
from nrcd.standardize.context import RaceContext, XCRaceContext
from nrcd.standardize.events import applies_weather_conversion, parse_event_distance_m
from nrcd.standardize.factors import riegel_convert, warn_incomplete_weather, weather_factor
from nrcd.standardize.grade import course_grade_factor, warn_one_sided_course_grade
from nrcd.standardize.pipeline import (
    _maybe_infer_listed_m,
    _reconcile_actual_distance_m,
    _reconcile_course_length_m,
    _resolve_optional_actual_distance_m,
    _resolve_target_distance_m,
    _resolve_time,
    _resolve_xc_distances,
    warn_disagreeing_times,
)
from nrcd.standardize.sport import is_cross_country
from nrcd.standardize.time import parse_time
from nrcd.standardize.track import track_venue_factor
from nrcd.standardize.units import (
    DistanceUnit,
    GradeInput,
    TemperatureUnit,
    VenueAltitudeUnit,
    temperature_to_fahrenheit,
)
from nrcd.standardize.validation import (
    resolve_flag_alias,
    resolve_optional_alias,
    resolve_unit_alias,
    validate_distance_unit,
    validate_grade_input,
    validate_standardize_gender,
    validate_temp_unit,
    validate_venue_altitude_unit,
)
from nrcd.standardize.wind import (
    applies_wind_conversion,
    parse_wind_mps,
    wind_delta_seconds_at_speed,
)


def _divide_by_factor(time_sec: float, factor: float) -> float:
    if not math.isfinite(time_sec):
        return time_sec
    if factor == 0 or not math.isfinite(factor):
        return float("nan")
    if factor == 1.0:
        return time_sec
    return time_sec / factor


def _unstandardize_result_core(
    std_time: float | int | str,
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
    """Apply inverse pipeline steps (reverse of :func:`~nrcd.standardize.standardize_result`)."""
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

    t = _resolve_time(std_time)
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

    if (
        d_event is not None
        and d_actual is not None
        and d_event > 0
        and d_actual > 0
        and abs(d_actual - d_event) > 1
    ):
        t = riegel_convert(t, d_event, d_actual, cfg.riegel_b(gender))

    pb_hpa = barometric_pressure_hpa_from_record(
        {"barometric_pressure": barometric_pressure, "barometric_pressure_hpa": barometric_pressure_hpa}
    )
    if apply_meet_altitude_correction and meet_altitude is not None:
        alt_event = f"{d_actual:g}m" if d_actual is not None else event_name
        af = meet_altitude_factor(
            alt_event,
            meet_altitude,
            gender,
            elevation_unit=venue_altitude_unit,
            barometric_pressure_hpa=pb_hpa,
        )
        t = _divide_by_factor(t, af)

    tvf = track_venue_factor(
        event_name,
        gender,
        lap_length_m=lap_length_m,
        banked=banked,
        sport_name=sport_name,
        venue_reference=venue_reference,
        config=cfg,
    )
    t = _divide_by_factor(t, tvf)

    if apply_course_grade and (elevation_gain is not None or elevation_loss is not None):
        if course_distance_m is not None and (
            not math.isfinite(course_distance_m) or course_distance_m <= 0
        ):
            raise ValueError(
                f"invalid course_distance_m {course_distance_m!r}: must be a positive finite distance"
            )
        d_course = _reconcile_course_length_m(
            course_distance_m, d_actual if d_actual is not None else d_event
        )
        if d_course is None:
            d_course = d_actual if d_actual is not None else d_event
        if d_course is not None and d_course > 0:
            warn_one_sided_course_grade(elevation_gain, elevation_loss, stacklevel=3)
            gf = course_grade_factor(
                elevation_gain,
                elevation_loss,
                course_distance_m=d_course,
                grade_input=grade_input,
                config=cfg,
                uphill_distance_m=uphill_distance_m,
                downhill_distance_m=downhill_distance_m,
            )
            t = _divide_by_factor(t, gf)

    if apply_weather and applies_weather_conversion(sport_name, event_name):
        warn_incomplete_weather(temperature, dew_point, stacklevel=4)
        temp_f = temperature_to_fahrenheit(temperature, temp_unit)
        dew_f = temperature_to_fahrenheit(dew_point, temp_unit)
        wf = weather_factor(
            temp_f, dew_f, k=cfg.heat_k, threshold_f=cfg.heat_index_threshold_f
        )
        t = _divide_by_factor(t, wf)

    if applies_wind_conversion(event_name, sport_name):
        w = parse_wind_mps(wind_mps)
        if w is not None:
            d = parse_event_distance_m(event_name)
            if d is not None:
                cap = cfg.wind_max_mps
                if abs(w) > cap:
                    w = math.copysign(cap, w)
                delta = wind_delta_seconds_at_speed(w, d, gender, cap_mps=cap)
                t = t - delta if w >= 0 else t + delta

    return t


def _unstandardize_xc_core(
    std_time: float | int | str,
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
    """Apply inverse XC pipeline (reverse of :func:`~nrcd.standardize.standardize_xc`)."""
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

    t = _resolve_time(std_time)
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

    length_mismatch = d_reported > 0 and d_actual > 0 and abs(d_actual - d_reported) > 1
    d_equiv = d_reported if length_mismatch else d_actual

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
        t = riegel_convert(t, d_target, d_equiv, b)

    if length_mismatch:
        t = riegel_convert(t, d_reported, d_actual, b)

    pb_hpa = barometric_pressure_hpa_from_record(
        {"barometric_pressure": barometric_pressure, "barometric_pressure_hpa": barometric_pressure_hpa}
    )
    if apply_meet_altitude_correction and meet_altitude is not None:
        alt_event = f"{d_actual:g}m"
        af = meet_altitude_factor(
            alt_event,
            meet_altitude,
            gender,
            elevation_unit=venue_altitude_unit,
            barometric_pressure_hpa=pb_hpa,
        )
        t = _divide_by_factor(t, af)

    if apply_course_grade and (elevation_gain is not None or elevation_loss is not None):
        warn_one_sided_course_grade(elevation_gain, elevation_loss, stacklevel=3)
        d_course = _reconcile_course_length_m(course_distance_m, d_actual)
        gf = course_grade_factor(
            elevation_gain,
            elevation_loss,
            course_distance_m=d_actual if d_course is None else d_course,
            grade_input=grade_input,
            config=cfg,
            uphill_distance_m=uphill_distance_m,
            downhill_distance_m=downhill_distance_m,
        )
        t = _divide_by_factor(t, gf)

    if apply_weather:
        warn_incomplete_weather(temperature, dew_point, stacklevel=4)
        temp_f = temperature_to_fahrenheit(temperature, temp_unit)
        dew_f = temperature_to_fahrenheit(dew_point, temp_unit)
        wf = weather_factor(
            temp_f, dew_f, k=cfg.heat_k, threshold_f=cfg.heat_index_threshold_f
        )
        t = _divide_by_factor(t, wf)

    return t


def unstandardize_result(
    std_time: float | int | str,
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
    """Predict clock time at a meet from a standardized time.

    Use when you have a std time (past result or fitness level) and want the
    **expected raw time** at another meet or an upcoming race — pass that
    meet's weather, course grade, altitude, wind, and track venue
    (``lap_length_m``, ``banked``, ``venue_reference`` on indoor/outdoor track).

    Inverse of :func:`~nrcd.standardize.standardize_result`. Keep
    ``target_distance_m`` and distance fields aligned with how ``std_time`` was
    computed.
    """
    return _unstandardize_result_core(
        std_time,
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
    )


def unstandardize_xc(
    std_time: float | int | str,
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
    """Predict raw XC clock time at a meet from a standardized time.

    Pass the **upcoming meet's** forecast temperature, course profile, meet
    altitude, and race distance. Inverse of :func:`~nrcd.standardize.standardize_xc`.
    """
    return _unstandardize_xc_core(
        std_time,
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
    )


def unstandardize_road(
    std_time: float | int | str,
    *,
    gender: str,
    event_name: str,
    sport_name: str = "Road",
    **kwargs: object,
) -> float:
    """Road / marathon — expected raw time at a meet from a std time."""
    kwargs.pop("sport_name", None)
    return unstandardize_result(
        std_time,
        gender=gender,
        event_name=event_name,
        sport_name=sport_name,
        **kwargs,  # type: ignore[arg-type]
    )


def unstandardize_outdoor_track(
    std_time: float | int | str,
    *,
    gender: str,
    event_name: str,
    **kwargs: object,
) -> float:
    """Outdoor track — expected raw time at a meet (wind, weather, venue, altitude)."""
    kwargs.pop("sport_name", None)
    return unstandardize_result(
        std_time,
        gender=gender,
        event_name=event_name,
        sport_name="Outdoor Track",
        **kwargs,  # type: ignore[arg-type]
    )


def unstandardize_indoor_track(
    std_time: float | int | str,
    *,
    gender: str,
    event_name: str,
    **kwargs: object,
) -> float:
    """Indoor track — expected raw time at a meet (lap length, banking, venue ref)."""
    kwargs.pop("sport_name", None)
    return unstandardize_result(
        std_time,
        gender=gender,
        event_name=event_name,
        sport_name="Indoor Track",
        **kwargs,  # type: ignore[arg-type]
    )


def unstandardize_seconds(ctx: RaceContext) -> float:
    """Predict meet clock time from a std time on ``RaceContext`` fields."""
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
            return unstandardize_xc(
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
        return unstandardize_result(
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
        "cannot unstandardize RaceContext: for XC set reported_distance_m, reported_distance, "
        "or event_name with sport_name='Cross Country'; for road/outdoor/indoor track set "
        "event_name and sport_name"
    )

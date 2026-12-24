"""Course grade gain/loss (XC and road) — distinct from meet altitude."""

from __future__ import annotations

import math
import warnings

from nrcd.standardize.config import StandardizeConfig
from nrcd.standardize.factors import elevation_factor, weighted_elevation_factor
from nrcd.standardize.units import (
    GradeInput,
    allocate_grade_runs_m,
    grade_percent_from_feet,
    grade_percent_from_meters,
    resolve_grade_percent,
)


def warn_one_sided_course_grade(
    elevation_gain: float | None,
    elevation_loss: float | None,
    *,
    stacklevel: int = 2,
) -> None:
    """Warn when only gain or only loss is set (implies all-uphill or all-downhill)."""

    def _active(x: float | None) -> bool:
        if x is None:
            return False
        try:
            v = float(x)
        except (TypeError, ValueError):
            return False
        return math.isfinite(v) and v != 0

    has_gain = _active(elevation_gain)
    has_loss = _active(elevation_loss)

    if has_gain and not has_loss:
        warnings.warn(
            "Only elevation_gain is set: the grade adjustment assumes the entire course "
            "is uphill (no downhill). Add elevation_loss for out-and-back or rolling courses.",
            UserWarning,
            stacklevel=stacklevel,
        )
    elif has_loss and not has_gain:
        warnings.warn(
            "Only elevation_loss is set: the grade adjustment assumes the entire course "
            "is downhill (no uphill). Add elevation_gain for balanced or rolling courses.",
            UserWarning,
            stacklevel=stacklevel,
        )


def _validate_grade_amount(value: float | None, *, field: str) -> None:
    if value is None:
        return
    try:
        amount = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid {field} {value!r}: use a non-negative finite number") from exc
    if not math.isfinite(amount) or amount < 0:
        raise ValueError(f"invalid {field} {value!r}: use a non-negative finite number")


def course_grade_factor(
    elevation_gain: float | None,
    elevation_loss: float | None,
    *,
    course_distance_m: float,
    grade_input: GradeInput = "feet",
    config: StandardizeConfig | None = None,
    uphill_distance_m: float | None = None,
    downhill_distance_m: float | None = None,
) -> float:
    """Standardization multiplier for course grade (1.0 when gain/loss omitted).

    ``grade_input="percent"`` uses the course-level Maurer product
    ``gain_base^g × loss_base^l``. Feet and meters split the measured course
    into climb and descent runs, convert each side to grade percent, and
    weight the Maurer factors by those shares:

    ``f_hill = (d_up/d)·gain_base^g + (d_down/d)·loss_base^l + d_flat/d``

    The pipelines apply ``1 / f_hill``. Equal gain and loss (e.g. 400 ft /
    400 ft) still yields a factor ``< 1``, so the adjusted time is faster than
    flat, because uphill cost and downhill credit are not equal. Net uphill is
    harder than flat; net downhill is faster than flat.

    Optional ``uphill_distance_m`` / ``downhill_distance_m`` set the climb and
    descent run lengths when they are known. Any remaining length is flat.
    """
    if elevation_gain is None and elevation_loss is None:
        return 1.0
    _validate_grade_amount(elevation_gain, field="elevation_gain")
    _validate_grade_amount(elevation_loss, field="elevation_loss")
    if not math.isfinite(course_distance_m) or course_distance_m <= 0:
        raise ValueError(
            f"invalid course_distance_m {course_distance_m!r}: must be a positive finite distance"
        )
    cfg = config or StandardizeConfig()
    if grade_input == "percent":
        gain_pct, loss_pct = resolve_grade_percent(
            elevation_gain,
            elevation_loss,
            grade_input=grade_input,
            course_distance_m=course_distance_m,
        )
        if gain_pct is None and loss_pct is None:
            return 1.0
        return elevation_factor(
            gain_pct,
            loss_pct,
            gain_base=cfg.elevation_gain_base,
            loss_base=cfg.elevation_loss_base,
        )
    up_run, down_run = allocate_grade_runs_m(
        elevation_gain,
        elevation_loss,
        course_distance_m,
        uphill_distance_m=uphill_distance_m,
        downhill_distance_m=downhill_distance_m,
    )
    if grade_input == "m":
        gain_pct, _ = grade_percent_from_meters(elevation_gain, None, up_run)
        _, loss_pct = grade_percent_from_meters(None, elevation_loss, down_run)
    else:
        gain_pct, _ = grade_percent_from_feet(elevation_gain, None, up_run)
        _, loss_pct = grade_percent_from_feet(None, elevation_loss, down_run)
    if gain_pct is None and loss_pct is None:
        return 1.0
    up_frac = 0.0 if up_run is None else up_run / course_distance_m
    down_frac = 0.0 if down_run is None else down_run / course_distance_m
    return weighted_elevation_factor(
        gain_pct,
        loss_pct,
        uphill_fraction=up_frac,
        downhill_fraction=down_frac,
        gain_base=cfg.elevation_gain_base,
        loss_base=cfg.elevation_loss_base,
    )


def apply_course_grade_factor(
    time_sec: float,
    elevation_gain: float | None,
    elevation_loss: float | None,
    *,
    course_distance_m: float,
    grade_input: GradeInput = "feet",
    config: StandardizeConfig | None = None,
    warn_one_sided: bool = True,
    uphill_distance_m: float | None = None,
    downhill_distance_m: float | None = None,
) -> float:
    """Apply the course-grade standardization factor (XC and road).

    A course that is harder than flat produces a **faster** adjusted time,
    matching weather and altitude corrections. Net downhill is easier than
    flat, so the standardized time is slower.
    """
    if not math.isfinite(time_sec):
        return time_sec
    if elevation_gain is None and elevation_loss is None:
        return time_sec
    _validate_grade_amount(elevation_gain, field="elevation_gain")
    _validate_grade_amount(elevation_loss, field="elevation_loss")
    if warn_one_sided:
        warn_one_sided_course_grade(elevation_gain, elevation_loss, stacklevel=3)
    f = course_grade_factor(
        elevation_gain,
        elevation_loss,
        course_distance_m=course_distance_m,
        grade_input=grade_input,
        config=config,
        uphill_distance_m=uphill_distance_m,
        downhill_distance_m=downhill_distance_m,
    )
    return time_sec * f

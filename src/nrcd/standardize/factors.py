"""Multiplicative adjustment factors (weather, grade, Riegel)."""

from __future__ import annotations

import math
import warnings

from nrcd.standardize.config import StandardizeConfig

_DEFAULT = StandardizeConfig()


def _finite_or_none(x: float | None) -> float | None:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def heat_index(temp_f: float | None, dew_f: float | None) -> float | None:
    """Heat index H = T + D (both in °F), used by NRCD weather model."""
    t = _finite_or_none(temp_f)
    d = _finite_or_none(dew_f)
    if t is None or d is None:
        return None
    return t + d


def heat_slowdown_percent(
    heat_index_f: float,
    *,
    threshold_f: float = _DEFAULT.heat_index_threshold_f,
    k: float = _DEFAULT.heat_k,
) -> float:
    """Percent slowdown above threshold: k × (H − threshold)²."""
    if heat_index_f <= threshold_f:
        return 0.0
    return k * (heat_index_f - threshold_f) ** 2


def weather_factor(
    temp_f: float | None,
    dew_f: float | None,
    *,
    k: float | None = None,
    threshold_f: float = _DEFAULT.heat_index_threshold_f,
) -> float:
    """Multiplicative factor; < 1 when H = T + D (°F) exceeds 100."""
    h = heat_index(temp_f, dew_f)
    if h is None or h <= threshold_f:
        return 1.0
    coeff = _DEFAULT.heat_k if k is None else k
    pct = heat_slowdown_percent(h, threshold_f=threshold_f, k=coeff)
    # Keep the multiplier positive so unstandardize can invert it.
    return max(1.0 - pct / 100.0, 1e-6)


def warn_incomplete_weather(
    temperature: float | None,
    dew_point: float | None,
    *,
    stacklevel: int = 3,
) -> None:
    """Warn when only one of temperature / dew point is set (weather step skipped)."""
    t_set = temperature is not None
    d_set = dew_point is not None
    if t_set != d_set:
        warnings.warn(
            "Weather correction needs both temperature and dew_point; skipped.",
            UserWarning,
            stacklevel=stacklevel,
        )


def elevation_factor(
    gain_pct: float | None,
    loss_pct: float | None,
    *,
    gain_base: float = _DEFAULT.elevation_gain_base,
    loss_base: float = _DEFAULT.elevation_loss_base,
) -> float:
    """Maurer grade standardization multiplier from percent gain/loss.

    Maurer (2018) hill-time factor is ``gain_base^g × loss_base^l`` (``> 1`` on
    a net-harder course). This helper returns the reciprocal used by the
    pipelines, so multiplying a race time by the result maps hills onto a flat
    reference: equal gain and loss yields a **faster** adjusted time.
    """
    g = 0.0 if gain_pct is None else float(gain_pct)
    loss = 0.0 if loss_pct is None else float(loss_pct)
    if not math.isfinite(g) or g < 0:
        raise ValueError(f"invalid gain percent {gain_pct!r}: use a non-negative finite grade")
    if not math.isfinite(loss) or loss < 0:
        raise ValueError(f"invalid loss percent {loss_pct!r}: use a non-negative finite grade")
    hill = (gain_base**g) * (loss_base**loss)
    if hill == 0.0 or not math.isfinite(hill):
        return 1.0
    return 1.0 / hill


def weighted_elevation_factor(
    gain_pct: float | None,
    loss_pct: float | None,
    *,
    uphill_fraction: float,
    downhill_fraction: float,
    gain_base: float = _DEFAULT.elevation_gain_base,
    loss_base: float = _DEFAULT.elevation_loss_base,
) -> float:
    """Distance-weighted Maurer standardization multiplier.

    Climb and descent occupy ``uphill_fraction`` and ``downhill_fraction`` of
    the course; any remainder is treated as flat. Equal gain and loss still
    yields a factor ``< 1`` because ``gain_base > 1`` costs more than
    ``loss_base < 1`` returns.
    """
    g = 0.0 if gain_pct is None else float(gain_pct)
    loss = 0.0 if loss_pct is None else float(loss_pct)
    up = float(uphill_fraction)
    down = float(downhill_fraction)
    if not math.isfinite(g) or g < 0:
        raise ValueError(f"invalid gain percent {gain_pct!r}: use a non-negative finite grade")
    if not math.isfinite(loss) or loss < 0:
        raise ValueError(f"invalid loss percent {loss_pct!r}: use a non-negative finite grade")
    if not math.isfinite(up) or up < 0 or not math.isfinite(down) or down < 0:
        raise ValueError("uphill and downhill fractions must be non-negative finite numbers")
    if up + down > 1.0 + 1e-9:
        raise ValueError(
            "uphill_distance_m + downhill_distance_m cannot exceed the measured course length"
        )
    flat = max(0.0, 1.0 - up - down)
    hill = up * (gain_base**g) + down * (loss_base**loss) + flat
    if hill == 0.0 or not math.isfinite(hill):
        return 1.0
    return 1.0 / hill


def riegel_convert(
    seconds: float,
    d_actual: float,
    d_target: float,
    b: float,
) -> float:
    if not math.isfinite(seconds) or d_actual <= 0 or d_target <= 0:
        return float("nan")
    return seconds * (d_target / d_actual) ** b


def riegel_exponent(gender: str, config: StandardizeConfig | None = None) -> float:
    cfg = config or _DEFAULT
    return cfg.riegel_b(gender)


def xc_target_distance_m(gender: str, config: StandardizeConfig | None = None) -> float:
    """Default XC Riegel target distance in meters (8000 M / 6000 F from config)."""
    cfg = config or _DEFAULT
    return cfg.xc_target_m(gender)

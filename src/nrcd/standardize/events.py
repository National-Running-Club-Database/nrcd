"""Event name parsing and classification."""

from __future__ import annotations

import re

_MARATHON_M = 42195.0
_HALF_MARATHON_M = 21097.5
_METERS_PER_KM = 1000.0
_METERS_PER_MILE = 1609.34

_MILE_LABELS = frozenset({"mile", "1 mile", "1 mi", "one mile"})
_MILE_METER_LABELS = frozenset({"1609m", "1609.3m", "1609.34m", "1609.344m"})


def event_category(event_name: str) -> str:
    """sprint | mid_distance | distance | relay | field | other."""
    n = str(event_name).lower()

    if any(k in n for k in ("4x", "relay", "smr", "dmr", "swedish")):
        return "relay"

    if any(k in n for k in ("jump", "put", "throw", "vault", "discus", "javelin", "hammer")):
        return "field"

    if "hurdle" in n:
        return "sprint"

    if "steeple" in n:
        return "distance"

    if any(k in n for k in ("marathon", "half marathon", "10 mile", "14 mile")):
        return "distance"
    if re.search(r"\d+\s*mile|4 mile|5 mile|2 mile", n) or n.strip() in _MILE_LABELS:
        return "distance"

    dist_m = parse_event_distance_m(event_name)
    if dist_m is not None:
        if dist_m <= 400:
            return "sprint"
        if dist_m <= 1000:
            return "mid_distance"
        return "distance"

    if re.search(r"\d+(?:\.\d+)?\s*k(?:m)?\b", n):
        return "distance"

    return "other"


def parse_event_distance_m(event_name: str | None) -> float | None:
    """Distance in meters from event label (e.g. ``8000m``, ``110m Hurdles``).

    ``1600m`` is 1600 m. ``Mile`` / ``1609m`` are 1609.34 m. A bare number
    such as ``8`` or ``13.1`` uses the same unlabeled km/mile rules as listed
    distances.
    """
    if event_name is None:
        return None
    event_name = str(event_name).strip().replace(",", "")
    lower = re.sub(r"[-_/]+", " ", event_name.lower())
    lower = re.sub(r"\s+", " ", lower).strip()
    compact = lower.replace(" ", "")

    if lower in _MILE_LABELS or compact in _MILE_METER_LABELS or compact in {"1609.0m", "1609.00m"}:
        return _METERS_PER_MILE
    mile = re.search(r"(\d+(?:\.\d+)?)\s*(?:miles?|mi)\b", lower)
    if mile:
        return float(mile.group(1)) * _METERS_PER_MILE
    if "half marathon" in lower or "1 2 marathon" in lower:
        return _HALF_MARATHON_M
    if "ultra" in lower and "marathon" in lower:
        return None
    if "marathon" in lower:
        return _MARATHON_M

    # ``60m Hurdles``, ``200 m hurdles``, ``60mh``, ``200MH``.
    hurdles = re.search(
        r"(\d+(?:\.\d+)?)\s*(?:meters?|m)\s*h(?:urdles?)?\b",
        lower,
    )
    if hurdles and "hurdle" in lower:
        return float(hurdles.group(1))
    compact_hurdles = re.fullmatch(r"(\d+(?:\.\d+)?)m(?:eters?)?h(?:urdles?)?", compact)
    if compact_hurdles:
        return float(compact_hurdles.group(1))

    # ``m`` / ``meters``, not the ``m`` in ``km``.
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:meters?\b|(?<!k)m\b)", event_name, re.I)
    if m:
        return float(m.group(1))

    k_match = re.search(r"(\d+(?:\.\d+)?)\s*k(?:m)?\b", lower)
    if k_match:
        return float(k_match.group(1)) * _METERS_PER_KM

    # Bare numbers such as ``8``, ``4.97``, or ``13.1`` use the unlabeled listing rules.
    if re.fullmatch(r"\d+(?:\.\d+)?", compact):
        from nrcd.standardize.units import infer_listed_distance_m

        return infer_listed_distance_m(float(compact), unit="m", field="event_name", warn=False)
    return None


def applies_altitude_conversion(event_name: str | None) -> bool:
    if event_name is None:
        return False
    if parse_event_distance_m(event_name) is None:
        return False
    cat = event_category(str(event_name))
    return cat not in ("field", "relay")


def applies_weather_conversion(sport_name: str | None, event_name: str | None = None) -> bool:
    """Heat correction: XC and road always; outdoor track mid-distance and up; not indoor.

    Outdoor sprints/hurdles (≤400 m), relays, and field events skip weather.
    """
    from nrcd.standardize.sport import is_indoor_track, is_outdoor_track

    if is_indoor_track(sport_name):
        return False
    if is_outdoor_track(sport_name):
        if event_name is None:
            return False
        return event_category(str(event_name)) in ("mid_distance", "distance")
    return True

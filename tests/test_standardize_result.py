"""Track-specific standardization tests."""

import pytest

from nrcd.standardize import standardize_result


def test_indoor_venue_factor():
    raw = 21.80
    std = standardize_result(
        raw,
        gender="M",
        event_name="200m",
        sport_name="Indoor Track",
        lap_length_m=200,
        banked=True,
    )
    # Banked 200 m → 400 m standard: lap + banking factors net to ~1.
    assert std == pytest.approx(raw)


def test_wind_outdoor_only():
    raw = 10.50
    outdoor = standardize_result(
        raw, gender="M", event_name="100m", sport_name="Outdoor Track", wind_mps=2.0,
    )
    indoor = standardize_result(
        raw, gender="M", event_name="100m", sport_name="Indoor Track", wind_mps=2.0,
    )
    assert outdoor != raw
    assert indoor == raw


def test_wind_scales_above_2mps():
    from nrcd.standardize.wind import wind_calm_equivalent_seconds

    raw = 10.50
    at_2 = wind_calm_equivalent_seconds(raw, 2.0, 100.0, "M")
    at_3 = wind_calm_equivalent_seconds(raw, 3.0, 100.0, "M")
    at_4 = wind_calm_equivalent_seconds(raw, 4.0, 100.0, "M")
    assert at_3 > at_2
    assert at_4 > at_3


def test_headwind_calm_equivalent_is_faster():
    raw = 10.50
    head = standardize_result(
        raw, gender="M", event_name="100m", sport_name="Outdoor Track", wind_mps=-1.5,
    )
    tail = standardize_result(
        raw, gender="M", event_name="100m", sport_name="Outdoor Track", wind_mps=1.5,
    )
    assert head < raw < tail


def test_weather_skipped_on_sprint_and_indoor():
    from nrcd.standardize import standardize_indoor_track, standardize_outdoor_track

    hot = dict(temperature=90, dew_point=70)
    assert standardize_outdoor_track(10.50, gender="M", event_name="100m", **hot) == pytest.approx(10.50)
    assert standardize_indoor_track(
        120.0, gender="M", event_name="800m", lap_length_m=200, banked=True, **hot
    ) == pytest.approx(120.0)
    assert standardize_outdoor_track(120.0, gender="M", event_name="800m", **hot) < 120.0

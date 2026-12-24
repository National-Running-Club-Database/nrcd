"""Event name parsing tests."""

import pytest

from nrcd.standardize.events import applies_altitude_conversion, parse_event_distance_m
from nrcd.standardize import standardize_road


def test_parse_event_distance_m_hurdles_and_marathons():
    assert parse_event_distance_m("110m Hurdles") == 110.0
    assert parse_event_distance_m("60m Hurdles") == 60.0
    assert parse_event_distance_m("200m Hurdles") == 200.0
    assert parse_event_distance_m("60 m hurdles") == 60.0
    assert parse_event_distance_m("200MH") == 200.0
    assert parse_event_distance_m("55m Hurdles") == 55.0
    assert parse_event_distance_m("100m Hurdles") == 100.0
    assert parse_event_distance_m("Half Marathon") == pytest.approx(21097.5)
    assert parse_event_distance_m("Marathon") == pytest.approx(42195.0)
    assert parse_event_distance_m("8000m") == 8000.0
    assert parse_event_distance_m("5k") == pytest.approx(5000.0)
    assert parse_event_distance_m("10k") == pytest.approx(10000.0)
    assert parse_event_distance_m("3k Steeple") == pytest.approx(3000.0)
    assert parse_event_distance_m("Ultra Marathon") is None
    assert parse_event_distance_m("1600m") == 1600.0
    assert parse_event_distance_m("Mile") == pytest.approx(1609.34)
    assert parse_event_distance_m("1609m") == pytest.approx(1609.34)
    assert parse_event_distance_m("10km") == pytest.approx(10000.0)
    assert parse_event_distance_m("1600 meters") == 1600.0
    assert parse_event_distance_m("10 mile") == pytest.approx(16093.4)
    assert parse_event_distance_m("5 miles") == pytest.approx(8046.7)
    assert parse_event_distance_m("8mi") == pytest.approx(12874.72)
    assert parse_event_distance_m("10,000m") == 10000.0
    assert parse_event_distance_m("1,500m") == 1500.0
    assert parse_event_distance_m("Half-Marathon") == pytest.approx(21097.5)
    assert parse_event_distance_m("1/2 Marathon") == pytest.approx(21097.5)
    assert parse_event_distance_m("10-mile") == pytest.approx(16093.4)
    assert parse_event_distance_m("10 mile run") == pytest.approx(16093.4)
    assert parse_event_distance_m("1609.0m") == pytest.approx(1609.34)
    assert parse_event_distance_m("1609 m") == pytest.approx(1609.34)
    assert parse_event_distance_m("8") == pytest.approx(8000.0)
    assert parse_event_distance_m("4.97") == pytest.approx(4.97 * 1609.34)
    assert parse_event_distance_m("13.1") == pytest.approx(13.1 * 1609.34)
    assert parse_event_distance_m("60") == 60.0


def test_applies_weather_conversion_gating():
    from nrcd.standardize.events import applies_weather_conversion

    assert applies_weather_conversion("Road", "Half Marathon") is True
    assert applies_weather_conversion("Outdoor Track", "800m") is True
    assert applies_weather_conversion("Outdoor Track", "100m") is False
    assert applies_weather_conversion("Indoor Track", "800m") is False


def test_applies_altitude_conversion_for_half_marathon():
    assert applies_altitude_conversion("Half Marathon") is True
    assert applies_altitude_conversion("5k") is True
    assert applies_altitude_conversion("Team Score") is False


def test_standardize_road_half_marathon_grade_applies():
    raw = 5130.0
    no_grade = standardize_road(
        raw,
        gender="F",
        event_name="Half Marathon",
        temperature=55,
        dew_point=48,
    )
    with_grade = standardize_road(
        raw,
        gender="F",
        event_name="Half Marathon",
        temperature=55,
        dew_point=48,
        elevation_gain=400,
        elevation_loss=400,
    )
    assert with_grade != no_grade
    assert with_grade < no_grade


def test_mixed_gender_raises_on_standardize_road():
    with pytest.raises(ValueError, match="MIXED"):
        standardize_road("1:25:30", gender="MIXED", event_name="Half Marathon")


def test_standardize_road_measured_length_riegel():
    raw = 1200.0
    std = standardize_road(
        raw, gender="M", event_name="5k", actual_distance_m=5100,
    )
    assert std == pytest.approx(raw * (5000 / 5100) ** 1.055)


def test_standardize_road_10_mile_applies_altitude():
    raw = 3600.0
    std = standardize_road(
        raw, gender="M", event_name="10 mile", meet_altitude=5000, apply_weather=False
    )
    assert std < raw


def test_standardize_road_5k_grade_applies():
    raw = 1200.0
    no_grade = standardize_road(raw, gender="M", event_name="5k")
    with_grade = standardize_road(
        raw, gender="M", event_name="5k", elevation_gain=80, elevation_loss=80,
    )
    assert with_grade != no_grade


def test_xc_race_context_event_name_5k():
    from nrcd import XCRaceContext, standardize_seconds

    std = standardize_seconds(
        XCRaceContext(time_str="22:15", gender="M", event_name="5k"),
    )
    assert std > 0

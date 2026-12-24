"""Miles/km vs meters course-length checks."""

import pytest

from nrcd.standardize import (
    parse_time,
    standardize_indoor_track,
    standardize_outdoor_track,
    standardize_road,
    standardize_xc,
    unstandardize_road,
    unstandardize_xc,
)
from nrcd.standardize.units import METERS_PER_MILE, reconcile_course_distance_m


def test_half_marathon_miles_stored_as_meters():
    raw = 5400.0
    miles_m = 13.3 * METERS_PER_MILE
    with pytest.warns(UserWarning, match="looks like mi"):
        mixed = standardize_road(
            raw,
            gender="M",
            event_name="Half Marathon",
            actual_distance_m=13.3,
            apply_weather=False,
        )
    explicit = standardize_road(
        raw,
        gender="M",
        event_name="Half Marathon",
        actual_distance_m=miles_m,
        apply_weather=False,
    )
    assert mixed == pytest.approx(explicit)
    assert mixed < 6000


def test_xc_km_length_stored_as_meters():
    raw = 1500.0
    with pytest.warns(UserWarning, match="looks like km"):
        mixed = standardize_xc(
            raw,
            gender="F",
            reported_distance_m=5000,
            actual_distance_m=5.2,
            apply_weather=False,
            apply_course_grade=False,
            apply_meet_altitude_correction=False,
        )
    explicit = standardize_xc(
        raw,
        gender="F",
        reported_distance_m=5000,
        actual_distance_m=5200,
        apply_weather=False,
        apply_course_grade=False,
        apply_meet_altitude_correction=False,
    )
    assert mixed == pytest.approx(explicit)


def test_measured_meters_near_listed_distance_stay_meters():
    raw = 1500.0
    std = standardize_xc(
        raw,
        gender="F",
        reported_distance_m=5000,
        actual_distance_m=5200,
        target_distance_m=6000,
        apply_weather=False,
        apply_course_grade=False,
        apply_meet_altitude_correction=False,
    )
    assert std == pytest.approx(raw * (6000 / 5200) ** 1.08)


def test_unlabeled_miles_are_not_reinterpreted():
    raw = 5400.0
    std = standardize_road(
        raw,
        gender="M",
        event_name="Half Marathon",
        actual_distance=13.3,
        distance_unit="mi",
        apply_weather=False,
    )
    expected = standardize_road(
        raw,
        gender="M",
        event_name="Half Marathon",
        actual_distance_m=13.3 * METERS_PER_MILE,
        apply_weather=False,
    )
    assert std == pytest.approx(expected)


def test_implausible_short_length_skips_riegel():
    raw = 1500.0
    with pytest.warns(UserWarning, match="measured-length conversion skipped"):
        std = standardize_xc(
            raw,
            gender="M",
            reported_distance_m=5000,
            actual_distance_m=13.3,
            apply_weather=False,
            apply_course_grade=False,
            apply_meet_altitude_correction=False,
        )
    assert std == pytest.approx(raw)


def test_unlabeled_mile_fractions_convert_to_miles():
    cases = (
        (4.97, 4.97 * METERS_PER_MILE),
        (9.3, 9.3 * METERS_PER_MILE),
        (13.1, 13.1 * METERS_PER_MILE),
        (26.2, 26.2 * METERS_PER_MILE),
    )
    for listed, meters in cases:
        with pytest.warns(UserWarning, match="looks like mi"):
            converted = standardize_xc(
                1500,
                gender="M",
                reported_distance=listed,
                apply_weather=False,
                apply_course_grade=False,
                apply_meet_altitude_correction=False,
            )
        explicit = standardize_xc(
            1500,
            gender="M",
            reported_distance_m=meters,
            apply_weather=False,
            apply_course_grade=False,
            apply_meet_altitude_correction=False,
        )
        assert converted == pytest.approx(explicit)


def test_unlabeled_km_fractions_stay_kilometers():
    with pytest.warns(UserWarning, match="looks like km"):
        converted = standardize_xc(
            1500,
            gender="M",
            reported_distance=21.1,
            apply_weather=False,
            apply_course_grade=False,
            apply_meet_altitude_correction=False,
        )
    explicit = standardize_xc(
        1500,
        gender="M",
        reported_distance_m=21100,
        apply_weather=False,
        apply_course_grade=False,
        apply_meet_altitude_correction=False,
    )
    assert converted == pytest.approx(explicit)


def test_unlabeled_five_warns_that_miles_are_also_possible():
    with pytest.warns(UserWarning, match="5 mi would be"):
        standardize_xc(
            1500,
            gender="M",
            reported_distance=5,
            apply_weather=False,
            apply_course_grade=False,
            apply_meet_altitude_correction=False,
        )


def test_short_reported_meters_convert_to_km():
    with pytest.warns(UserWarning, match="looks like km"):
        converted = standardize_xc(
            1500,
            gender="M",
            reported_distance=5,
            apply_weather=False,
            apply_course_grade=False,
            apply_meet_altitude_correction=False,
        )
    explicit = standardize_xc(
        1500,
        gender="M",
        reported_distance_m=5000,
        apply_weather=False,
        apply_course_grade=False,
        apply_meet_altitude_correction=False,
    )
    assert converted == pytest.approx(explicit)


def test_short_reported_meters_do_not_explode_target_riegel():
    with pytest.warns(UserWarning, match="looks like km"):
        std = standardize_xc(
            1500,
            gender="M",
            reported_distance_m=5,
            target_distance_m=8,
            apply_weather=False,
            apply_course_grade=False,
            apply_meet_altitude_correction=False,
        )
    expected = standardize_xc(
        1500,
        gender="M",
        reported_distance_m=5000,
        target_distance_m=8000,
        apply_weather=False,
        apply_course_grade=False,
        apply_meet_altitude_correction=False,
    )
    assert std == pytest.approx(expected)
    assert std < 4000


def test_sprint_far_measured_length_skips_riegel():
    raw = 48.0
    with pytest.warns(UserWarning, match="measured-length conversion skipped"):
        std = standardize_outdoor_track(
            raw,
            gender="M",
            event_name="400m",
            actual_distance_m=50,
        )
    assert std == pytest.approx(raw)


def test_unlabeled_five_on_8000m_is_kilometers():
    with pytest.warns(UserWarning, match="looks like km"):
        mixed = standardize_xc(
            1500,
            gender="M",
            reported_distance_m=8000,
            actual_distance_m=5,
            apply_weather=False,
            apply_course_grade=False,
            apply_meet_altitude_correction=False,
        )
    explicit = standardize_xc(
        1500,
        gender="M",
        reported_distance_m=8000,
        actual_distance_m=5000,
        apply_weather=False,
        apply_course_grade=False,
        apply_meet_altitude_correction=False,
    )
    assert mixed == pytest.approx(explicit)


def test_short_course_distance_does_not_explode_grade():
    raw = 1600.0
    with pytest.warns(UserWarning, match="looks like km"):
        mixed = standardize_xc(
            raw,
            gender="M",
            reported_distance_m=8000,
            elevation_gain=400,
            elevation_loss=400,
            course_distance_m=5.2,
            apply_weather=False,
            apply_meet_altitude_correction=False,
        )
    explicit = standardize_xc(
        raw,
        gender="M",
        reported_distance_m=8000,
        elevation_gain=400,
        elevation_loss=400,
        course_distance_m=5200,
        apply_weather=False,
        apply_meet_altitude_correction=False,
    )
    assert mixed == pytest.approx(explicit)
    assert mixed > 100


def test_xc_event_name_supplies_listed_distance():
    expected = standardize_xc(
        1500,
        gender="M",
        reported_distance_m=8000,
        apply_weather=False,
        apply_course_grade=False,
        apply_meet_altitude_correction=False,
    )
    std = standardize_xc(
        1500,
        gender="M",
        event_name="8000m",
        apply_weather=False,
        apply_course_grade=False,
        apply_meet_altitude_correction=False,
    )
    assert std == pytest.approx(expected)


def test_unstandardize_half_marathon_miles_roundtrip():
    raw = 5400.0
    kwargs = dict(
        gender="M",
        event_name="Half Marathon",
        actual_distance_m=13.3,
        apply_weather=False,
    )
    with pytest.warns(UserWarning, match="looks like mi"):
        std = standardize_road(raw, **kwargs)
    with pytest.warns(UserWarning, match="looks like mi"):
        back = unstandardize_road(std, **kwargs)
    assert back == pytest.approx(raw, rel=1e-9)


def test_unstandardize_xc_km_length_roundtrip():
    raw = parse_time("24:10")
    kwargs = dict(
        gender="F",
        reported_distance_m=5000,
        actual_distance_m=5.2,
        apply_weather=False,
        apply_course_grade=False,
        apply_meet_altitude_correction=False,
    )
    with pytest.warns(UserWarning, match="looks like km"):
        std = standardize_xc(raw, **kwargs)
    with pytest.warns(UserWarning, match="looks like km"):
        back = unstandardize_xc(std, **kwargs)
    assert back == pytest.approx(raw, rel=1e-9)


def test_reconcile_keeps_meter_course_lengths():
    assert reconcile_course_distance_m(5200, 5000, warn=False) == 5200
    assert reconcile_course_distance_m(13.3, 21097.5, warn=False) == pytest.approx(
        13.3 * METERS_PER_MILE
    )
    assert reconcile_course_distance_m(5.2, 5000, warn=False) == pytest.approx(5200)
    assert reconcile_course_distance_m(60, 60, warn=False) == 60
    assert reconcile_course_distance_m(200, 200, warn=False) == 200
    assert reconcile_course_distance_m(100, 100, warn=False) == 100
    assert reconcile_course_distance_m(50, 400, warn=False) is None
    assert reconcile_course_distance_m(5, 8000, warn=False) == pytest.approx(5000)
    assert reconcile_course_distance_m(4.97, 8000, warn=False) == pytest.approx(
        4.97 * METERS_PER_MILE
    )
    assert reconcile_course_distance_m(9.3, 15000, warn=False) == pytest.approx(
        9.3 * METERS_PER_MILE
    )


def test_hurdle_meter_lengths_are_not_miles_or_km():
    raw = 8.50
    listed = standardize_outdoor_track(
        raw, gender="M", event_name="60m Hurdles", wind_mps=1.0
    )
    measured_60 = standardize_outdoor_track(
        raw, gender="M", event_name="60m Hurdles", actual_distance_m=60, wind_mps=1.0
    )
    measured_200 = standardize_outdoor_track(
        raw, gender="F", event_name="200m Hurdles", actual_distance_m=200, wind_mps=-1.0
    )
    listed_200 = standardize_outdoor_track(
        raw, gender="F", event_name="200m Hurdles", wind_mps=-1.0
    )
    indoor_60 = standardize_indoor_track(
        raw, gender="M", event_name="60m Hurdles", lap_length_m=200, banked=True
    )
    indoor_200 = standardize_indoor_track(
        raw, gender="F", event_name="200m Hurdles", lap_length_m=200, banked=True
    )
    assert measured_60 == pytest.approx(listed)
    assert measured_200 == pytest.approx(listed_200)
    assert indoor_60 == pytest.approx(raw)
    assert indoor_200 == pytest.approx(raw)
    assert listed != pytest.approx(raw)

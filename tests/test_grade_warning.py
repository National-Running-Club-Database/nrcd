import warnings

import pytest

from nrcd.standardize import (
    apply_course_grade_factor,
    course_grade_factor,
    elevation_factor,
    standardize_xc,
    weighted_elevation_factor,
)
from nrcd.standardize.grade import warn_one_sided_course_grade
from nrcd.standardize.units import resolve_grade_percent


def test_warn_one_sided_gain_only():
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        warn_one_sided_course_grade(2.0, None)
        assert len(w) == 1
        assert "elevation_loss" in str(w[0].message).lower()


def test_no_warn_when_both_sides():
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        warn_one_sided_course_grade(2.0, 1.0)
        assert len(w) == 0


def test_apply_course_grade_factor():
    out = apply_course_grade_factor(
        1000.0, 2.0, 1.0, course_distance_m=8000, grade_input="percent",
    )
    assert out == pytest.approx(1000.0 / ((1.04**2) * 0.9633))


def test_course_grade_factor_matches_elevation_factor():
    g, l = resolve_grade_percent(2.0, 1.0, grade_input="percent", course_distance_m=8000)
    assert course_grade_factor(
        2.0, 1.0, course_distance_m=8000, grade_input="percent",
    ) == pytest.approx(elevation_factor(g, l))
    g, l = resolve_grade_percent(20, 20, grade_input="feet", course_distance_m=8000)
    assert course_grade_factor(20, 20, course_distance_m=8000) == pytest.approx(
        weighted_elevation_factor(g, l, uphill_fraction=0.5, downhill_fraction=0.5)
    )


def test_meet_elevation_alias_still_accepted():
    from nrcd.standardize import standardize_xc

    a = standardize_xc(
        1600.0, gender="M", reported_distance_m=8000, meet_altitude=5200,
        apply_weather=False, apply_course_grade=False,
    )
    b = standardize_xc(
        1600.0, gender="M", reported_distance_m=8000, meet_elevation=5200,
        apply_weather=False, apply_elevation_grade=False,
    )
    assert a == b


def test_equal_gain_loss_20ft_makes_std_faster():
    raw = 1600.0
    std = standardize_xc(
        raw,
        gender="M",
        reported_distance_m=8000,
        elevation_gain=20,
        elevation_loss=20,
        apply_weather=False,
        apply_meet_altitude_correction=False,
    )
    assert std < raw


def test_net_uphill_and_net_downhill_are_not_the_same():
    raw = 25 * 60.0
    uphill = apply_course_grade_factor(
        raw, 400, 150, course_distance_m=8000, warn_one_sided=False,
    )
    downhill = apply_course_grade_factor(
        raw, 150, 400, course_distance_m=8000, warn_one_sided=False,
    )
    assert uphill < raw
    assert downhill > raw
    assert uphill != pytest.approx(downhill)


def test_one_foot_of_loss_is_continuous_with_gain_only():
    raw = 25 * 60.0
    gain_only = apply_course_grade_factor(
        raw, 400, 0, course_distance_m=8000, warn_one_sided=False,
    )
    tiny_loss = apply_course_grade_factor(
        raw, 400, 1, course_distance_m=8000, warn_one_sided=False,
    )
    assert tiny_loss == pytest.approx(gain_only, rel=1e-3)
    g, l = resolve_grade_percent(400, 150, grade_input="feet", course_distance_m=8000)
    assert g == pytest.approx(l)
    assert g == pytest.approx(100.0 * (400 + 150) * 0.3048 / 8000)


def test_equal_gain_loss_400ft_faster_than_flat():
    raw = 25 * 60.0
    hilly = apply_course_grade_factor(
        raw, 400, 400, course_distance_m=8000, warn_one_sided=False,
    )
    flat = apply_course_grade_factor(
        raw, 0, 0, course_distance_m=8000, warn_one_sided=False,
    )
    assert flat == raw
    assert hilly < flat
    # Half the course at 3.048% up, half at 3.048% down.
    grade = 100.0 * 400 * 0.3048 / 4000
    hill = 0.5 * (1.04**grade) + 0.5 * (0.9633**grade)
    assert hilly == pytest.approx(raw / hill)
    # Unequal Maurer credit: uphill costs more than downhill returns.
    assert (1.04**grade) - 1 > 1 - (0.9633**grade)


def test_explicit_climb_distance_weights_flat_remainder():
    grade = 100.0 * 400 * 0.3048 / 2000
    hill = 0.25 * (1.04**grade) + 0.25 * (0.9633**grade) + 0.5
    factor = course_grade_factor(
        400,
        400,
        course_distance_m=8000,
        uphill_distance_m=2000,
        downhill_distance_m=2000,
    )
    assert factor == pytest.approx(1.0 / hill)
    # Known short climbs are steeper than the default half-course split.
    assert factor < course_grade_factor(400, 400, course_distance_m=8000)


def test_net_uphill_harder_than_equal_gain_loss():
    raw = 25 * 60.0
    equal = apply_course_grade_factor(
        raw, 400, 400, course_distance_m=8000, warn_one_sided=False,
    )
    net_up = apply_course_grade_factor(
        raw, 400, 150, course_distance_m=8000, warn_one_sided=False,
    )
    assert net_up < equal < raw


def test_standardize_xc_one_sided_grade_warns():
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        standardize_xc(
            1500.0, gender="M", reported_distance_m=8000, elevation_gain=3.0
        )
        assert any("elevation_loss" in str(x.message).lower() for x in w)


def test_standardize_result_grade_on_road():
    from nrcd.standardize import standardize_road

    t_grade = standardize_road(
        1200.0,
        gender="M",
        event_name="5000m",
        sport_name="Road Race",
        elevation_gain=80,
        elevation_loss=80,
    )
    assert t_grade != 1200.0

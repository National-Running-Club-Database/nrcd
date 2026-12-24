"""README Quick start examples — imports and documented output times."""

from nrcd.standardize import (
    format_time,
    standardize_indoor_track,
    standardize_outdoor_track,
    standardize_road,
    standardize_xc,
    unstandardize_xc,
)


def test_readme_xc_5k_target_8000m():
    std = standardize_xc(
        "22:15",
        gender="M",
        reported_distance="5k",
        target_distance_m=8000,
    )
    assert format_time(std) == "36:31.94"


def test_readme_xc_8km_with_conditions():
    std = standardize_xc(
        "27:30",
        gender="M",
        reported_distance=8,
        distance_unit="km",
        actual_distance=8.01,
        temperature=72,
        dew_point=65,
        elevation_gain=400,
        elevation_loss=400,
        meet_altitude=5200,
        target_distance_m=8000,
    )
    assert format_time(std) == "26:28.13"


def test_readme_outdoor_track_100m():
    std = standardize_outdoor_track(
        "13.52",
        gender="F",
        event_name="100m",
        wind_mps=2.0,
    )
    assert f"{std:.3f} s" == "13.630 s"


def test_readme_indoor_track_200m():
    std = standardize_indoor_track(
        "21.80",
        gender="M",
        event_name="200m",
        lap_length_m=200,
        banked=True,
    )
    assert f"{std:.3f} s" == "21.800 s"
    std_flat = standardize_indoor_track(
        "22.97",
        gender="M",
        event_name="200m",
        lap_length_m=200,
        banked=False,
    )
    assert f"{std_flat:.3f} s" == "22.566 s"


def test_readme_road_half_marathon():
    std = standardize_road(
        "1:25:30",
        gender="F",
        event_name="Half Marathon",
        temperature=55,
        dew_point=48,
        elevation_gain=400,
        elevation_loss=400,
    )
    assert format_time(std) == "1:25:18.42"


def test_readme_unstandardize_xc_grade_feet():
    race = dict(
        gender="M",
        reported_distance_m=8000,
        elevation_gain=400,
        elevation_loss=400,
        meet_altitude=5200,
        target_distance_m=8000,
        temperature=55,
        dew_point=48,
    )
    std = standardize_xc("26:40", **race)
    hot = unstandardize_xc(std, **{**race, "temperature": 85, "dew_point": 70})
    flat = unstandardize_xc(std, **{**race, "elevation_gain": 50, "elevation_loss": 50})
    assert format_time(hot) == "28:01.14"
    assert format_time(flat) == "26:32.21"

"""Meet **altitude** (venue elevation) from city/region geocoding.

OpenWeather geocodes the location → lat/lon. Terrain **altitude in feet** comes from
USGS EPQS (US-focused; set ``meet_altitude`` manually for reliable non-US venues).
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass

from nrcd.enrich.api_usage import ApiUsage
from nrcd.enrich.cache import altitude_cache_key, get_or_fetch
from nrcd.enrich.config import EnrichConfig, api_keys_from_env
from nrcd.enrich.geocode import build_geocode_query, geocode_location
from nrcd.enrich.http import get_with_retries
from nrcd.enrich.throttle import wait_for_provider
from nrcd.standardize.units import venue_altitude_to_feet


@dataclass(frozen=True)
class AltitudeResult:
    """Venue altitude lookup result."""

    altitude_ft: int
    lat: float
    lon: float
    city: str
    state: str


def _altitude_from_coords(
    lat: float,
    lon: float,
    city: str,
    state: str,
    *,
    cfg: EnrichConfig,
    usage: ApiUsage | None = None,
) -> AltitudeResult | None:
    wait_for_provider("usgs", cfg.usgs_min_interval_sec)
    if usage is not None:
        usage.record("usgs_epqs")
    url = (
        "https://epqs.nationalmap.gov/v1/json"
        f"?x={lon}&y={lat}&units=Feet&includeDate=false"
    )
    response = get_with_retries(url, timeout=cfg.http_timeout_sec, retries=cfg.http_retries)
    response.raise_for_status()
    data = response.json()
    value = data.get("value")
    if value is None:
        warnings.warn(
            "USGS altitude lookup returned no elevation.",
            UserWarning,
            stacklevel=3,
        )
        return None
    altitude_ft = venue_altitude_to_feet(float(value), "ft")
    if altitude_ft is None:
        warnings.warn(
            f"USGS altitude lookup returned an implausible elevation {value!r}.",
            UserWarning,
            stacklevel=3,
        )
        return None
    return AltitudeResult(
        altitude_ft=int(round(altitude_ft)),
        lat=lat,
        lon=lon,
        city=city,
        state=state,
    )


def lookup_altitude_ft(
    city: str,
    state: str = "",
    *,
    config: EnrichConfig | None = None,
    openweather_api_key: str | None = None,
    use_cache: bool | None = None,
    lat: float | None = None,
    lon: float | None = None,
    country: str | None = None,
    geocode_query: str | None = None,
    usage: ApiUsage | None = None,
) -> int | None:
    """Meet altitude in feet after geocoding (NRCD ``meet.altitude`` column)."""
    result = lookup_altitude_detail(
        city,
        state,
        config=config,
        openweather_api_key=openweather_api_key,
        use_cache=use_cache,
        lat=lat,
        lon=lon,
        country=country,
        geocode_query=geocode_query,
        usage=usage,
    )
    return None if result is None else result.altitude_ft


def lookup_altitude_detail(
    city: str,
    state: str = "",
    *,
    config: EnrichConfig | None = None,
    openweather_api_key: str | None = None,
    use_cache: bool | None = None,
    lat: float | None = None,
    lon: float | None = None,
    country: str | None = None,
    geocode_query: str | None = None,
    usage: ApiUsage | None = None,
) -> AltitudeResult | None:
    cfg = config or api_keys_from_env()
    if openweather_api_key:
        cfg = EnrichConfig(
            openweather_api_key=openweather_api_key,
            timezone_api_key=cfg.timezone_api_key,
            geocode_country_suffix=cfg.geocode_country_suffix,
            http_timeout_sec=cfg.http_timeout_sec,
            http_retries=cfg.http_retries,
            cache_enabled=cfg.cache_enabled,
            geocode_ttl_sec=cfg.geocode_ttl_sec,
            altitude_ttl_sec=cfg.altitude_ttl_sec,
            timezone_ttl_sec=cfg.timezone_ttl_sec,
            weather_ttl_sec=cfg.weather_ttl_sec,
            timezone_min_interval_sec=cfg.timezone_min_interval_sec,
            openweather_min_interval_sec=cfg.openweather_min_interval_sec,
            usgs_min_interval_sec=cfg.usgs_min_interval_sec,
        )
    city = (city or "").strip()
    state = (state or "").strip()
    cache_on = cfg.cache_enabled if use_cache is None else use_cache
    if lat is not None and lon is not None:
        cache_key = f"altitude:coords:{float(lat):.5f},{float(lon):.5f}"

        def fetch_coords():
            return _altitude_from_coords(lat, lon, city, state, cfg=cfg, usage=usage)

        return get_or_fetch(
            cache_key, fetch_coords, ttl_sec=cfg.altitude_ttl_sec, enabled=cache_on
        )

    if not build_geocode_query(
        city=city,
        state=state,
        country=country,
        geocode_query=geocode_query,
        default_country=cfg.geocode_country_suffix,
    ):
        return None

    country_for_cache = (country or cfg.geocode_country_suffix or "US").upper()
    cache_key = altitude_cache_key(
        city,
        state,
        country_for_cache,
        geocode_query=geocode_query,
    )

    def fetch():
        coords = geocode_location(
            city,
            state,
            country=country,
            geocode_query=geocode_query,
            config=cfg,
            use_cache=cache_on,
            usage=usage,
        )
        if coords is None:
            return None
        lat_v, lon_v = coords
        return _altitude_from_coords(lat_v, lon_v, city, state, cfg=cfg, usage=usage)

    return get_or_fetch(cache_key, fetch, ttl_sec=cfg.altitude_ttl_sec, enabled=cache_on)


lookup_elevation_ft = lookup_altitude_ft
lookup_elevation_detail = lookup_altitude_detail
ElevationResult = AltitudeResult

# Changelog

## [0.1.7] - 2026-12-23

- **Course grade conversion** — feet/meters gain and loss convert to climb and
  descent grades, then Maurer factors are weighted by those shares of the course.
  A net-uphill course (e.g. 400 ft / 150 ft) is harder than the reverse
  net-downhill course, 400 ft / 1 ft stays continuous with 400 ft / 0 ft, and
  equal gain and loss (e.g. 400 ft / 400 ft) is still faster than flat because
  uphill cost and downhill credit are not equal. Optional `uphill_distance_m` /
  `downhill_distance_m` override the run lengths when they are known.
  `grade_input="percent"` keeps the course-level Maurer product.
  Standardization multiplies by `1 / f_hill`.

## [0.1.6] - 2026-12-23

- **Course grade direction** — standardization now applies the reciprocal of the
  Maurer hill-time factor, so gain and loss (e.g. 20 ft / 20 ft) make the adjusted
  time **faster**, matching weather and altitude. `elevation_factor` returns the
  same standardization multiplier the pipelines apply
- **Course grade units** — `elevation_gain` / `elevation_loss` default to **feet**
  (`grade_input="percent"` or `"m"` still available), matching NRCD dataset gain/loss
- **Meet altitude naming** — `meet_altitude` / `venue_altitude_unit` (legacy
  `meet_elevation` / `venue_elevation_unit` still accepted) so venue height is
  not confused with course elevation gain/loss
- **Copyright** — the MIT package is copyright National Running Club Database,
  LLC and University of Notre Dame du Lac. The optional Zenodo dataset is a
  separate work: copyright National Running Club Database, LLC only, licensed
  CC BY-NC 4.0. The CIKM ’26 paper is a separate work under CC BY 4.0
- **Citation** — CIKM ’26 paper and arXiv:2608.14776; separate dataset citation
  for the Zenodo export
- **Dataset link** — Zenodo export v2.1.0 (`10.5281/zenodo.22077479`), copyright
  National Running Club Database, LLC only, licensed CC BY-NC 4.0
- **XC Riegel order** — if measured length differs from the listed distance, convert
  actual → reported first, then reported → target (e.g. 5200 m run, listed 5000 m,
  standardize to 6000 m)
- **Headwind** — calm-equivalent sprint times are faster after a headwind and slower
  after a tailwind
- **Heat gating** — weather applies to XC, road, and outdoor mid-distance+; skipped
  for indoor track and outdoor sprints. Factor stays positive; config heat threshold
  is honored
- **Altitude distance** — Peronnet uses the distance actually run
- **Road/track measured length** — optional `actual_distance` Riegel to the listed
  event distance
- **Course grade shares** — feet/meters gain and loss on a rolling course convert
  with climb/descent shares of the measured length (optional `uphill_distance_m` /
  `downhill_distance_m`); 1600 m stays 1600 m and Mile stays 1609.34 m
- **Outdoor laps** — venue indexing applies to ~400 m outdoor laps only; other
  outdoor lap lengths warn and leave the venue factor at 1.0
- **XCRaceContext distances** — `reported_distance` / `actual_distance` parse with
  `distance_unit`; measured length is no longer dropped on `standardize_seconds`
- **Gender whitespace** — `" F"` / `"M "` use the same tables as `F` / `M`
- **Clock formatting** — rounded times carry `60.00` seconds into the next minute
- **Indoor banking** — a 200 m lap with unknown `banked` warns and leaves the
  venue factor at 1.0 instead of assuming a flat track
- **Pipeline routing** — `sport_name` Road/Track wins over XC distance fields;
  batch `elevation` is no longer treated as meet altitude
- **Below-sea-level altitude** — negative meet altitude (e.g. −282 ft) is applied
  instead of being dropped
- **Altitude bounds** — meet altitude must fall on Earth's land surface,
  −450 m to 8,850 m (Dead Sea shore through Everest). Feet are converted
  before the check (about −1,476 ft to 29,035 ft). Values outside that
  range raise `ValueError`. A meter value of 3,000 m or more warns that
  the number may be feet
- **Course distance units** — a bare measured length such as `13.3` for a
  half marathon is converted from miles or kilometers when that unit matches
  the listed distance, with a warning. Sprint and hurdle lengths such as
  `60m Hurdles` and `200m Hurdles` stay in meters. Batch
  `estimated_course_distance` uses the same check
- **Batch rows** — `standardize_dataframe` warns and continues after a bad
  row, matching enrichment
- **Mile event names** — `10 mile`, `5 miles`, and `8mi` parse to meters so road
  altitude and grade can run
- **Invalid grade** — negative or non-finite gain/loss raise instead of being
  treated as a one-sided course
- **Distance conflicts** — passing both `reported_distance_m` and
  `reported_distance` (or both actual-distance fields) raises
- **Indoor 200 m tolerance** — laps within 1 m of 200 m use the banking flag
- **Context flags** — `RaceContext` honors `apply_weather`, `apply_course_grade`,
  and `apply_meet_altitude_correction`
- **Lookup warnings** — failed geocode, weather, timezone, and USGS altitude
  requests warn instead of failing silently
- **Enrich cache and units** — failed weather is not cached; coordinate altitude
  lookups are cached; weather cache keys include timezone; OpenWeather °F values
  set `temp_unit="F"` unless the context already has Celsius temperatures
- **Enrich keys** — `fetch_weather`, geocode, timezone, and altitude lookups read
  `NRCD_*` environment keys; TimeZoneDB uses HTTPS
- **Batch enrich** — sea-level `course_details.altitude` of 0 is kept; fractional
  `event_time` strings parse; one failed row warns and the rest of the frame continues
- **Distance labels** — thousands separators (`10,000m`), hyphenated half
  marathons, and mile labels with extra words parse to the intended meters.
  A bare `event_name` such as `8` or `13.1` uses the same unlabeled km/mile
  rules as listed distances
- **Indoor `banked`** — `0.0` / `1.0` from CSV/DataFrame columns count as flat
  or banked
- **Barometric pressure** — values outside 300–1100 hPa raise, so inches of
  mercury are not treated as hectopascals
- **Short listed distances** — unlabeled meter values such as `5` or `8` convert
  to kilometers; mile-style numbers such as `4.97`, `9.3`, `13.1`, and `26.2`
  convert to miles when that lands on a standard race. Ambiguous integers such
  as `5` and `10` prefer kilometers and warn that miles are also possible.
  Sprint measured lengths far from the listed event are dropped. An unlabeled
  `5` on an 8000 m race is 5 km, not 5 miles. Each conversion emits a warning
- **Course and lap units** — `course_distance_m=5.2` converts to kilometers
  before grade; `lap_length_m=0.2` converts to a 200 m oval
- **Marathon altitude** — distance races at altitude standardize faster; the
  combined Peronnet model no longer makes a half or marathon std time slower
- **Below-sea-level density** — air density uses the actual venue height,
  including venues below sea level
- **NCAA charts** — events shorter than 200 m leave the venue factor at 1.0
- **XC `event_name`** — `standardize_xc(..., event_name="8000m")` works without
  a separate reported distance
- **RaceContext** — invalid distance labels do not raise from `pipeline()`;
  disagreeing `time_sec` / `time_str` warn; a high meter altitude warns once
- **Track wind** — `sport_name="Track"` applies sprint wind; indoor track does not

## [0.1.5] - 2026-06-24

- **`unstandardize_*`** — convert a std time to expected result time at a meet (weather,
  grade, altitude, wind, track venue, distance); sport helpers and `unstandardize_seconds`
- **`course_grade_factor`**, **`meet_altitude_factor`** — expose multipliers used by pipelines

## [0.1.4] - 2026-06-22

- **Indoor track venue** — align with NCAA facility indexing: discrete track types
  (undersized / flat / banked-oversized); default reference = banked/oversized
- **`venue_reference`** — choose target venue: `banked_oversized`, `indoor_flat`,
  `outdoor_flat_400m` (sport-specific defaults when omitted)
- **`compare_venue_references()`** — std times under multiple references at once
- **`venue_reference_factor_table()`** — venue-only NCAA factors per reference
- **Batch / detail** — `venue_reference` on `RaceContext` and DataFrame rows
  (`track_reference` alias); `track_venue` step notes the resolved reference
- **Exports** — `compare_venue_references`, `venue_reference_factor_table`,
  `TRACK_VENUE_REFERENCES` on top-level `nrcd` and `nrcd.standardize`

## [0.1.3] - 2026-06-21

- **Fix PyPI wheel** — 0.1.2 shipped an empty wheel (sdist omitted `src/`); restore package code in sdist/wheel builds
- Add packaging test and publish-workflow check that the wheel contains `nrcd/`
- Update PyPI short description and list preprint paper

## [0.1.2] - 2026-06-11

- Fix README Quick start imports (`format_time` from `nrcd.standardize`, not `nrcd`)
- Add regression tests for README example output times
- Remove stale `scripts/enrich_api.py` reference from enrich API guide
- Add tests for top-level package exports and `xc_target_distance_m` defaults
- Document `format_time` returning `""` for negative/NaN/inf input
- Add Python 3.13 to CI matrix and PyPI classifiers
- Add [CONTRIBUTING.md](CONTRIBUTING.md)
- Ship `examples/` in source distributions (sdist)
- `standardize_dataframe(df)` — batch standardize DataFrame rows via `RaceContext` (`pip install "nrcd[data]"`)
- `row_to_race_context`, `resolve_column_map`, `COLUMN_ALIASES` for NRCD-style column names
- Factor breakdown — `standardize_xc_detail`, `standardize_result_detail`, `standardize_seconds_detail`
- `StandardizeDetail` / `StandardizeStep` dataclasses (weather, grade, altitude, wind, Riegel steps)
- `enrich_dataframe` and `standardize_dataframe(..., enrich=True)` — batch API backfill with per-meet cache deduplication
- `return_usage=True` on batch enrich — returns `DataframeBatchResult` with aggregate `ApiUsage` (cache misses only; same meet → one OpenWeather lookup)
- `ApiUsage.openweather_total` and `openweather_total` in `to_dict()` for OpenWeather call tracking (geocode + timemachine + AQI)

## [0.1.1] - 2026-06-06

- README quick start shows sample **outputs** and optional XC **target distance** (commented alternatives)
- `standardize_xc` optional target distance (**breaking** vs 0.1.0 auto Riegel): `target_distance_m`, or `target_distance` + `target_distance_unit`, or labels like `"8k"`
- `xc_target_distance_m(gender)` config helper (8000m / 6000m defaults)
- Document `nrcd.enrich` geographic limits — global weather with coordinates; US-oriented city/state altitude
- International geocoding: `country`, `geocode_query`, `NRCD_GEOCODE_COUNTRY_SUFFIX`, `build_geocode_query`

## [0.1.0] - 2026-06-06

Initial release.

- Sport-specific entry points — `standardize_xc`, `standardize_road`, `standardize_outdoor_track`, `standardize_indoor_track` (plus low-level `standardize_result`)
- Clock-string times and flexible distance/units (m, km, mi; °F/°C; ft/m)
- `nrcd.enrich` — optional weather and meet-altitude API backfill
- `nrcd.data` — Zenodo CSV helpers (`pip install "nrcd[data]"`)
- Examples, docs, and tests

[0.1.7]: https://github.com/National-Running-Club-Database/nrcd/releases/tag/v0.1.7
[0.1.6]: https://github.com/National-Running-Club-Database/nrcd/releases/tag/v0.1.6
[0.1.5]: https://github.com/National-Running-Club-Database/nrcd/releases/tag/v0.1.5
[0.1.4]: https://github.com/National-Running-Club-Database/nrcd/releases/tag/v0.1.4
[0.1.3]: https://github.com/National-Running-Club-Database/nrcd/releases/tag/v0.1.3
[0.1.2]: https://github.com/National-Running-Club-Database/nrcd/releases/tag/v0.1.2
[0.1.1]: https://github.com/National-Running-Club-Database/nrcd/releases/tag/v0.1.1
[0.1.0]: https://github.com/National-Running-Club-Database/nrcd/releases/tag/v0.1.0

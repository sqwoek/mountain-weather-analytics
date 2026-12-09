# Data Integration Report — Mountain Weather & Trail Analytics: Almaty

Scope: Stage 2 (integration). Methods, decisions, validation design and limitations.

## 0. Status — read this first
| Notebook | State when this report was written |
|---|---|
| `01_weather_cleaning` | **Executed and verified** (outputs saved inside the notebook; `cleaned_weather.csv` created) |
| `02_osm_cleaning`, `03_dem_processing`, `04_data_integration` | **Written and syntax-checked, but not executed** — the build environment had no GeoPandas / Rasterio / Shapely / PyProj and no internet. Their numeric helper functions (DEM sampling, smoothing, gain/loss, route connectivity) *were* unit-tested on synthetic data, and the gain/loss and filtering logic was dry-run on the real data with NumPy |
| Final numbers | **Take them from the executed notebooks** (`validation_checks.csv` has 25+ automatic PASS/FAIL checks) and paste them into section 6 |

Dry-run preview (NumPy re-implementation, approximate): ≈ 25,900 ways remain after removing infrastructure; ≈ 2,960 are mountain candidates (≈ 1,975 km); about 170 candidate ways carry a name (≈ 114 distinct names); climbing is ≈ 90 m per km of trail; total gain changes by < 8% between thresholds of 0 and 10 m.

## 1. Coordinate reference systems
| Data | CRS | Transformation |
|---|---|---|
| Weather | none (tabular) | – |
| OSM (raw and saved) | EPSG:4326 | – |
| DEM (raw and saved mosaic) | EPSG:4326 | – (never resampled or reprojected) |
| Lengths, distances, point spacing | **EPSG:32643 (UTM 43N)** | OSM geometries are *copied* to UTM; saved geometries stay in EPSG:4326 |
| DEM sampling | UTM sample points → back to EPSG:4326 (pyproj, `always_xy=True`) → read from DEM |

Why UTM 43N: the trails lie at 76.5–77.5 °E, inside zone 43 (72–78 °E). Assy (78.1 °E) and Kegen (79.2 °E) lie outside the zone, so their distances carry a small projection scale error (< ≈ 0.1%), negligible next to the other uncertainties. Lengths are cross-checked against a WGS84 ellipsoidal (geodesic) length — notebook 04 asserts agreement within 0.5%.

## 2. Weather integration (E1)
- Outer merge on `(station_id, date)` with `validate="one_to_one"`; all six files had identical keys, so 0 records were unmatched and the row count is unchanged (16,440).
- Observed values, missing values and their meaning are documented in `data_quality_report.md`. No imputation.

## 3. Station reference (E2)
`stations_reference.csv`: coordinates and station elevation (provided by the team; source columns say so), **DEM elevation** (bilinear sample, NaN outside the DEM), difference station − DEM, pressure-based estimate (plausibility only), weather coverage dates, flags `in_dem_coverage`, `in_osm_bbox`. Assy and Kegen are flagged as outside the DEM/OSM area.

## 4. Trails + DEM (E3)
**Mountain candidates.** A cleaned way is a *mountain candidate* if mean DEM elevation ≥ 1,200 m **or** it has `sac_scale`. Others stay in `trail_way_summary.csv` with the flag `False`. (1,200 m is a documented judgement; change `MIN_MOUNTAIN_ELEV_M`.)

**Routes.** Candidate ways with the same `name` whose geometries come within 2 m are merged (union-find) into a route `N####`; each unnamed way is its own segment `U<osm_id>`. This follows the project-team decision to connect same-name ways.

**Elevation profile.** Points every ≤ 30 m (≈ DEM pixel) along each way including both ends; elevation by **bilinear interpolation** of the four nearest pixel centres; NoData converted to NaN beforehand (and asserted absent).

**Gain / loss.** 3-sample moving average → cumulative climb/descent counting only changes ≥ 3 m from the last counted point. This is *not* `last − first` (unit-tested: an up-and-back profile with equal ends still gives gain = loss = peak height). A sensitivity table (0, 3, 5, 10 m) is printed.

**Route statistics.** `length_m` = sum of way lengths; min/max from raw samples; mean = length-weighted mean of way means; gain/loss = sum over ways.

## 5. Trail ↔ station association (E4)
Every route is paired with **every** station (≈ routes × 8 rows) so nothing is hidden. Columns: distance (km), station elevation, route min/max/mean, elevation difference to the mean, elevation gap to the route range, position (below / within / above), distance rank, nearest flag.

A station is a **reasonable reference** if distance ≤ 15 km **and** |station elevation − route mean| ≤ 500 m. The **primary reference** is the reasonable station with the smallest elevation difference (tie → closer). Routes without a reasonable station have **no primary reference**; they are not forced to one. The notebook reports how often the nearest station differs from the primary one.

Rationale: in mountains, vertical distance dominates. A 500 m difference corresponds to roughly 3 °C (standard lapse rate ≈ 6.5 °C/km), and wind, snow and precipitation vary even more with exposure and altitude. The two thresholds are judgement calls, exposed as parameters.

## 6. Integrated weather (E5) — what and why
| File | Grain | Why it is justified |
|---|---|---|
| `station_monthly_weather.csv` | station × month (84 rows) | each observation counted once; day counts per variable (`n_days_with_*`) |
| `integrated_trail_weather.csv` | route × month for routes with a primary reference | convenient lookup; columns prefixed `geo_` (route geography), `ref_` (association), `obs_` (observed station monthly means); `weather_scope = station_reference_not_route_measurement` |

A route × day table was **deliberately not created**: it would copy each station's observations thousands of times, inflating the apparent sample size, and imply measurements on the trail. Daily data can be joined on demand (`trail_station_mapping` → `cleaned_weather` on `station_id`). For statistics, treat routes that share a reference station as **not independent**.

Final numbers to insert after running notebook 04 (from the printed output):
- ways before/after cleaning, mountain-candidate ways, routes (named / unnamed)
- routes with a primary reference station (n and %), nearest ≠ primary count
- validation checks passed: ___ of ___

## 7. Validation (automatic, notebook 04)
Weather: unique keys; station reference is filtered to the seven primary stations (Assy excluded). Stations: values identical to the provided file; elevation vs DEM within 50 m where covered. Trails: valid geometries; EPSG:4326; all sample points in the DEM (no NaN); elevations in 400–5,000 m; UTM vs geodesic length; each candidate way in exactly one route; summed route length equals summed way length; min ≤ mean ≤ max; gain/loss ≥ 0; ≥ 2 samples per way. Mapping: rows = routes × stations; unique (route, station); distances ≥ 0; ≤ 1 primary per route; primary ⇒ reasonable; 40 random routes × 7 stations cross-checked against an independent geodesic distance to the nearest route vertex. Integrated: unique (route, month); only routes with a primary reference; 84 station-month rows.

## 8. Limitations (use in the report and defence)
1. **Point stations vs line trails.** Station values describe the station's location and elevation, not the whole trail. Differences between station and route elevation are reported but **not corrected**.
2. **Sparse network.** Seven primary stations, five within the trail area; Assy (78.1 °E) and Kegen (79.2 °E) are outside the OSM/DEM area and cannot serve as references.
3. **DSM, not terrain.** SRTM includes tree canopy, dates from 2000, and has a vertical error of several metres; steep, narrow valleys are smoothed at 30 m resolution. Gain/loss depends on smoothing and the 3 m threshold.
4. **Direction.** OSM way direction is arbitrary; for multi-way routes gain vs loss is not individually meaningful. Use `total_vertical_change_m` (gain + loss).
5. **Route definition.** Same-name chaining only. Unnamed ways (≈ 99% of OSM) are individual segments; a real hike may therefore be split across several rows.
6. **Station metadata source.** Coordinates/elevations were provided by the team; add the citation (e.g. rp5 or Kazhydromet).
7. **Missingness.** Precipitation and snow means use only reported days; absence of a report is not zero.
8. **Thresholds** (1,200 m, 15 km, 500 m, 3 m) are documented judgement calls with the sensitivity of the 3 m choice shown.

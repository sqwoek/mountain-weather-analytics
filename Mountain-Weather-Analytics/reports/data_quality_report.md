# Data Quality Report — Mountain Weather & Trail Analytics: Almaty

Scope: Stage 1 (cleaning). Inspection date: 2026-12-07.
Status of numbers: **weather** figures are from the executed notebook `01_weather_cleaning.ipynb`. **OSM** and **DEM** figures are from the pre-cleaning inspection (standard library / NumPy); notebooks 02 and 03 reproduce them with GeoPandas / Rasterio and print the same tables.

---

## 1. Weather (6 Excel files)

### 1.1 Structure
| File | Rows | Value columns (raw → clean) |
|---|---|---|
| `dd_air` | 16,440 | Сред, Макс, Мин → `air_temp_mean_c`, `air_temp_max_c`, `air_temp_min_c` |
| `humidity_dd` | 16,440 | Сред, Мин → `humidity_mean_pct`, `humidity_min_pct` |
| `atm_dd` | 16,440 | На ур.станц., На ур.моря → `pressure_station_hpa`, `pressure_sealevel_hpa` |
| `wind_dd` | 16,440 | Сред, Макс. из 8 срок, Абс.макс. → `wind_mean_ms`, `wind_max_8obs_ms`, `wind_abs_max_ms` |
| `rrr_dd` | 16,440 | Сумма → `precip_mm` |
| `snow_dd` | 16,440 | Ст.покр., Высота,см → `snow_cover_code`, `snow_depth_cm` |

All files: one sheet (`Data`), columns `Станция` and `Дата` first. Units are not stated in the files; hPa, °C, %, m/s, mm and cm are assumed and supported by the value ranges (e.g. mean station pressure 708–921 hPa).

### 1.2 Coverage
- Raw archive: 8 stations; 2020-01-01 → 2025-12-31 (2,192 calendar days).
- 7 stations have all 2,192 daily records; **Assy has only 1,096 days (2020–2022)** in every file.
- Raw merged structure = 7 × 2,192 + 1,096 = **16,440 rows**, confirmed.
- The six files contain **identical (station, date) keys** (0 unmatched records), but in a **different row order** → merge by key, never by position.
- **Primary project output excludes Assy:** 7 × 2,192 = **15,344 station-day rows** for 2020–2025.

### 1.3 Issues found and decisions
| # | Issue | Decision |
|---|---|---|
| 1 | Station names `Aлматы` and `Kеген` mix Latin and Cyrillic letters | Normalised look-alike letters, mapped to stable `station_id` (ALM, KAM, SHY, BAL, MYN, ASS, ESI, KEG) |
| 2 | Russian column names, no units | Renamed with units in the name; mapping table in notebook 01 |
| 3 | Duplicates | None (no duplicate rows or station-date pairs) |
| 4 | Sea-level pressure missing 73.3% | Structural: reported only for Almaty and Esik. Kept as missing |
| 5 | Precipitation missing 62.4% | Cannot distinguish "no precipitation" from "not measured". **Kept as missing, never set to 0** |
| 6 | Snow cover missing 58.1%, depth 60.2% | Seasonal: depth is reported 0% of days in Jun–Aug, 97% in January. Kept as missing |
| 7 | 345 primary records have snow cover but no depth | Flag `snow_cover_without_depth`, no value changed |
| 8 | 38 records have depth 0 with cover code 1–10 | Left unchanged (code is the share of ground covered; plausible) |
| 9 | Extremes: 273 cm snow (Mynzhylki), 79.1 mm/day (Kamenskoe), 39 m/s gust (Esik), 40.7 °C (Almaty), −35 °C (Kegen) | Plausible mountain/continental values — **kept** |
| 10 | Impossible values | None: 0 values outside the plausible ranges listed in notebook 01 |

### 1.4 Validation (after merge)
- Six raw files merge to 16,440 rows across 8 stations; after the primary-station filter, the saved `cleaned_weather.csv` contains **15,344 rows across 7 stations**. Date range: 2020-01-01 → 2025-12-31. Duplicate station-date: 0.
- Non-null counts for the seven primary stations are identical before and after the merge/filter; every saved value equals its source value.
- Logic checks (Tmin ≤ Tmean ≤ Tmax, humidity min ≤ mean, sea-level ≥ station pressure, wind mean ≤ max8 ≤ abs max): 0 violations.
- Raw files byte-identical before and after (MD5).

### 1.5 Missing values after merge (%)
| Variable | Missing % |
|---|---|
| Temperature (3), humidity (2), station pressure, wind (3) | 0.00 |
| `pressure_sealevel_hpa` | 71.43 |
| `precip_mm` | 61.84 |
| `snow_cover_code` | 58.22 |
| `snow_depth_cm` | 60.47 |

Per-station and per-month tables: `data/processed/weather/weather_missing_by_station.csv`, `weather_missing_by_month.csv`; figure `visualizations/weather_missing_heatmap.png`.

---

## 2. OpenStreetMap (Overpass GeoJSON)

### 2.1 Structure (raw)
- 31,185 features, all `way/…`; 31,169 LineString + 16 Polygon.
- CRS: none declared; GeoJSON default → **EPSG:4326** (lon/lat). Bounds 76.463–77.524 °E, 42.728–43.522 °N.
- Highway types: footway 22,369; track 5,147; path 2,414; steps 1,255.
- 144 distinct tag keys. Completeness: `name` 1.0%, `sac_scale` 3.6%, `surface` 18.8%, `trail_visibility` 0.7%, `tracktype` 0.4%.
- No Z coordinates. No empty geometry, no LineString with < 2 vertices, no duplicate feature id, no exact duplicate geometry.

### 2.2 Issues found and decisions
| # | Issue | Decision |
|---|---|---|
| 1 | The file is mostly **urban pedestrian infrastructure**: 3,526 `footway=crossing`, 1,647 `footway=sidewalk`, 48 traffic islands, 8 access aisles; about 74% of ways have mean elevation < 900 m | Remove only features whose own tags show they are not routes (see below); the elevation-based mountain screening happens in notebook 04 |
| 2 | 16 polygons (`area=yes`, kerbs) | Removed (`area_feature`) |
| 3 | Ways are short fragments (median ≈ 33 m; ≈ 11,900 ways < 20 m) | Build routes by chaining same-name touching ways (notebook 04) |
| 4 | Unnamed ways (≈ 99%) | **Not discarded**; labelled with `hiking_evidence`; unnamed mountain ways stay as separate segments |
| 5 | One malformed `tracktype` value (a Russian sentence) | Blanked in `tracktype`, original kept in `tracktype_raw` |
| 6 | `footway` / `track` ≠ hiking trail | Label `hiking_evidence`: `explicit_hiking_tags` / `path_without_hiking_tags` / `unconfirmed` |

Removal rules: `area=yes` or non-LineString; `footway ∈ {sidewalk, crossing, traffic_island, access_aisle}`. All removed ids are saved in `data/processed/osm/osm_removed_features.csv`.

---

## 3. DEM (4 GeoTIFF tiles)

| Property | Value |
|---|---|
| Tiles | `N42E076`, `N42E077`, `N43E076`, `N43E077` |
| Product | **SRTM GL1 (NASA SRTM v3, 1 arc-second)** — *inferred* from file names, 3601×3601 px/tile, `int16`, NoData −32768; the GeoTIFF tags do not name the product |
| Type | **DSM** (surface model; includes tree canopy and buildings) |
| Vertical unit / datum | metres, EGM96 geoid (SRTM documentation) |
| CRS | EPSG:4326 (WGS84 lon/lat) |
| Pixel size | 1/3600° ≈ 30 m (≈ 22 m E–W, 31 m N–S at 43° N) |
| Coverage | 76–78 °E, 42–44 °N |
| Raster registration | PixelIsPoint (corner coordinate refers to pixel centre) |
| NoData pixels | **0** in all four tiles |
| Tile overlap | 1 pixel row/column between neighbours; overlapping values **identical**; no gaps |
| Elevation range per tile | 436–4,957 m |

Coverage: all OSM vertices fall inside the DEM (0 points outside). **Assy (78.107 °E) and Kegen (79.23 °E) are outside the DEM.**

---

## 4. Station reference data

Coordinates and elevations were supplied by the project team (`data/raw/weather/stations_user_provided.csv`). **The original source was not recorded and should be added.** Plausibility checks:

| Station | Given (m) | DEM (m) | Difference | Pressure-based estimate (m) |
|---|---|---|---|---|
| Almaty | 851 | 873 | −22 | 803 |
| Kamenskoe Plateau | 1317 | 1310 | +7 | 1267 |
| Shymbulak | 2250 | 2262 | −12 | 2129 |
| Big Almaty Lake | 2506 | 2519 | −13 | 2432 |
| Mynzhylki | 3017 | 3015 | +2 | 2927 |
| Esik | 944 | 943 | +1 | 898 |
| Assy | 2218 | outside DEM | – | 2145 |
| Kegen | 1846 | outside DEM | – | 1780 |

Station elevation (instrument height, provided) and DEM elevation (terrain height, derived) are stored in separate columns. The pressure-based estimate uses the standard atmosphere formula and is only a plausibility check.

---

## 5. Open data-quality risks
1. Precipitation and snow gaps are large; any analysis must report how many days each statistic is based on.
2. Assy is excluded from the primary weather table because it covers only 3 of 6 years (2020–2022).
3. SRTM is from 2000 and measures the surface; glacier and snow surfaces may differ from today.
4. The station source information is missing (see section 4).

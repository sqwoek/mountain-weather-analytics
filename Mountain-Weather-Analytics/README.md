# Mountain Weather & Trail Analytics: Almaty
CSS 330 final project — **Stage 1 (Cleaning)**, **Stage 2 (Integration)**, **Stage 3 (EDA)** and **Stage 4 (Machine Learning)**.

**Research question:** How do altitude and seasonal weather patterns influence the environmental conditions of popular hiking areas in Almaty?

## How to run
1. `pip install -r requirements.txt` (a fresh virtual environment or conda environment is recommended; on Windows, installing GeoPandas/Rasterio with `conda install -c conda-forge geopandas rasterio` is easiest).
2. Raw data:
   - 2020–2025 weather Excel files and `stations_user_provided.csv` are already in `data/raw/weather/`; Assy is excluded from the primary cleaned dataset.
   - copy `almaty_hiking_trails.geojson` into `data/raw/osm/`
   - unzip `SRTMGL1_4tiles.zip` so the four `.tif` files are directly in `data/raw/dem/`
3. For the final 2026 test, download the same six variable groups for 2026 from the same source and put the files in `data/raw/weather/2026/` (see that folder’s `README.txt`).
4. Open Jupyter in the project root and run the notebooks **in order**, each with *Kernel → Restart & Run All*. The former LOSO experiment is preserved as `06_temperature_ml_legacy_loso.ipynb`; it is not part of the current final workflow:

| Notebook | Purpose | Main output |
|---|---|---|
| `01_weather_cleaning` | Clean + merge 6 Excel files | `data/processed/weather/cleaned_weather.csv` |
| `02_osm_cleaning` | Clean OSM ways | `data/processed/osm/cleaned_trails.geojson` |
| `03_dem_processing` | Inspect + mosaic SRTM tiles | `data/processed/dem/almaty_srtm_mosaic.tif` |
| `04_data_integration` | Stations, elevation profiles, trail–station mapping | `data/processed/integrated/*` |
| `05_exploratory_analysis` | Stage 3 EDA: descriptive stats, seasonal, altitude/lapse rate, inversions, correlations, pivots, geography | `data/processed/eda/*`, `visualizations/eda/*`, `reports/eda_findings.md` |
| `06_temperature_ml` | Final Stage 4: train four models on 2020–2025 and evaluate on actual 2026 observations (Assy excluded) | `data/processed/ml_2026/*`, `visualizations/ml_2026/*` |

Notebooks use relative paths (`..`) and must be run from the `notebooks/` folder (Jupyter does this by default).

## Output files
| File | Grain (one row per…) |
|---|---|
| `processed/weather/cleaned_weather.csv` | station × date |
| `processed/integrated/stations_reference.csv` | station |
| `processed/osm/cleaned_trails.geojson` | OSM way |
| `processed/integrated/trail_elevation_profiles.csv` | elevation sample (~30 m) along a mountain-candidate way |
| `processed/integrated/trail_summary.csv` | route (connected same-name ways, or one unnamed segment) |
| `processed/integrated/trail_station_mapping.csv` | route × station |
| `processed/integrated/station_monthly_weather.csv` | station × calendar month |
| `processed/integrated/integrated_trail_weather.csv` | route × calendar month (reference station values, not trail measurements) |
| extras: `trail_way_summary.csv`, `trail_routes.geojson`, `validation_checks.csv`, `osm_removed_features.csv` | |

## Important scientific notes
- Weather values come from **stations**, not from the trails. They are *reference conditions*.
- Missing values are never replaced with 0. Precipitation, snow and sea-level pressure have large structural gaps (see `reports/data_quality_report.md`).
- SRTM is a **surface** model (DSM); gain/loss values are estimates (method in notebook 04 and `reports/data_integration_report.md`).
- Raw files are never modified.

## Reports
- `reports/data_quality_report.md`
- `reports/data_integration_report.md`


## Stages 3 and 4 — notes
- Notebooks 05 and 06 need only `data/processed/weather/cleaned_weather.csv` (plus `stations_user_provided.csv`). They use extra files **when present**:
  - `data/processed/integrated/stations_reference.csv`, `trail_summary.csv`, `trail_station_mapping.csv` → trail section of notebook 05.
  - SRTM `.tif` tiles in `data/raw/dem/` (and `rasterio`) → terrain integration outputs in Stage 2. These optional geographic features are not used by the final 2026 ML evaluation.
- Run 05 before 06. The final ML script fits Ridge scaling and tuning on training data only; no random train/test split is used.


## Final 2026 out-of-time validation (current Stage 4)

- Primary stations: `ALM`, `KAM`, `SHY`, `BAL`, `MYN`, `ESI`, `KEG`. `ASS` (Assy) is excluded because it has no complete 2023–2025 observations.
- Training period: **2020-01-01 through 2025-12-31**. Each primary station must have 2,192 daily rows.
- Test period: actual **2026** observations available up to the current date. The test set is never used for model fitting, scaling, feature-statistic calculation, or hyperparameter selection.
- Four models: fixed-lapse Ridge (T1a), seasonal-lapse Ridge (T1b), Random Forest, and XGBoost. Both Variant A and Variant B are evaluated.
- Variant A uses elevation + date/season features. Variant B adds same-day observed pressure anomaly, humidity, and wind; this is an observation-assisted estimate, not a forecast available before the day’s observations.
- Run from the project root: `python src/run_2026_validation.py`. To train and save models before the 2026 files are ready: `python src/run_2026_validation.py --train-only`.
- The script writes a leakage audit, fitted models, 2026 predictions, overall/station/month error tables, and figures.

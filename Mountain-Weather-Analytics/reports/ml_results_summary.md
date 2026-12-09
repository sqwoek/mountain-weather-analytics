# Stage 4 — Final 2026 out-of-time evaluation

The final machine-learning workflow is implemented in `src/run_2026_validation.py` and `notebooks/06_temperature_ml.ipynb`. It trains four models (fixed-lapse Ridge, seasonal-lapse Ridge, Random Forest, XGBoost) using only 2020–2025 observations from seven stations. Actual 2026 observations are the independent out-of-time test set.

**2026 metrics are not populated in this report yet**, because the six 2026 source Excel files have not been added to `data/raw/weather/2026/`. Once they are added and the final notebook/script is run, the measured results are saved to:

- `data/processed/ml_2026/metrics_2026_overall.csv`
- `data/processed/ml_2026/metrics_2026_by_station.csv`
- `data/processed/ml_2026/metrics_2026_by_month.csv`
- `data/processed/ml_2026/predictions_2026.csv`

The earlier temporal/LOSO experiment is preserved in `reports/ml_results_summary_legacy_loso.md`; it is historical and must not be presented as the 2026 test result.

Variant A uses elevation and cyclical calendar features. Variant B adds same-day observed pressure anomaly, humidity, and wind; its results are observation-assisted estimates, not advance forecasts. The `leakage_audit.json` file documents that no 2026 data are used for fitting, preprocessing, scaling, or hyperparameter selection.

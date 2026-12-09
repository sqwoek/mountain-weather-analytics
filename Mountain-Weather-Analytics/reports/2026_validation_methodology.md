# Final machine-learning validation design

The primary analysis includes seven stations (ALM, KAM, SHY, BAL, MYN, ESI, KEG). Assy is excluded because it has observations only through 2022.

All four models are fitted using daily mean temperature observations from 2020-01-01 through 2025-12-31 only. Actual 2026 observations form a strictly out-of-time test set. For the seven training stations, the expected number of daily records is 2,192 per station.

The two feature variants are evaluated separately:
- A: elevation and cyclical day-of-year features.
- B: Variant A plus same-day pressure anomaly, relative humidity, and mean wind speed. Variant B is observation-assisted and must not be described as a forecast made before same-day weather observations are available.

Ridge scaling is implemented inside a scikit-learn Pipeline and fit only on training data. Ridge alpha is selected by GroupKFold using training stations only. Random Forest and XGBoost are fitted on the training rows only. No 2026 statistics are used for imputation, scaling, feature selection, or hyperparameter tuning. The script writes `leakage_audit.json` to document these boundaries.

Actual 2026 results are produced only after the six same-source 2026 Excel files are placed in `data/raw/weather/2026/`.

"""Train four temperature models on 2020-2025 and evaluate on observed 2026 data.

Run from the project root:
    python src/run_2026_validation.py

Place the six 2026 source Excel files in data/raw/weather/2026/.
The raw files must use the same Kazhydromet column layout as the 2020-2025 files.
"""
from __future__ import annotations

import argparse
import json
import platform
import re
import sys
import unicodedata
from pathlib import Path

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import sklearn
import xgboost
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GroupKFold, GridSearchCV
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBRegressor

SEED = 42
TRAIN_START = pd.Timestamp("2020-01-01")
TRAIN_END = pd.Timestamp("2025-12-31")
TEST_START = pd.Timestamp("2026-01-01")
TARGET = "air_temp_mean_c"
PRIMARY_STATIONS = ["ALM", "KAM", "SHY", "BAL", "MYN", "ESI", "KEG"]

ROOT = Path(__file__).resolve().parents[1]
RAW_WEATHER = ROOT / "data" / "raw" / "weather"
TEST_RAW = RAW_WEATHER / "2026"
PROC_WEATHER = ROOT / "data" / "processed" / "weather"
OUT = ROOT / "data" / "processed" / "ml_2026"
MODEL_DIR = OUT / "models"
FIG = ROOT / "visualizations" / "ml_2026"
for folder in (OUT, MODEL_DIR, FIG):
    folder.mkdir(parents=True, exist_ok=True)

# Match the six downloaded Kazhydromet variable groups.
FILE_SPECS = {
    "air": ("dd_air", {"Сред": "air_temp_mean_c", "Макс": "air_temp_max_c", "Мин": "air_temp_min_c"}),
    "humidity": ("humidity_dd", {"Сред": "humidity_mean_pct", "Мин": "humidity_min_pct"}),
    "pressure": ("atm_dd", {"На ур.станц.": "pressure_station_hpa", "На ур.моря": "pressure_sealevel_hpa"}),
    "wind": ("wind_dd", {"Сред": "wind_mean_ms", "Макс. из 8 срок": "wind_max_8obs_ms", "Абс.макс.": "wind_abs_max_ms"}),
    "precip": ("rrr_dd", {"Сумма": "precip_mm"}),
    "snow": ("snow_dd", {"Ст.покр.": "snow_cover_code", "Высота,см": "snow_depth_cm"}),
}
COMMON_RAW = {"Станция": "station_raw", "Дата": "date"}
LATIN_TO_CYR = str.maketrans({"A": "А", "a": "а", "B": "В", "C": "С", "c": "с", "E": "Е", "e": "е",
                              "H": "Н", "K": "К", "k": "к", "M": "М", "O": "О", "o": "о",
                              "P": "Р", "p": "р", "T": "Т", "X": "Х", "x": "х", "y": "у"})

def normalize_name(value: object) -> str:
    return unicodedata.normalize("NFKC", str(value)).translate(LATIN_TO_CYR).strip()

STATION_MAP = {normalize_name(k): v for k, v in {
    "Алматы": "ALM", "Алматы (Камен.плато)": "KAM", "Шымбулак": "SHY",
    "Большое Алматинское озеро": "BAL", "Мынжилки": "MYN", "Ассы": "ASS",
    "Есик": "ESI", "Кеген": "KEG",
}.items()}


def load_station_metadata() -> pd.DataFrame:
    path = RAW_WEATHER / "stations_user_provided.csv"
    if not path.exists():
        raise FileNotFoundError(f"Station metadata not found: {path}")
    st = pd.read_csv(path).rename(columns={"elevation_m": "station_elevation_m"})
    required = {"station_id", "station_name", "station_elevation_m"}
    missing = required - set(st.columns)
    if missing:
        raise ValueError(f"Station metadata is missing columns: {sorted(missing)}")
    st = st[st.station_id.isin(PRIMARY_STATIONS)].copy()
    absent = set(PRIMARY_STATIONS) - set(st.station_id)
    if absent:
        raise ValueError(f"Station metadata missing primary stations: {sorted(absent)}")
    return st.sort_values("station_elevation_m").reset_index(drop=True)


def build_features(frame: pd.DataFrame, metadata: pd.DataFrame) -> pd.DataFrame:
    d = frame.copy()
    d["date"] = pd.to_datetime(d["date"], errors="raise").dt.normalize()
    d = d[d.station_id.isin(PRIMARY_STATIONS)].copy()
    # Use the project's station reference as the single elevation source.
    if "station_elevation_m" in d.columns:
        d = d.drop(columns=["station_elevation_m"])
    d = d.merge(metadata[["station_id", "station_elevation_m"]], on="station_id", how="left", validate="many_to_one")
    if d.station_elevation_m.isna().any():
        raise ValueError("Some weather rows have no station elevation. Check stations_user_provided.csv.")
    d["year"] = d.date.dt.year
    d["doy"] = d.date.dt.dayofyear
    d["elev_km"] = d.station_elevation_m / 1000.0
    d["sin_doy"] = np.sin(2 * np.pi * d.doy / 365.25)
    d["cos_doy"] = np.cos(2 * np.pi * d.doy / 365.25)
    d["elev_x_sin"] = d.elev_km * d.sin_doy
    d["elev_x_cos"] = d.elev_km * d.cos_doy
    if "pressure_station_hpa" in d.columns:
        # Deterministic physical reference; no statistic is estimated from 2026.
        p_standard = 1013.25 * (1 - d.station_elevation_m / 44330.0) ** 5.255
        d["pressure_anom_hpa"] = d.pressure_station_hpa - p_standard
    else:
        d["pressure_anom_hpa"] = np.nan
    return d.sort_values(["station_id", "date"]).reset_index(drop=True)


def read_2026_raw_files() -> pd.DataFrame:
    """Read six same-source daily Excel files and merge them on station/date."""
    if not TEST_RAW.exists():
        raise FileNotFoundError(f"Create folder first: {TEST_RAW}")
    cleaned: dict[str, pd.DataFrame] = {}
    for key, (prefix, rename) in FILE_SPECS.items():
        candidates = sorted(TEST_RAW.glob(f"{prefix}*.xlsx"))
        if len(candidates) != 1:
            raise FileNotFoundError(
                f"Expected exactly one {prefix}*.xlsx file in {TEST_RAW}, found {len(candidates)}. "
                "Put one 2026 Excel export per variable group in that folder."
            )
        path = candidates[0]
        raw = pd.read_excel(path)
        required_cols = set(COMMON_RAW) | set(rename)
        missing = required_cols - set(raw.columns)
        if missing:
            raise ValueError(f"{path.name} is missing source columns: {sorted(missing)}")
        x = raw.rename(columns={**COMMON_RAW, **rename}).copy()
        x["date"] = pd.to_datetime(x["date"], errors="raise").dt.normalize()
        unknown = sorted(set(x.station_raw.map(normalize_name)) - set(STATION_MAP))
        if unknown:
            raise ValueError(f"Unknown station names in {path.name}: {unknown}")
        x["station_id"] = x.station_raw.map(lambda s: STATION_MAP[normalize_name(s)])
        for col in rename.values():
            x[col] = pd.to_numeric(x[col], errors="coerce")
        x = x[["station_id", "date"] + list(rename.values())]
        x = x[x.station_id.isin(PRIMARY_STATIONS)]
        if x.duplicated(["station_id", "date"]).any():
            raise ValueError(f"Duplicate station/date rows in {path.name}")
        cleaned[key] = x
        print(f"2026 input {key:9s}: {path.name} | rows={len(x):,}")

    # Air-temperature rows define which observations can be evaluated.
    merged = cleaned["air"].copy()
    for key in ["humidity", "pressure", "wind", "precip", "snow"]:
        merged = merged.merge(cleaned[key], on=["station_id", "date"], how="left", validate="one_to_one")
    merged = merged[(merged.date.dt.year == 2026) & (merged.date <= pd.Timestamp.today().normalize())]
    if merged.empty:
        raise ValueError("No 2026 observations through today's date were found in the air-temperature file.")
    return merged.sort_values(["station_id", "date"]).reset_index(drop=True)


def load_2026_data(metadata: pd.DataFrame) -> pd.DataFrame | None:
    # An already-cleaned CSV is also accepted, but raw source Excel is preferred.
    csv_path = TEST_RAW / "cleaned_weather_2026.csv"
    if csv_path.exists():
        test = pd.read_csv(csv_path, parse_dates=["date"])
        print(f"Using pre-cleaned 2026 file: {csv_path.name}")
    else:
        expected = [(prefix, list(TEST_RAW.glob(f"{prefix}*.xlsx"))) for prefix, _ in FILE_SPECS.values()] if TEST_RAW.exists() else []
        missing_groups = [prefix for prefix, files in expected if len(files) != 1]
        if not expected or missing_groups:
            if missing_groups:
                print("2026 source files missing or ambiguous for variable groups:", ", ".join(missing_groups))
            return None
        test = read_2026_raw_files()
    required = {"station_id", "date", TARGET}
    missing = required - set(test.columns)
    if missing:
        raise ValueError(f"2026 dataset is missing required columns: {sorted(missing)}")
    test = test[test.station_id.isin(PRIMARY_STATIONS)].copy()
    test = test[(test.date >= TEST_START) & (test.date <= pd.Timestamp.today().normalize())]
    test = build_features(test, metadata)
    if test.empty:
        raise ValueError("No valid 2026 rows remain after filtering the seven primary stations.")
    if test[TARGET].isna().any():
        test = test.dropna(subset=[TARGET]).copy()
    if test.duplicated(["station_id", "date"]).any():
        raise ValueError("Duplicate station/date rows in 2026 evaluation data.")
    return test


def make_model(model_key: str, x_train: pd.DataFrame, y_train: pd.Series, groups: pd.Series):
    if model_key in ("T1a_Ridge_fixed", "T1b_Ridge_seasonal"):
        pipe = Pipeline([("scaler", StandardScaler()), ("ridge", Ridge())])
        n_splits = min(5, groups.nunique())
        if n_splits < 2:
            raise ValueError("At least two stations are required for grouped Ridge tuning.")
        cv = GroupKFold(n_splits=n_splits)
        search = GridSearchCV(
            pipe,
            {"ridge__alpha": [0.01, 0.1, 1.0, 10.0, 100.0]},
            cv=cv,
            scoring="neg_root_mean_squared_error",
            n_jobs=1,
            refit=True,
        )
        search.fit(x_train, y_train, groups=groups)
        return search.best_estimator_, {"best_alpha": float(search.best_params_["ridge__alpha"]), "cv": "GroupKFold by station; training period only"}
    if model_key == "T2_RandomForest":
        model = RandomForestRegressor(
            n_estimators=300, min_samples_leaf=10, random_state=SEED,
            n_jobs=2, max_features=1.0,
        )
        model.fit(x_train, y_train)
        return model, {"parameters": "300 trees; min_samples_leaf=10; random_state=42"}
    if model_key == "T3_XGBoost":
        model = XGBRegressor(
            objective="reg:squarederror", n_estimators=300, learning_rate=0.05,
            max_depth=4, subsample=0.8, min_child_weight=10,
            tree_method="hist", n_jobs=2, random_state=SEED,
        )
        model.fit(x_train, y_train)
        return model, {"parameters": "300 trees; learning_rate=0.05; max_depth=4; subsample=0.8; random_state=42"}
    raise KeyError(model_key)


def metric_row(y_true: np.ndarray, y_pred: np.ndarray, model: str, variant: str, n: int) -> dict:
    err = y_pred - y_true
    return {
        "variant": variant, "model": model, "n": int(n),
        "MAE_C": float(mean_absolute_error(y_true, y_pred)),
        "RMSE_C": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "bias_C": float(np.mean(err)),
        "R2": float(r2_score(y_true, y_pred)) if n >= 2 else np.nan,
    }


def save_plots(predictions: pd.DataFrame, metrics: pd.DataFrame) -> None:
    # 1. RMSE comparison.
    fig, ax = plt.subplots(figsize=(10, 5))
    plot = metrics.sort_values(["variant", "RMSE_C"])
    labels = [f"{r.model.replace('_', ' ')}\nVariant {r.variant}" for r in plot.itertuples()]
    ax.bar(labels, plot.RMSE_C)
    ax.set_ylabel("RMSE (°C)"); ax.set_title("2026 out-of-time validation — model RMSE")
    ax.tick_params(axis="x", labelrotation=25); ax.grid(axis="x", visible=False)
    fig.tight_layout(); fig.savefig(FIG / "01_rmse_2026_by_model.png", dpi=160); plt.close(fig)

    # 2. Observed vs predicted, one panel per variant.
    fig, axes = plt.subplots(1, 2, figsize=(11, 5))
    for ax, variant in zip(axes, ["A", "B"]):
        d = predictions[predictions.variant == variant]
        if d.empty:
            ax.set_visible(False); continue
        for model, g in d.groupby("model"):
            ax.scatter(g.y_true_c, g.y_pred_c, s=8, alpha=0.25, label=model.replace("_", " "))
        lo = float(min(d.y_true_c.min(), d.y_pred_c.min())); hi = float(max(d.y_true_c.max(), d.y_pred_c.max()))
        ax.plot([lo, hi], [lo, hi], "k--", linewidth=1)
        ax.set_xlabel("Observed temperature (°C)"); ax.set_ylabel("Predicted temperature (°C)")
        ax.set_title(f"Variant {variant}"); ax.legend(fontsize=7)
    fig.tight_layout(); fig.savefig(FIG / "02_observed_vs_predicted_2026.png", dpi=160); plt.close(fig)

    # 3. Monthly RMSE.
    p = predictions.copy(); p["month"] = pd.to_datetime(p.date).dt.month
    rows = []
    for (variant, model, month), g in p.groupby(["variant", "model", "month"]):
        rows.append({"variant": variant, "model": model, "month": month,
                     "RMSE_C": float(np.sqrt(np.mean((g.y_pred_c - g.y_true_c) ** 2))), "n": len(g)})
    monthly = pd.DataFrame(rows)
    monthly.to_csv(OUT / "metrics_2026_by_month.csv", index=False)
    if not monthly.empty:
        fig, axes = plt.subplots(2, 1, figsize=(11, 7), sharex=True)
        for ax, variant in zip(axes, ["A", "B"]):
            for model, g in monthly[monthly.variant == variant].groupby("model"):
                ax.plot(g.month, g.RMSE_C, marker="o", label=model.replace("_", " "))
            ax.set_ylabel("RMSE (°C)"); ax.set_title(f"Variant {variant}: monthly errors")
            ax.set_xticks(range(1, 13)); ax.legend(fontsize=7)
        axes[-1].set_xlabel("Month")
        fig.tight_layout(); fig.savefig(FIG / "03_monthly_rmse_2026.png", dpi=160); plt.close(fig)

    # 4. Example time series for the first station with enough observations.
    stations = predictions.station_id.value_counts()
    if not stations.empty:
        station = stations.index[0]
        d = predictions[(predictions.station_id == station) & (predictions.variant == "A")]
        if not d.empty:
            fig, ax = plt.subplots(figsize=(12, 4.5))
            obs = d[["date", "y_true_c"]].drop_duplicates("date").sort_values("date")
            ax.plot(pd.to_datetime(obs.date), obs.y_true_c, color="black", linewidth=1.5, label="Observed")
            for model, g in d.groupby("model"):
                ax.plot(pd.to_datetime(g.date), g.y_pred_c, linewidth=1, alpha=0.85, label=model.replace("_", " "))
            ax.set_title(f"2026 observed and predicted daily mean temperature — {station}")
            ax.set_ylabel("Temperature (°C)"); ax.legend(ncol=2, fontsize=8)
            fig.tight_layout(); fig.savefig(FIG / "04_example_station_timeseries_2026.png", dpi=160); plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train-only", action="store_true", help="Train and save all models, without requiring 2026 observations.")
    args = parser.parse_args()

    # Remove stale 2026 evaluation outputs before every run so --train-only cannot leave old test metrics behind.
    for stale in [OUT / "predictions_2026.csv", OUT / "metrics_2026_overall.csv",
                  OUT / "metrics_2026_by_station.csv", OUT / "metrics_2026_by_month.csv"]:
        stale.unlink(missing_ok=True)
    for stale in FIG.glob("*2026*.png"):
        stale.unlink(missing_ok=True)

    metadata = load_station_metadata()
    train_path = PROC_WEATHER / "cleaned_weather.csv"
    if not train_path.exists():
        raise FileNotFoundError(f"Run notebook 01 first; missing {train_path}")
    train = pd.read_csv(train_path, parse_dates=["date"])
    train = train[train.station_id.isin(PRIMARY_STATIONS)].copy()
    train = train[(train.date >= TRAIN_START) & (train.date <= TRAIN_END)]
    train = build_features(train, metadata)

    # Explicitly verify the full six-year panel for the seven primary stations.
    expected_days = pd.date_range(TRAIN_START, TRAIN_END, freq="D")
    counts = train.groupby("station_id").date.nunique()
    bad = {s: int(counts.get(s, 0)) for s in PRIMARY_STATIONS if counts.get(s, 0) != len(expected_days)}
    if bad:
        raise ValueError(f"Training data are not complete for 2020-2025 (expected {len(expected_days)} dates/station): {bad}")
    if train[TARGET].isna().any():
        raise ValueError("Missing target air_temp_mean_c in 2020-2025 training rows.")
    if train.date.max() > TRAIN_END or train.date.min() < TRAIN_START:
        raise AssertionError("Training data date boundary check failed.")

    features = {
        "A": {
            "T1a_Ridge_fixed": ["elev_km", "sin_doy", "cos_doy"],
            "T1b_Ridge_seasonal": ["elev_km", "sin_doy", "cos_doy", "elev_x_sin", "elev_x_cos"],
            "T2_RandomForest": ["elev_km", "sin_doy", "cos_doy"],
            "T3_XGBoost": ["elev_km", "sin_doy", "cos_doy"],
        },
        "B": {
            "T1a_Ridge_fixed": ["elev_km", "sin_doy", "cos_doy", "pressure_anom_hpa", "humidity_mean_pct", "wind_mean_ms"],
            "T1b_Ridge_seasonal": ["elev_km", "sin_doy", "cos_doy", "elev_x_sin", "elev_x_cos", "pressure_anom_hpa", "humidity_mean_pct", "wind_mean_ms"],
            "T2_RandomForest": ["elev_km", "sin_doy", "cos_doy", "pressure_anom_hpa", "humidity_mean_pct", "wind_mean_ms"],
            "T3_XGBoost": ["elev_km", "sin_doy", "cos_doy", "pressure_anom_hpa", "humidity_mean_pct", "wind_mean_ms"],
        },
    }

    fitted = {}
    training_rows = []
    model_manifest = {}
    print(f"Training rows: {len(train):,} | stations: {train.station_id.nunique()} | {train.date.min().date()} to {train.date.max().date()}")
    for variant, model_specs in features.items():
        for model_key, cols in model_specs.items():
            usable = train.dropna(subset=cols + [TARGET]).copy()
            if usable.empty:
                raise ValueError(f"No complete training rows for {variant}/{model_key}")
            model, fit_info = make_model(model_key, usable[cols], usable[TARGET], usable.station_id)
            fitted[(variant, model_key)] = (model, cols)
            filename = f"{variant}_{model_key}.joblib"
            joblib.dump({"model": model, "features": cols, "variant": variant, "model_key": model_key,
                         "train_start": str(TRAIN_START.date()), "train_end": str(TRAIN_END.date()),
                         "stations": PRIMARY_STATIONS}, MODEL_DIR / filename)
            training_rows.append({"variant": variant, "model": model_key, "n_train": len(usable),
                                  "stations": usable.station_id.nunique(), "train_first_date": str(usable.date.min().date()),
                                  "train_last_date": str(usable.date.max().date())})
            model_manifest[f"{variant}/{model_key}"] = {"artifact": filename, "features": cols, **fit_info}
            print(f"  fitted {variant}/{model_key}: n={len(usable):,}; features={len(cols)}")

    pd.DataFrame(training_rows).to_csv(OUT / "training_rows_by_model.csv", index=False)
    audit = {
        "training_period": [str(TRAIN_START.date()), str(TRAIN_END.date())],
        "test_period": "2026 observations only; rows after today's date are discarded",
        "primary_stations": PRIMARY_STATIONS,
        "excluded_station": "ASS (Assy)",
        "expected_days_per_training_station": len(expected_days),
        "training_date_max": str(train.date.max().date()),
        "test_data_used_for_fit": False,
        "test_data_used_for_preprocessing_or_scaler_fit": False,
        "preprocessing": "Feature engineering is deterministic; StandardScaler is inside Ridge Pipeline and fitted only within training folds / final training fit; no imputation is performed.",
        "ridge_hyperparameter_selection": "GroupKFold by station using training rows only.",
        "variant_A": "Elevation and calendar season only.",
        "variant_B": "Variant A plus same-day observed pressure anomaly, humidity, and wind; not an advance forecast when those values are not known.",
        "models": model_manifest,
        "python": platform.python_version(), "pandas": pd.__version__, "sklearn": sklearn.__version__, "xgboost": xgboost.__version__,
    }
    (OUT / "leakage_audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(f"\nLeakage audit saved: {OUT / 'leakage_audit.json'}")

    if args.train_only:
        print("--train-only selected: training completed; 2026 evaluation skipped.")
        return 0

    test = load_2026_data(metadata)
    if test is None:
        print("\nAll eight model variants have been trained and saved.")
        print("2026 source files are not present yet, so no observed-vs-predicted metrics were created.")
        print(f"Place the six 2026 Excel exports in: {TEST_RAW}")
        print("Then run: python src/run_2026_validation.py")
        return 0

    # Test target is only accessed after every model has been fitted and serialized.
    if test.date.min() < TEST_START or test.date.max() > pd.Timestamp.today().normalize():
        raise AssertionError("2026 test date boundary check failed.")
    predictions = []
    metric_rows = []
    for variant, model_specs in features.items():
        for model_key, cols in model_specs.items():
            model, _ = fitted[(variant, model_key)]
            usable = test.dropna(subset=cols + [TARGET]).copy()
            if usable.empty:
                print(f"No complete 2026 rows for {variant}/{model_key}; skipped.")
                continue
            y_pred = model.predict(usable[cols])
            y_true = usable[TARGET].to_numpy(dtype=float)
            part = usable[["station_id", "date"]].copy()
            part["variant"] = variant
            part["model"] = model_key
            part["y_true_c"] = y_true
            part["y_pred_c"] = y_pred
            part["error_c"] = y_pred - y_true
            part["absolute_error_c"] = np.abs(y_pred - y_true)
            predictions.append(part)
            metric_rows.append(metric_row(y_true, y_pred, model_key, variant, len(usable)))

    if not predictions:
        raise ValueError("No 2026 rows contain all required features and target temperature.")
    pred = pd.concat(predictions, ignore_index=True)
    metrics = pd.DataFrame(metric_rows).sort_values(["variant", "RMSE_C"])
    pred.to_csv(OUT / "predictions_2026.csv", index=False)
    metrics.to_csv(OUT / "metrics_2026_overall.csv", index=False)

    station_rows = []
    for (variant, model, station), g in pred.groupby(["variant", "model", "station_id"]):
        station_rows.append(metric_row(g.y_true_c.to_numpy(), g.y_pred_c.to_numpy(), model, variant, len(g)) | {"station_id": station})
    pd.DataFrame(station_rows).to_csv(OUT / "metrics_2026_by_station.csv", index=False)
    save_plots(pred, metrics)

    audit["test_first_date"] = str(test.date.min().date())
    audit["test_last_date"] = str(test.date.max().date())
    audit["test_rows_with_temperature"] = int(test[TARGET].notna().sum())
    audit["test_rows_by_station"] = {str(k): int(v) for k, v in test.groupby("station_id").size().items()}
    audit["evaluation_completed"] = True
    (OUT / "leakage_audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")

    print("\n2026 OUT-OF-TIME RESULTS (lower MAE/RMSE is better):")
    print(metrics.to_string(index=False, float_format=lambda x: f"{x:.3f}"))
    print(f"\nPredictions and metrics: {OUT}")
    print(f"Figures: {FIG}")
    print("Important: Variant B uses same-day 2026 observations (pressure, humidity, wind); interpret it as an observation-assisted estimate, not a forecast made before the day.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise

"""
Train and evaluate the crop-recommendation model.

Dataset: "Crop Recommendation Dataset" by Atharva Ingle (Kaggle), mirrored in the
author's Harvestify repository:
  https://raw.githubusercontent.com/Gladiator07/Harvestify/master/Data-processed/crop_recommendation.csv
2200 rows, 22 crops x 100 rows, features N, P, K, temperature (C), humidity (%), ph, rainfall (mm).

Run from backend/:
    python ml_training/train_crop_model.py

Outputs:
    app/ml/artifacts/crop_model.joblib     (model + feature ranges)
    app/ml/artifacts/crop_model_metrics.json
"""
import json
import pathlib
import sys
import urllib.request

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, f1_score, top_k_accuracy_score
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = pathlib.Path(__file__).resolve().parent
DATA = ROOT / "data" / "crop_recommendation.csv"
URL = "https://raw.githubusercontent.com/Gladiator07/Harvestify/master/Data-processed/crop_recommendation.csv"
OUT = ROOT.parent / "app" / "ml" / "artifacts"
FEATURES = ["N", "P", "K", "temperature", "humidity", "ph", "rainfall"]
SEED = 42


def main() -> int:
    if not DATA.exists():
        DATA.parent.mkdir(parents=True, exist_ok=True)
        print(f"Downloading dataset from {URL}")
        urllib.request.urlretrieve(URL, DATA)

    df = pd.read_csv(DATA)
    assert list(df.columns) == FEATURES + ["label"], df.columns
    X, y = df[FEATURES].to_numpy(), df["label"].to_numpy()

    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, stratify=y, random_state=SEED)

    rf = RandomForestClassifier(n_estimators=300, min_samples_leaf=2, random_state=SEED, n_jobs=-1)
    baseline = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000))

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)
    rf_cv = cross_val_score(rf, X_tr, y_tr, cv=cv, scoring="accuracy")
    lr_cv = cross_val_score(baseline, X_tr, y_tr, cv=cv, scoring="accuracy")

    rf.fit(X_tr, y_tr)
    baseline.fit(X_tr, y_tr)
    pred = rf.predict(X_te)
    proba = rf.predict_proba(X_te)

    # Simple robustness probe: add realistic measurement noise to the test set
    # (+/-15% on N/P/K and rainfall, +/-0.5 pH, +/-2 C, +/-5% RH) and re-score.
    rng = np.random.default_rng(SEED)
    noisy = X_te.copy().astype(float)
    for j, f in enumerate(FEATURES):
        if f in ("N", "P", "K", "rainfall"):
            noisy[:, j] *= rng.uniform(0.85, 1.15, len(noisy))
        elif f == "ph":
            noisy[:, j] += rng.uniform(-0.5, 0.5, len(noisy))
        elif f == "temperature":
            noisy[:, j] += rng.uniform(-2, 2, len(noisy))
        else:
            noisy[:, j] += rng.uniform(-5, 5, len(noisy))
    noisy_acc = accuracy_score(y_te, rf.predict(noisy))

    ranges = {f: [float(df[f].min()), float(df[f].max())] for f in FEATURES}
    metrics = {
        "model": "RandomForestClassifier(n_estimators=300, min_samples_leaf=2)",
        "dataset": {"name": "Crop Recommendation Dataset (Atharva Ingle, Kaggle)", "url": URL, "rows": int(len(df)),
                    "classes": sorted(df["label"].unique().tolist()), "rows_per_class": int(df["label"].value_counts().min())},
        "split": "stratified 80/20 train/test, random_state=42",
        "cv_accuracy_rf": {"mean": round(float(rf_cv.mean()), 4), "std": round(float(rf_cv.std()), 4)},
        "cv_accuracy_logreg_baseline": {"mean": round(float(lr_cv.mean()), 4), "std": round(float(lr_cv.std()), 4)},
        "test_accuracy": round(float(accuracy_score(y_te, pred)), 4),
        "test_macro_f1": round(float(f1_score(y_te, pred, average="macro")), 4),
        "test_top3_accuracy": round(float(top_k_accuracy_score(y_te, proba, k=3, labels=rf.classes_)), 4),
        "test_accuracy_logreg_baseline": round(float(accuracy_score(y_te, baseline.predict(X_te))), 4),
        "test_accuracy_with_measurement_noise": round(float(noisy_acc), 4),
        "per_class": classification_report(y_te, pred, output_dict=True, zero_division=0),
        "feature_ranges": ranges,
        "feature_importance": dict(zip(FEATURES, [round(float(v), 4) for v in rf.feature_importances_])),
        "limitations": [
            "The dataset is small (100 rows per crop) and its provenance is not documented in detail; the per-crop "
            "value ranges are narrow and well separated, so high test accuracy mostly reflects that, not field accuracy.",
            "It contains no wheat, potato, onion, sugarcane, mustard or groundnut, and no soil type, season, irrigation or market features.",
            "Units of N, P, K are not documented by the dataset author and do NOT match Soil Health Card kg/ha values; "
            "inputs outside the training ranges are flagged as out-of-distribution.",
            "It has not been validated against real farm outcomes.",
        ],
    }

    OUT.mkdir(parents=True, exist_ok=True)
    rf.fit(X, y)  # final model on all data (metrics above are from the held-out split)
    joblib.dump({"model": rf, "features": FEATURES, "ranges": ranges, "classes": rf.classes_.tolist()}, OUT / "crop_model.joblib", compress=3)
    (OUT / "crop_model_metrics.json").write_text(json.dumps(metrics, indent=2))
    print(json.dumps({k: v for k, v in metrics.items() if k not in ("per_class",)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

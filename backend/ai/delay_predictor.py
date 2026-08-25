"""
RAILFLOW AI - Delay / ETA Prediction Model
Trains an XGBoost regressor on synthetic historical run data to predict
how many additional minutes of delay a train will accrue before reaching
its next station, given current operating conditions.
"""

import numpy as np
import pandas as pd
from pathlib import Path

try:
    import xgboost as xgb
    from sklearn.model_selection import train_test_split
    from sklearn.metrics import mean_absolute_error
    import joblib
    _HAS_XGB = True
except ImportError:
    # Sandbox / dev-machine fallback so this module still runs and is testable
    # without the full ML stack installed. Install xgboost + scikit-learn +
    # joblib (see requirements.txt) to use the real gradient-boosted model.
    _HAS_XGB = False

MODEL_PATH = Path(__file__).resolve().parent / "delay_model.joblib"

FEATURE_COLUMNS = [
    "current_delay_min",
    "speed_kmph",
    "max_speed_kmph",
    "speed_ratio",             # speed / max_speed
    "distance_to_next_km",
    "section_congestion",      # 0-1, number of trains in section / track capacity
    "priority",
    "is_single_line",
    "weather_severity",        # 0=clear,1=rain,2=fog/storm
    "num_scheduled_stops_ahead",
]


def generate_synthetic_training_data(n_samples: int = 8000, seed: int = 7) -> pd.DataFrame:
    """
    Builds a synthetic but structurally realistic dataset. Delay accrual is
    modeled as a function of congestion, weather, priority (higher priority
    trains get precedence and therefore less added delay), and how close
    the train is already running to its scheduled slot.

    In production this generator would be replaced with historical
    operational logs from the actual railway section.
    """
    rng = np.random.default_rng(seed)

    current_delay_min = rng.exponential(3.0, n_samples).clip(0, 45)
    max_speed_kmph = rng.choice([60, 80, 90, 100, 110, 120, 130], n_samples)
    speed_ratio = rng.uniform(0.4, 1.0, n_samples)
    speed_kmph = max_speed_kmph * speed_ratio
    distance_to_next_km = rng.uniform(2, 50, n_samples)
    section_congestion = rng.uniform(0, 1, n_samples)
    priority = rng.choice([1, 2, 3, 4], n_samples, p=[0.2, 0.3, 0.25, 0.25])
    is_single_line = rng.choice([0, 1], n_samples, p=[0.55, 0.45])
    weather_severity = rng.choice([0, 1, 2], n_samples, p=[0.7, 0.22, 0.08])
    num_scheduled_stops_ahead = rng.integers(0, 4, n_samples)

    # --- synthetic ground truth generation process ---
    added_delay = (
        0.6 * current_delay_min
        + 4.0 * section_congestion
        + 2.5 * is_single_line * section_congestion
        + 1.8 * weather_severity
        + 0.4 * num_scheduled_stops_ahead
        + 3.0 * (1 - speed_ratio)
        - 1.2 * (4 - priority)          # higher priority (lower number) -> less delay
        + rng.normal(0, 1.5, n_samples)  # noise
    )
    added_delay = np.clip(added_delay, 0, None)

    df = pd.DataFrame(
        {
            "current_delay_min": current_delay_min,
            "speed_kmph": speed_kmph,
            "max_speed_kmph": max_speed_kmph,
            "speed_ratio": speed_ratio,
            "distance_to_next_km": distance_to_next_km,
            "section_congestion": section_congestion,
            "priority": priority,
            "is_single_line": is_single_line,
            "weather_severity": weather_severity,
            "num_scheduled_stops_ahead": num_scheduled_stops_ahead,
            "target_added_delay_min": added_delay,
        }
    )
    return df


class _LinearFallbackModel:
    """
    Pure numpy/pandas closed-form ridge-regression fallback used only when
    xgboost/scikit-learn aren't installed (e.g. this sandbox). Same predict()
    interface as an sklearn/xgboost regressor so DelayPredictor doesn't care
    which one it got. Swap to real XGBoost in any environment with network
    access via `pip install -r requirements.txt`.
    """

    def __init__(self):
        self.coef_ = None
        self.mean_ = None
        self.std_ = None

    def fit(self, X: pd.DataFrame, y: pd.Series, alpha: float = 1.0):
        Xv = X.values.astype(float)
        self.mean_ = Xv.mean(axis=0)
        self.std_ = Xv.std(axis=0) + 1e-8
        Xn = (Xv - self.mean_) / self.std_
        Xn = np.hstack([np.ones((Xn.shape[0], 1)), Xn])  # intercept
        I = np.eye(Xn.shape[1])
        I[0, 0] = 0  # don't regularize intercept
        self.coef_ = np.linalg.solve(Xn.T @ Xn + alpha * I, Xn.T @ y.values)
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        Xv = X.values.astype(float)
        Xn = (Xv - self.mean_) / self.std_
        Xn = np.hstack([np.ones((Xn.shape[0], 1)), Xn])
        return Xn @ self.coef_


def train_model(save: bool = True):
    df = generate_synthetic_training_data()
    X = df[FEATURE_COLUMNS]
    y = df["target_added_delay_min"]

    if _HAS_XGB:
        X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=7)
        model = xgb.XGBRegressor(
            n_estimators=300,
            max_depth=5,
            learning_rate=0.05,
            subsample=0.85,
            colsample_bytree=0.85,
            objective="reg:squarederror",
            random_state=7,
        )
        model.fit(X_train, y_train)
        preds = model.predict(X_test)
        mae = mean_absolute_error(y_test, preds)
        print(f"[delay_predictor] (XGBoost) Validation MAE: {mae:.2f} minutes")
        if save:
            joblib.dump(model, MODEL_PATH)
            print(f"[delay_predictor] Model saved to {MODEL_PATH}")
        return model
    else:
        split = int(len(X) * 0.8)
        X_train, X_test = X.iloc[:split], X.iloc[split:]
        y_train, y_test = y.iloc[:split], y.iloc[split:]
        model = _LinearFallbackModel().fit(X_train, y_train)
        preds = model.predict(X_test)
        mae = float(np.mean(np.abs(preds - y_test.values)))
        print(f"[delay_predictor] (Linear fallback — install xgboost for the real model) "
              f"Validation MAE: {mae:.2f} minutes")
        return model


class DelayPredictor:
    """Loads (or trains) the model and exposes a simple predict() API used by the rest of the system."""

    def __init__(self):
        if _HAS_XGB and MODEL_PATH.exists():
            self.model = joblib.load(MODEL_PATH)
        else:
            self.model = train_model(save=_HAS_XGB)

    def predict_added_delay(self, features: dict) -> dict:
        """
        features must contain all FEATURE_COLUMNS keys.
        Returns predicted additional delay (minutes) plus a naive confidence score.
        """
        row = pd.DataFrame([{col: features[col] for col in FEATURE_COLUMNS}])
        pred = float(self.model.predict(row)[0])
        pred = max(0.0, pred)

        # Simple heuristic confidence: lower congestion & fewer stops ahead -> higher confidence
        # (A production system would derive this from ensemble variance / quantile regression.)
        confidence = 0.95 - 0.25 * features["section_congestion"] - 0.05 * features["num_scheduled_stops_ahead"]
        confidence = max(0.4, min(0.98, confidence))

        return {
            "predicted_added_delay_min": round(pred, 2),
            "confidence": round(confidence, 2),
        }


if __name__ == "__main__":
    predictor = DelayPredictor()
    sample = {
        "current_delay_min": 8,
        "speed_kmph": 95,
        "max_speed_kmph": 130,
        "speed_ratio": 95 / 130,
        "distance_to_next_km": 12,
        "section_congestion": 0.7,
        "priority": 1,
        "is_single_line": 1,
        "weather_severity": 0,
        "num_scheduled_stops_ahead": 1,
    }
    print(predictor.predict_added_delay(sample))

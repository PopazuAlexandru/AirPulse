from __future__ import annotations

import os
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.neighbors import LocalOutlierFactor
from sklearn.preprocessing import StandardScaler

from features import FEATURE_NAMES


NORMAL_DECISION_CEILING = 0.0
SEVERE_DECISION_FLOOR = -0.20
NORMAL_FEATURE_BOUNDS = {
    "rco2": (380.0, 850.0),
    "tvoc_ppb": (0.0, 220.0),
    "pm02": (0.0, 20.0),
    "pm10": (0.0, 20.0),
    "atmp": (18.0, 28.0),
    "rhum": (30.0, 70.0),
}
NORMAL_RATE_BOUNDS = {
    "d_co2_dt": 50.0,
    "delta_temp": 1.0,
    "delta_hum": 1.0,
}


class AnomalyModel:
    def __init__(self, model: LocalOutlierFactor, scaler: StandardScaler) -> None:
        self.model = model
        self.scaler = scaler

    @classmethod
    def load_or_train(cls) -> AnomalyModel:
        model_dir = Path(
            os.environ.get(
                "MODEL_DIR", str(Path(__file__).parent / "artifacts")
            )
        )
        model_path = model_dir / "model.joblib"
        scaler_path = model_dir / "scaler.joblib"
        if not model_path.is_file() or not scaler_path.is_file():
            from train_baseline import train_baseline

            train_baseline(model_dir)
        model = joblib.load(model_path)
        scaler = joblib.load(scaler_path)
        if (
            not isinstance(model, LocalOutlierFactor)
            or getattr(scaler, "n_features_in_", 0) != len(FEATURE_NAMES)
        ):
            from train_baseline import train_baseline

            train_baseline(model_dir, force=True)
            model = joblib.load(model_path)
            scaler = joblib.load(scaler_path)
        return cls(model, scaler)

    def score(self, features: dict[str, float]) -> float:
        if (
            features["rco2"] > 1000.0
            or features["tvoc_ppb"] > 300.0
            or abs(features["d_co2_dt"])
            > NORMAL_RATE_BOUNDS["d_co2_dt"]
        ):
            return 1.0
        if self._is_normal_envelope(features):
            return 0.0

        vector = pd.DataFrame(
            [{name: features[name] for name in FEATURE_NAMES}],
            columns=FEATURE_NAMES,
        )
        scaled = self.scaler.transform(vector)
        decision = float(self.model.decision_function(scaled)[0])
        normalized = (NORMAL_DECISION_CEILING - decision) / (
            NORMAL_DECISION_CEILING - SEVERE_DECISION_FLOOR
        )
        return float(np.clip(normalized, 0.0, 1.0))

    @staticmethod
    def _is_normal_envelope(features: dict[str, float]) -> bool:
        in_bounds = all(
            lower <= features[name] <= upper
            for name, (lower, upper) in NORMAL_FEATURE_BOUNDS.items()
        )
        rates_are_stable = all(
            abs(features[name]) <= limit
            for name, limit in NORMAL_RATE_BOUNDS.items()
        )
        return in_bounds and rates_are_stable

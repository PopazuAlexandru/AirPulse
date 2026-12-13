from __future__ import annotations

import argparse
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.neighbors import LocalOutlierFactor
from sklearn.preprocessing import StandardScaler

from features import EMA_WINDOW_SECONDS, FEATURE_NAMES


def generate_baseline(sample_count: int = 28800, seed: int = 42) -> pd.DataFrame:
    """Create three-second synthetic indoor measurements."""
    rng = np.random.default_rng(seed)
    sample_period_seconds = 3.0
    seconds = np.arange(sample_count, dtype=np.float64) * sample_period_seconds
    co2 = 615.0 + 230.0 * np.sin(
        2.0 * np.pi * seconds / (8.0 * 60.0 * 60.0)
    )
    co2 += rng.normal(0.0, 2.0, sample_count)
    co2 = np.clip(co2, 380.0, 850.0)
    temperature = 23.0 + 4.5 * np.sin(
        2.0 * np.pi * seconds / (24.0 * 60.0 * 60.0) - np.pi / 2.0
    )
    temperature += rng.normal(0.0, 0.2, sample_count)
    temperature = np.clip(temperature, 18.0, 28.0)
    humidity = 50.0 + 19.0 * np.sin(
        2.0 * np.pi * seconds / (18.0 * 60.0 * 60.0)
    )
    humidity += rng.normal(0.0, 0.8, sample_count)
    humidity = np.clip(humidity, 30.0, 70.0)
    tvoc = rng.uniform(0.0, 220.0, sample_count)
    pm25 = np.zeros(sample_count)
    pm10 = np.zeros(sample_count)
    delta_co2 = np.diff(co2, prepend=co2[0]) / sample_period_seconds
    ema_alpha = 2.0 * sample_period_seconds / (
        EMA_WINDOW_SECONDS + sample_period_seconds
    )
    temperature_ema = (
        pd.Series(temperature).ewm(alpha=ema_alpha, adjust=False).mean().to_numpy()
    )
    humidity_ema = (
        pd.Series(humidity).ewm(alpha=ema_alpha, adjust=False).mean().to_numpy()
    )

    return pd.DataFrame(
        {
            "rco2": co2,
            "d_co2_dt": delta_co2,
            "tvoc_ppb": tvoc,
            "pm02": pm25,
            "pm10": pm10,
            "pm_ratio": pm25 / np.maximum(pm10, 1.0),
            "delta_temp": temperature - temperature_ema,
            "delta_hum": humidity - humidity_ema,
            "atmp": temperature,
            "rhum": humidity,
        },
        columns=FEATURE_NAMES,
    )


def train_baseline(output_dir: Path, force: bool = False) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    model_path = output_dir / "model.joblib"
    scaler_path = output_dir / "scaler.joblib"
    if not force and model_path.is_file() and scaler_path.is_file():
        print(f"Using existing baseline artifacts in {output_dir}")
        return model_path, scaler_path

    training_data = generate_baseline()
    scaler = StandardScaler()
    scaled_data = scaler.fit_transform(training_data)
    model = LocalOutlierFactor(
        n_neighbors=200,
        contamination=0.02,
        novelty=True,
    )
    model.fit(scaled_data)
    joblib.dump(model, model_path, compress=3)
    joblib.dump(scaler, scaler_path, compress=3)
    print(f"Trained baseline model with {len(training_data)} samples in {output_dir}")
    return model_path, scaler_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).parent / "artifacts",
        help="directory for model.joblib and scaler.joblib",
    )
    parser.add_argument(
        "--force", action="store_true", help="retrain even when artifacts exist"
    )
    arguments = parser.parse_args()
    train_baseline(arguments.output_dir, force=arguments.force)


if __name__ == "__main__":
    main()

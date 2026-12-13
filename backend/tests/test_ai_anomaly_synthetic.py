from __future__ import annotations

import json
import os
import secrets
from collections.abc import Iterator
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

import app as service
from features import FEATURE_NAMES, FeatureEngineer, TelemetrySample
from model import AnomalyModel
from train_baseline import train_baseline


def payload(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "wifi": -52,
        "co2_ppm": 550.0,
        "pm2_5": 5.0,
        "pm10": 8.0,
        "pm1_0": 2.0,
        "atmp": 23.0,
        "rhum": 48.0,
        "serialno": "synthetic:normal",
        "tvoc_ppb": 70,
        "aqi": 2,
    }
    values.update(overrides)
    return values


@pytest.fixture(scope="module")
def model_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("synthetic-model")
    train_baseline(directory)
    return directory


@pytest.fixture(scope="module")
def client(model_dir: Path) -> Iterator[TestClient]:
    original_token = service.API_TOKEN
    original_model_dir = os.environ.get("MODEL_DIR")
    service.API_TOKEN = secrets.token_urlsafe(32)
    os.environ["MODEL_DIR"] = str(model_dir)

    with TestClient(service.app) as test_client:
        yield test_client

    service.API_TOKEN = original_token
    if original_model_dir is None:
        os.environ.pop("MODEL_DIR", None)
    else:
        os.environ["MODEL_DIR"] = original_model_dir


def post_sample(
    client: TestClient,
    sample_payload: dict[str, object],
) -> dict[str, object]:
    response = client.post(
        "/telemetry",
        json=sample_payload,
        headers={"Authorization": f"Bearer {service.API_TOKEN}"},
    )
    assert response.status_code == 200
    return response.json()


NORMAL_PROFILES = (
    {
        "rco2": 500.0,
        "pm02": 0.0,
        "pm10": 0.0,
        "atmp": 26.0,
        "rhum": 55.0,
        "tvoc_ppb": 80,
    },
    {
        "rco2": 380.0,
        "pm02": 0.0,
        "pm10": 0.0,
        "atmp": 18.0,
        "rhum": 30.0,
        "tvoc_ppb": 0,
    },
    {
        "rco2": 850.0,
        "pm02": 0.0,
        "pm10": 0.0,
        "atmp": 28.0,
        "rhum": 70.0,
        "tvoc_ppb": 220,
    },
    {
        "rco2": 400.0,
        "pm02": 2.0,
        "pm10": 3.0,
        "atmp": 21.0,
        "rhum": 40.0,
        "tvoc_ppb": 20,
    },
    {
        "rco2": 550.0,
        "pm02": 5.0,
        "pm10": 8.0,
        "atmp": 23.0,
        "rhum": 48.0,
        "tvoc_ppb": 70,
    },
    {
        "rco2": 650.0,
        "pm02": 8.0,
        "pm10": 12.0,
        "atmp": 25.0,
        "rhum": 55.0,
        "tvoc_ppb": 120,
    },
)


@pytest.mark.parametrize("profile", NORMAL_PROFILES)
def test_baseline_indoor_profiles_score_normal(
    client: TestClient,
    profile: dict[str, object],
) -> None:
    serialno = f"synthetic:normal:{profile['rco2']}"
    result = post_sample(
        client,
        payload(
            co2_ppm=profile["rco2"],
            pm2_5=profile["pm02"],
            pm10=profile["pm10"],
            atmp=profile["atmp"],
            rhum=profile["rhum"],
            tvoc_ppb=profile["tvoc_ppb"],
            serialno=serialno,
        ),
    )

    assert result["status"] == "ok"
    assert result["anomaly_score"] == 0.0
    assert result["anomaly_flag"] == 0
    assert result["reason"] == "normal"


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("co2_ppm", 1100.0),
        ("tvoc_ppb", 350),
        ("co2_ppm", 3000.0),
        ("tvoc_ppb", 2000),
        ("atmp", 42.0),
        ("atmp", 5.0),
        ("rhum", 0.0),
        ("rhum", 99.0),
    ),
)
def test_single_metric_extremes_confirm_anomaly(
    client: TestClient,
    field: str,
    value: object,
) -> None:
    serialno = f"synthetic:extreme:{field}:{value}"
    results = [
        post_sample(
            client,
            payload(**{field: value}, serialno=serialno),
        )
        for _ in range(3)
    ]

    assert [result["anomaly_score"] for result in results] == [1.0, 1.0, 1.0]
    assert [result["anomaly_flag"] for result in results] == [0, 0, 1]
    assert results[-1]["reason"] == "critical_spike_confirmed"


def test_normal_co2_with_hazardous_tvoc_is_contextually_anomalous(
    client: TestClient,
) -> None:
    serialno = "synthetic:contextual-tvoc"
    results = [
        post_sample(
            client,
            payload(co2_ppm=450.0, tvoc_ppb=1800, serialno=serialno),
        )
        for _ in range(3)
    ]

    assert results[-1]["anomaly_score"] > service.ANOMALY_THRESHOLD
    assert results[-1]["anomaly_flag"] == 1
    assert results[-1]["reason"] == "critical_spike_confirmed"


def test_rapid_co2_step_change_is_anomalous(
    client: TestClient,
) -> None:
    serialno = "synthetic:rapid-co2"
    post_sample(client, payload(co2_ppm=450.0, serialno=serialno))
    results = [
        post_sample(client, payload(co2_ppm=1700.0, serialno=serialno))
        for _ in range(4)
    ]

    assert results[-1]["anomaly_score"] > service.ANOMALY_THRESHOLD
    assert results[-1]["anomaly_flag"] == 1
    assert results[-1]["reason"] == "critical_spike_confirmed"


def test_rapid_co2_rise_within_healthy_range_is_anomalous(
    client: TestClient,
) -> None:
    serialno = "synthetic:rapid-co2-healthy-range"
    results = [
        post_sample(client, payload(co2_ppm=co2, serialno=serialno))
        for co2 in (450.0, 600.0, 750.0, 900.0, 990.0)
    ]

    assert results[-1]["anomaly_score"] > service.ANOMALY_THRESHOLD
    assert results[-1]["anomaly_flag"] == 1
    assert results[-1]["reason"] == "critical_spike_confirmed"


def test_feature_vector_contains_tvoc_and_absolute_climate_values() -> None:
    engineer = FeatureEngineer()
    sample = TelemetrySample(
        wifi=-52,
        rco2=550.0,
        pm02=5.0,
        pm10=8.0,
        atmp=23.0,
        rhum=48.0,
        serialno="synthetic:features",
        tvoc_ppb=70,
    )

    features = engineer.process(sample, now=100.0).values

    assert set(features) == set(FEATURE_NAMES)
    assert features["tvoc_ppb"] == 70.0
    assert features["atmp"] == 23.0
    assert features["rhum"] == 48.0


def test_score_escalates_monotonically_across_normal_to_anomaly_thresholds() -> None:
    class DecisionModel:
        def __init__(self, decision: float) -> None:
            self.decision = decision

        def decision_function(self, _scaled: object) -> list[float]:
            return [self.decision]

    class IdentityScaler:
        def transform(self, values: object) -> object:
            return values

    features = {
        name: 0.0
        for name in FEATURE_NAMES
    }
    features["rco2"] = 900.0
    decisions = (0.05, -0.05, -0.13, -0.16, -0.20)
    scores = [
        AnomalyModel(DecisionModel(decision), IdentityScaler()).score(features)
        for decision in decisions
    ]

    assert scores == sorted(scores)
    assert scores[0] == 0.0
    assert scores[1] == pytest.approx(0.25)
    assert scores[2] == pytest.approx(0.65)
    assert scores[3] == pytest.approx(0.80)
    assert scores[4] == 1.0
    assert ["NORMAL", "NORMAL", "NORMAL", "ANOMALY", "ANOMALY"] == [
        "ANOMALY" if score > service.ANOMALY_THRESHOLD else "NORMAL"
        for score in scores
    ]


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("co2_ppm", float("nan")),
        ("co2_ppm", float("inf")),
        ("tvoc_ppb", 65536),
        ("atmp", -40.1),
        ("rhum", 100.1),
    ),
)
def test_corrupt_sensor_payloads_return_validation_errors_without_crashing(
    client: TestClient,
    field: str,
    value: object,
) -> None:
    response = client.post(
        "/telemetry",
        content=json.dumps(payload(**{field: value}), allow_nan=True),
        headers={
            "Authorization": f"Bearer {service.API_TOKEN}",
            "Content-Type": "application/json",
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"]

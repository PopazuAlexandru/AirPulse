from __future__ import annotations

import json
import secrets
from collections.abc import Iterator

from fastapi.testclient import TestClient
import pytest

import app as service
from features import FEATURE_NAMES, FeatureEngineer, TelemetrySample
from model import AnomalyModel


def payload(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "wifi": -52,
        "rco2": 850.0,
        "pm02": 8.0,
        "pm10": 12.0,
        "atmp": 22.4,
        "rhum": 45.1,
        "serialno": "esp32:30pin_01",
        "tvoc_ppb": 85,
        "aqi": 2,
    }
    values.update(overrides)
    return values


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    class BaselineModel:
        @staticmethod
        def score(_features: dict[str, float]) -> float:
            return 0.1

    monkeypatch.setattr(service, "API_TOKEN", secrets.token_urlsafe(32))
    monkeypatch.setattr(
        AnomalyModel, "load_or_train", staticmethod(lambda: BaselineModel())
    )
    with TestClient(service.app) as test_client:
        yield test_client


def post_sample(
    client: TestClient, sample_payload: dict[str, object] | None = None
) -> dict[str, object]:
    response = client.post(
        "/telemetry",
        json=sample_payload or payload(),
        headers={"Authorization": f"Bearer {service.API_TOKEN}"},
    )
    assert response.status_code == 200
    return response.json()


def test_baseline_payload_is_normal_and_metrics_are_exposed(
    client: TestClient,
) -> None:
    result = post_sample(client)

    assert result["status"] == "ok"
    assert result["anomaly_score"] == 0.1
    assert result["anomaly_flag"] == 0
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}
    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert (
        'airpulse_co2_ppm{node="30pin_01",room="101"} 850.0'
        in metrics.text
    )
    assert (
        'airpulse_anomaly_flag{node="30pin_01",room="101"} 0.0'
        in metrics.text
    )
    assert 'airpulse_tvoc_ppb{node="30pin_01",room="101"} 85.0' in metrics.text
    assert 'airpulse_aqi{node="30pin_01",room="101"} 2.0' in metrics.text


def test_new_co2_field_and_omitted_particulate_values_are_compatible(
    client: TestClient,
) -> None:
    sample = payload()
    sample["co2_ppm"] = sample.pop("rco2")
    sample.pop("pm02")
    sample.pop("pm10")
    sample.pop("tvoc_ppb")
    sample.pop("aqi")

    result = post_sample(client, sample)

    assert result["status"] == "ok"
    metrics = client.get("/metrics").text
    assert 'airpulse_co2_ppm{node="30pin_01",room="101"} 850.0' in metrics
    assert 'airpulse_pm25_ugm3{node="30pin_01",room="101"} 0.0' in metrics
    assert 'airpulse_pm10_ugm3{node="30pin_01",room="101"} 0.0' in metrics
    assert 'airpulse_pm1_ugm3{node="30pin_01",room="101"} 0.0' in metrics
    assert 'airpulse_tvoc_ppb{node="30pin_01",room="101"} 0.0' in metrics
    assert 'airpulse_aqi{node="30pin_01",room="101"} 0.0' in metrics


def test_new_particulate_field_names_are_accepted(client: TestClient) -> None:
    sample = payload()
    sample["pm1_0"] = 1.0
    sample["pm2_5"] = sample.pop("pm02")

    result = post_sample(client, sample)

    assert result["status"] == "ok"
    metrics = client.get("/metrics").text
    assert 'airpulse_pm1_ugm3{node="30pin_01",room="101"} 1.0' in metrics
    assert 'airpulse_pm25_ugm3{node="30pin_01",room="101"} 8.0' in metrics


def test_ingestion_engineers_rate_and_ratio_and_returns_model_score(
    client: TestClient,
) -> None:
    scored_features: list[dict[str, float]] = []

    def score(features: dict[str, float]) -> float:
        scored_features.append(features)
        return 0.42

    client.app.state.model.score = score
    post_sample(client)
    result = post_sample(client, payload(rco2=880))

    assert result["anomaly_score"] == 0.42
    assert result["anomaly_flag"] == 0
    assert scored_features[1]["d_co2_dt"] > 0
    assert scored_features[1]["pm_ratio"] == pytest.approx(8.0 / 12.0)


def test_smoke_and_pm_spike_requires_three_smoothed_high_samples(
    client: TestClient,
) -> None:
    client.app.state.model.score = lambda features: (
        0.95 if features["pm02"] >= 100 else 0.1
    )
    post_sample(client)

    results = [
        post_sample(client, payload(pm02=120, pm10=150))
        for _ in range(4)
    ]

    assert [result["anomaly_flag"] for result in results] == [0, 0, 0, 1]
    assert results[-1]["reason"] == "critical_spike_confirmed"


def test_rapid_co2_accumulation_is_included_in_model_features(
    client: TestClient,
) -> None:
    scored_features: list[dict[str, float]] = []

    def score(features: dict[str, float]) -> float:
        scored_features.append(features)
        return 0.9 if features["d_co2_dt"] > 100 else 0.1

    client.app.state.model.score = score
    for co2 in (850, 880, 1200, 1700, 2300, 2900):
        result = post_sample(client, payload(rco2=co2))

    assert scored_features[2]["d_co2_dt"] > 100
    assert result["anomaly_flag"] == 1


def test_ema_smoothing_reduces_a_transient_spike(
    client: TestClient,
) -> None:
    scores = iter((0.2, 0.9, 0.2))
    client.app.state.model.score = lambda _features: next(scores)

    results = [post_sample(client) for _ in range(3)]

    assert [result["anomaly_score"] for result in results] == [0.2, 0.55, 0.38]
    assert [result["anomaly_flag"] for result in results] == [0, 0, 0]


def test_sensor_fault_is_flagged_immediately(client: TestClient) -> None:
    result = post_sample(client, payload(pm02=13.0, pm10=12.0))

    assert result["anomaly_flag"] == 1
    assert result["reason"] == "sensor_fault:out_of_bounds:pm02_exceeds_pm10"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("rco2", -0.1),
        ("rco2", 10000.1),
        ("tvoc_ppb", -1),
        ("tvoc_ppb", 65536),
        ("aqi", 6),
        ("pm02", -0.1),
        ("pm02", 1000.1),
        ("pm10", -0.1),
        ("pm10", 1000.1),
        ("atmp", -40.1),
        ("atmp", 85.1),
        ("rhum", -0.1),
        ("rhum", 100.1),
        ("wifi", -121),
        ("wifi", 1),
        ("serialno", ""),
        ("serialno", "   "),
    ],
)
def test_out_of_range_telemetry_returns_422(
    client: TestClient, field: str, value: object
) -> None:
    response = client.post(
        "/telemetry",
        json=payload(**{field: value}),
        headers={"Authorization": f"Bearer {service.API_TOKEN}"},
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "value",
    (float("nan"), float("inf"), float("-inf")),
    ids=("nan", "infinity", "negative-infinity"),
)
def test_non_finite_telemetry_returns_422(
    client: TestClient, value: float
) -> None:
    response = client.post(
        "/telemetry",
        content=json.dumps(payload(rco2=value)),
        headers={
            "Authorization": f"Bearer {service.API_TOKEN}",
            "Content-Type": "application/json",
        },
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("wifi", "-52"),
        ("rco2", "850"),
        ("pm02", True),
        ("serialno", 42),
    ],
)
def test_wrong_telemetry_types_return_422(
    client: TestClient, field: str, value: object
) -> None:
    response = client.post(
        "/telemetry",
        json=payload(**{field: value}),
        headers={"Authorization": f"Bearer {service.API_TOKEN}"},
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "field", ("wifi", "rco2", "atmp", "rhum", "serialno")
)
def test_missing_required_telemetry_fields_return_422(
    client: TestClient, field: str
) -> None:
    body = payload()
    body.pop(field)

    response = client.post(
        "/telemetry",
        json=body,
        headers={"Authorization": f"Bearer {service.API_TOKEN}"},
    )

    assert response.status_code == 422


def test_valid_values_at_physical_bounds_are_accepted(
    client: TestClient,
) -> None:
    result = post_sample(
        client,
        payload(wifi=-120, rco2=0, pm02=0, pm10=0, atmp=-40, rhum=0),
    )

    assert result["status"] == "ok"
    assert result["anomaly_flag"] == 0


@pytest.mark.parametrize(
    "headers",
    ({}, {"Authorization": f"Bearer {secrets.token_urlsafe(32)}"}),
    ids=("missing-token", "invalid-token"),
)
def test_missing_or_invalid_bearer_token_returns_401(
    client: TestClient, headers: dict[str, str]
) -> None:
    response = client.post("/telemetry", json=payload(), headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_feature_engineering_tracks_rate_ratio_and_ema_deltas() -> None:
    engineer = FeatureEngineer()
    first = TelemetrySample(**payload())
    second = TelemetrySample(**payload(rco2=880, atmp=23.0, rhum=47.0))

    first_result = engineer.process(first, now=100.0)
    second_result = engineer.process(second, now=103.0)

    assert first_result.fault_reason is None
    assert second_result.values["d_co2_dt"] == 10.0
    assert second_result.values["pm_ratio"] == 8.0 / 12.0
    assert second_result.values["delta_temp"] > 0
    assert second_result.values["delta_hum"] > 0
    assert len(engineer.devices["esp32:30pin_01"].history) == 2


def test_anomaly_streak_resets_when_scores_fall_below_threshold() -> None:
    engineer = FeatureEngineer()
    assert engineer.update_anomaly_streak("node-1", 0.66, None) == 0
    assert engineer.update_anomaly_streak("node-1", 0.90, None) == 0
    assert engineer.update_anomaly_streak("node-1", 0.66, None) == 1
    assert engineer.update_anomaly_streak("node-1", 0.65, None) == 0


def test_score_isolation_forest_normalization_is_calibrated() -> None:
    class DecisionModel:
        def __init__(self, decision: float) -> None:
            self.decision = decision

        def decision_function(self, _scaled: object) -> list[float]:
            return [self.decision]

    class IdentityScaler:
        def transform(self, values: object) -> object:
            return values

    features = {name: 0.0 for name in FEATURE_NAMES}
    assert AnomalyModel(DecisionModel(0.0), IdentityScaler()).score(features) == 0.0
    severe_score = AnomalyModel(
        DecisionModel(-0.2), IdentityScaler()
    ).score(features)
    assert severe_score == 1.0
    assert AnomalyModel(DecisionModel(0.2), IdentityScaler()).score(features) == 0.0

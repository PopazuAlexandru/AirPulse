from __future__ import annotations

import argparse
import json
import math
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


DEFAULT_URL = "http://localhost:8000/telemetry"
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def load_api_token(env_file: Path) -> str:
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            key, separator, value = line.partition("=")
            if separator and key.strip() == "API_TOKEN":
                token = value.strip().strip('"').strip("'")
                if token:
                    return token

    token = os.environ.get("API_TOKEN", "").strip()
    if token:
        return token
    raise SystemExit(f"API_TOKEN is not configured in {env_file} or the environment")


def normal_payload(index: int) -> dict[str, Any]:
    return {
        "wifi": -52,
        "co2_ppm": round(520 + 25 * math.sin(index / 2), 1),
        "pm2_5": round(5 + 1.2 * math.sin(index / 3), 1),
        "pm10": round(8 + 1.5 * math.sin(index / 3), 1),
        "pm1_0": round(2 + 0.5 * math.sin(index / 3), 1),
        "atmp": round(23 + 0.4 * math.sin(index / 3), 1),
        "rhum": round(48 + 2 * math.sin(index / 4), 1),
        "serialno": "esp32:synthetic_demo",
        "tvoc_ppb": round(70 + 8 * math.sin(index / 4)),
        "aqi": 2,
    }


def anomaly_payload(index: int) -> dict[str, Any]:
    return {
        "wifi": -52,
        "co2_ppm": 3000 + index * 10,
        "pm2_5": 120,
        "pm10": 180,
        "pm1_0": 75,
        "atmp": 38,
        "rhum": 82,
        "serialno": "esp32:synthetic_demo",
        "tvoc_ppb": 2000,
        "aqi": 5,
    }


def ramp_payload(progress: float) -> dict[str, Any]:
    return {
        "wifi": -52,
        "co2_ppm": round(500 + 2500 * progress, 1),
        "pm2_5": round(5 + 115 * progress, 1),
        "pm10": round(8 + 172 * progress, 1),
        "pm1_0": round(2 + 73 * progress, 1),
        "atmp": round(23 + 15 * progress, 1),
        "rhum": round(48 + 34 * progress, 1),
        "serialno": "esp32:synthetic_demo",
        "tvoc_ppb": round(70 + 1930 * progress),
        "aqi": round(2 + 3 * progress),
    }


def send_payload(url: str, token: str, payload: dict[str, Any]) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise SystemExit(f"Telemetry request failed ({error.code}): {detail}") from error
    except urllib.error.URLError as error:
        raise SystemExit(f"Unable to reach {url}: {error.reason}") from error

    if not isinstance(result, dict):
        raise SystemExit("Telemetry endpoint returned an invalid response")
    return result


def build_payloads(mode: str, count: int) -> list[dict[str, Any]]:
    if mode == "normal":
        return [normal_payload(index) for index in range(count)]
    if mode == "anomaly":
        return [anomaly_payload(index) for index in range(count)]
    return [ramp_payload(index / max(count - 1, 1)) for index in range(count)]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Send synthetic AirPulse telemetry to a live backend."
    )
    parser.add_argument(
        "--mode",
        choices=("normal", "anomaly", "ramp"),
        required=True,
    )
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--interval", type=float, default=3.0)
    parser.add_argument("--count", type=int, default=12)
    parser.add_argument(
        "--env-file",
        type=Path,
        default=PROJECT_ROOT / ".env",
    )
    arguments = parser.parse_args()
    if arguments.interval < 0:
        parser.error("--interval must be zero or greater")
    if arguments.count < 1:
        parser.error("--count must be at least one")
    return arguments


def main() -> None:
    arguments = parse_args()
    token = load_api_token(arguments.env_file)

    for index, payload in enumerate(build_payloads(arguments.mode, arguments.count), 1):
        result = send_payload(arguments.url, token, payload)
        score = float(result["anomaly_score"])
        classification = "ANOMALY" if score > 0.65 else "NORMAL"
        print(
            f"{index:02d}/{arguments.count} "
            f"{classification} score={score:.2f} "
            f"flag={result['anomaly_flag']} reason={result['reason']}"
        )
        if index < arguments.count:
            time.sleep(arguments.interval)


if __name__ == "__main__":
    main()

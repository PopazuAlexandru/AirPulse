import argparse
import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen


PROMETHEUS_URL = "http://localhost:9090/api/v1/query_range"
MAX_POINTS_PER_QUERY = 11000
METRICS = (
    "airpulse_temperature_celsius",
    "airpulse_humidity_percent",
    "airpulse_co2_ppm",
    "airpulse_tvoc_ppb",
    "airpulse_aqi",
    "airpulse_anomaly_score",
    "airpulse_anomaly_flag",
)


def parse_step_seconds(step):
    units = {
        "ms": 0.001,
        "s": 1,
        "m": 60,
        "h": 3600,
        "d": 86400,
        "w": 604800,
        "y": 31536000,
    }
    position = 0
    total_seconds = 0.0
    while position < len(step):
        number_start = position
        while position < len(step) and step[position].isdigit():
            position += 1
        if number_start == position:
            raise argparse.ArgumentTypeError(
                "step must be a positive Prometheus duration, such as 60s"
            )
        amount = int(step[number_start:position])
        unit = next(
            (
                candidate
                for candidate in ("ms", "s", "m", "h", "d", "w", "y")
                if step.startswith(candidate, position)
            ),
            None,
        )
        if unit is None:
            raise argparse.ArgumentTypeError(
                "step must use Prometheus duration units (ms, s, m, h, d, w, y)"
            )
        total_seconds += amount * units[unit]
        position += len(unit)

    if total_seconds < 1:
        raise argparse.ArgumentTypeError("step must be at least one second")
    return total_seconds


def fetch_chunk(metric, start, end, step):
    parameters = urlencode(
        {
            "query": metric,
            "start": format(start, ".6f"),
            "end": format(end, ".6f"),
            "step": step,
        }
    )
    with urlopen(PROMETHEUS_URL + "?" + parameters, timeout=60) as response:
        payload = json.load(response)

    if payload.get("status") != "success":
        raise RuntimeError(
            "Prometheus query failed for "
            + metric
            + ": "
            + payload.get("error", "unknown error")
        )
    return payload["data"]["result"]


def format_timestamp(epoch_seconds):
    return datetime.fromtimestamp(
        float(epoch_seconds), timezone.utc
    ).strftime("%Y-%m-%d %H:%M:%S")


def main():
    parser = argparse.ArgumentParser(
        description="Export AirPulse Prometheus telemetry to a wide CSV file."
    )
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--step", default="60s")
    args = parser.parse_args()

    if args.days <= 0:
        parser.error("--days must be a positive integer")
    step_seconds = parse_step_seconds(args.step)
    range_end = datetime.now(timezone.utc)
    end = range_end.timestamp()
    start = (range_end - timedelta(days=args.days)).timestamp()
    chunk_seconds = (MAX_POINTS_PER_QUERY - 1) * step_seconds

    rows = {}
    columns = set()
    for metric in METRICS:
        chunk_start = start
        while chunk_start < end:
            chunk_end = min(end, chunk_start + chunk_seconds)
            for series in fetch_chunk(metric, chunk_start, chunk_end, args.step):
                labels = series.get("metric", {})
                label_suffix = ",".join(
                    key + "=" + json.dumps(labels[key], ensure_ascii=False)
                    for key in sorted(labels)
                )
                column = metric + ("{" + label_suffix + "}" if label_suffix else "")
                columns.add(column)
                for sample_time, value in series["values"]:
                    timestamp = format_timestamp(sample_time)
                    rows.setdefault(timestamp, {})[column] = value
            chunk_start = chunk_end

    output_dir = Path(__file__).resolve().parent.parent / "exports"
    output_dir.mkdir(parents=True, exist_ok=True)
    filename = "airpulse_telemetry_" + datetime.now(timezone.utc).strftime(
        "%Y%m%d_%H%M%S"
    ) + ".csv"
    output_path = output_dir / filename
    fieldnames = ["timestamp"] + sorted(columns)

    with output_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
        writer.writeheader()
        for timestamp in sorted(rows):
            writer.writerow({"timestamp": timestamp, **rows[timestamp]})

    print("Exported telemetry to " + str(output_path))


if __name__ == "__main__":
    main()

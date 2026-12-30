import argparse
import json
import os
from pathlib import Path

import pandas as pd

from .sources import live


GROUP = "agentweather_raw"
KEYS = ["city", "source", "station_id", "observed_ms", "fetched_ms"]


def need(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(f"Missing {name}. Check .env or GitHub Actions.")
    return value


def make_frame(rows, expected_station=None):
    records = []

    for row in rows:
        source = row["source"]
        station = str(row.get("station", "grid"))

        if source == "aqicn":
            if station in ("grid", "None", ""):
                raise ValueError("Missing station ID")
            if expected_station and station != expected_station:
                raise ValueError("Station changed")

        observed = pd.Timestamp(row["observed_utc"])
        fetched = pd.Timestamp(row["fetched_utc"])

        if observed.tzinfo is None or fetched.tzinfo is None:
            raise ValueError("Missing timezone")

        observed = observed.tz_convert("UTC")
        fetched = fetched.tz_convert("UTC")
        age = (fetched - observed).total_seconds() / 60

        if age < -10:
            raise ValueError("Future observation")

        metadata = {
            "city", "source", "station", "station_name",
            "observed_utc", "fetched_utc"
        }
        values = {
            k: v for k, v in row.items() if k not in metadata
        }

        if not any(pd.notna(v) for v in values.values()):
            raise ValueError("Empty reading")

        records.append({
            "city": row["city"],
            "source": source,
            "station_id": station,
            "station_name": str(row.get("station_name", "-")),
            "observed_ms": int(observed.timestamp() * 1000),
            "fetched_ms": int(fetched.timestamp() * 1000),
            "observed_utc": observed.tz_localize(None),
            "fetched_utc": fetched.tz_localize(None),
            "age_minutes": float(age),
            "readings_json": pd.Series(values).to_json()
        })

    if not records:
        raise ValueError("No usable readings")

    return pd.DataFrame(records).drop_duplicates(KEYS)


def store():
    import hopsworks

    project = hopsworks.login(
        project=need("HOPSWORKS_PROJECT"),
        api_key_value=need("HOPSWORKS_API_KEY"),
        hostname_verification=True,
        engine="python"
    )
    return project.get_feature_store()


def main():
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[1] / ".env")

    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()

    if args.verify:
        data = store().get_feature_group(name=GROUP, version=1).read()

        if data.empty or data.duplicated(KEYS).any():
            raise SystemExit("Empty group or duplicate keys.")

        print("Stored rows:", len(data))
        print("Sources:", sorted(data["source"].unique()))
        print("Latest fetch UTC:", data["fetched_utc"].max())
        return

    need("OPENWEATHER_API_KEY")
    need("AQICN_TOKEN")

    rows, failures = live()

    for name, error in failures:
        print("Unavailable:", name, error)

    for row in rows:
        print(row["city"], row["source"], row["observed_utc"])

        if row["source"] == "aqicn" and not os.getenv("GITHUB_ACTIONS"):
            print("Station:", row["station"], row.get("station_name", "-"))

    if not rows:
        raise SystemExit("No source returned data.")

    expected = need("AQICN_STATION_ID") if args.write else None
    frame = make_frame(rows, expected)

    for r in frame.itertuples():
        fields = [
            k for k, v in json.loads(r.readings_json).items()
            if v is not None
        ]
        print(r.source, "age in minutes:", round(r.age_minutes), fields)

        if r.age_minutes > 120:
            print("STALE:", r.source)

    if args.write:
        group = store().get_or_create_feature_group(
            name=GROUP,
            version=1,
            primary_key=KEYS,
            event_time="observed_utc",
            online_enabled=False,
            description="Private weather and air quality snapshots in UTC"
        )
        group.insert(frame, write_options={"wait_for_job": True})
        print("Submitted rows:", len(frame))
    else:
        print("Preview only. Nothing saved.")

    if failures:
        raise SystemExit("Partial collection. Check unavailable sources.")


if __name__ == "__main__":
    try:
        main()
    except ValueError as exc:
        raise SystemExit(
            "Data check failed. Verify station and timestamps: "
            + type(exc).__name__
        ) from None
    except Exception as exc:
        raise SystemExit(
            "Collection failed: " + type(exc).__name__
        ) from None

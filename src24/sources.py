"""Private, one-city collection utilities. Never print request URLs containing credentials."""
import os
from pathlib import Path
import sys
import pandas as pd
from .core import CITY, LAT, LON, VALUES


def get(url, **params):
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry
    with requests.Session() as s:
        s.mount("https://", HTTPAdapter(max_retries=Retry(
            total=3, backoff_factor=1, status_forcelist=[429,500,502,503,504])))
        try:
            r = s.get(url, params=params, timeout=(5,25))
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError) as e:
            # Never include e itself: URLs can contain keys.
            raise RuntimeError("Source unavailable: "+type(e).__name__) from None


def weather_row(d):
    # Omitted rain = dry only for a successful response with no rain/drizzle/storm codes.
    wet = any(w["main"] in {"Rain","Drizzle","Thunderstorm","Snow"} for w in d.get("weather",[]))
    rain = (d.get("rain") or {}).get("1h", None if wet or not d.get("weather") else 0.)
    return dict(source="openweather", observed_utc=pd.to_datetime(d["dt"],unit="s",utc=True),
                temp_c=d["main"]["temp"],humidity_pct=d["main"]["humidity"],
                rain_mm=rain, wind_ms=d["wind"]["speed"],wind_deg=d["wind"].get("deg"))


def station_row(payload):
    if payload.get("status") != "ok":
        raise ValueError("Station unavailable")
    d = payload["data"]
    ts = pd.Timestamp(d["time"]["iso"])
    if ts.tzinfo is None:
        raise ValueError("Missing station timezone")
    return dict(source="aqicn",station=str(d["idx"]), station_name=d["city"]["name"],
                observed_utc=ts.tz_convert("UTC"), aqi=float(d["aqi"]),
                pm25_iaqi=pd.to_numeric(d.get("iaqi",{}).get("pm25",{}).get("v"), errors="coerce"))


def meteo(url, fields, start, end):
    obj = get(url, latitude=LAT, longitude=LON, timezone="GMT", hourly=",".join(fields),
              start_date=str(start), end_date=str(end), **({"wind_speed_unit":"ms"} if "wind_speed_10m" in fields else {}))
    x = pd.DataFrame(obj["hourly"]).set_index("time").rename(columns=fields)
    x.index = pd.to_datetime(x.index,utc=True)
    x.index.name = "time_utc"
    return x


AIR = "https://air-quality-api.open-meteo.com/v1/air-quality"
WEATHER = "https://archive-api.open-meteo.com/v1/archive"
W = {"temperature_2m":"temp_c","relative_humidity_2m":"humidity_pct",
     "precipitation":"rain_mm","wind_speed_10m":"wind_ms","wind_direction_10m":"wind_deg"}
A = {"us_aqi":"aqi", "uv_index":"uv"}


def live():
    from dotenv import load_dotenv
    from math import isfinite

    load_dotenv()
    now = pd.Timestamp.now(tz="UTC")
    hour = now.floor("h")
    rows, failed = [], []

    calls = {
        "openweather": lambda: weather_row(get(
            "https://api.openweathermap.org/data/2.5/weather",
            lat=LAT, lon=LON, units="metric",
            appid=os.environ["OPENWEATHER_API_KEY"]
        )),
        "cams": lambda: dict(
            source="cams", observed_utc=hour,
            **meteo(AIR, A, now.date(), now.date()).loc[hour].to_dict()
        ),
    }

    for name, call in calls.items():
        try:
            row = call()
            if name == "cams" and not isfinite(float(row["aqi"])):
                raise ValueError("Missing modeled AQI")
            row.update(city=CITY, fetched_utc=pd.Timestamp.now(tz="UTC"))
            rows.append(row)
        except Exception as exc:
            failed.append((name, type(exc).__name__))

    station_id = os.getenv("AQICN_STATION_ID", "").strip()
    if CITY.casefold() != "karachi" or station_id != "11790":
        raise SystemExit("Check CITY and AQICN_STATION_ID before collecting.")

    try:
        payload = get(
            f"https://api.waqi.info/feed/@{station_id}/",
            token=os.environ["AQICN_TOKEN"]
        )
        if payload.get("status") != "ok":
            raise ValueError("Station request failed")

        data = payload["data"]
        name = data["city"]["name"].casefold()

        if str(data["idx"]) != station_id or "karachi" not in name:
            raise SystemExit("Unexpected station. Nothing saved.")

        if str(data.get("aqi", "")).strip() in ("", "-", "None"):
            print("AQICN: no station AQI. Skipping station row.")
        else:
            row = station_row(payload)
            fetched = pd.Timestamp.now(tz="UTC")
            age = fetched - row["observed_utc"]

            if not isfinite(row["aqi"]) or row["aqi"] < 0:
                print("AQICN: invalid AQI. Skipping station row.")
            elif not pd.Timedelta(0) <= age <= pd.Timedelta(hours=2):
                print("AQICN: stale or future reading. Skipping station row.")
            else:
                row.update(city=CITY, fetched_utc=fetched)
                rows.append(row)

    except Exception as exc:
        failed.append(("aqicn", type(exc).__name__))

    return rows, failed


def archive(start, end):
    """Inclusive UTC dates. Proxy data; NOT station observations."""
    start, end = pd.Timestamp(start),pd.Timestamp(end)
    if end < start:
        raise ValueError("end before start")
    chunks = []
    while start <= end:
        stop = min(end, start+pd.Timedelta(days=29))
        x = meteo(WEATHER,W,start.date(),stop.date()).join(
            meteo(AIR,A,start.date(),stop.date()), how="outer")
        if x.index.has_duplicates or len(x)!=24*((stop-start).days+1):
            raise ValueError("Check archive coverage")
        chunks.append(x[VALUES])
        start = stop+pd.Timedelta(days=1)
    return pd.concat(chunks).sort_index()


if __name__ == "__main__":
    if sys.argv[1:] == ["live"]:
        rows, failures = live()
        for row in rows:
            print(row["source"], row["observed_utc"], "station:",row.get("station","-"),
                  "fields:",list(row))
        if failures:
            sys.exit(f"Check source credentials/availability: {failures}")
    elif len(sys.argv)==4 and sys.argv[1]=="archive":
        data = archive(*sys.argv[2:])
        Path("data").mkdir(exist_ok=True)
        data.to_csv("data/proxy.csv")
        print(len(data), "rows; missing fraction:"); print(data.isna().mean())
    else:
        sys.exit("python -m src24.sources live | archive YYYY-MM-DD YYYY-MM-DD")

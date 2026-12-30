"""Hourly contract. All timestamps refer to UTC hours; no forecast inputs from the future."""
import numpy as np
import pandas as pd

CITY, LAT, LON, TZ = "Karachi", 24.8607, 67.0011, "Asia/Karachi"
VALUES = ["aqi", "temp_c", "rain_mm", "humidity_pct", "uv", "wind_ms", "wind_deg"]
OUTPUTS = VALUES + ["rain_event"]
DAY = pd.Timedelta(hours=24)


def hourly(raw):
    """One already-fused city row per hour. Unknown rain is not dry."""
    x = raw[VALUES].astype(float).copy()
    x.index = pd.to_datetime(raw.index, utc=True)
    if x.index.has_duplicates or not x.index.equals(x.index.floor("h")):
        raise ValueError("Fuse duplicates and align timestamps to whole UTC hours first")
    x = x.sort_index().asfreq("h")
    for c, (low, high) in {"aqi":(0, None), "rain_mm":(0, None), "uv":(0, None),
                            "humidity_pct":(0,100), "wind_ms":(0,None),
                            "wind_deg":(0,360)}.items():
        x[c] = x[c].where(x[c].between(low, high if high is not None else np.inf))
    x = x.replace([np.inf, -np.inf], np.nan)
    x["rain_event"] = (x.rain_mm >= .1).astype(float).where(x.rain_mm.notna())
    return x


def features(y):
    """Call on contiguous hourly data. Fill inputs only. Keep originals in y."""
    x = y[VALUES].copy()
    flags = x.isna().astype(int).add_suffix("_missing")
    cols = [c for c in VALUES if c != "rain_mm"]
    x[cols] = x[cols].ffill(limit=2)
    x["rain_mm"] = x.rain_mm.fillna(0)  # placeholder WITH missing flag; not a label
    angle = np.deg2rad(x.pop("wind_deg"))
    x["wind_sin"], x["wind_cos"] = np.sin(angle), np.cos(angle)
    clock = (x.index + DAY).tz_convert(TZ)
    f = pd.DataFrame({"hour":clock.hour, "day":clock.day, "month":clock.month,
                      "weekday":clock.weekday}, index=x.index)
    for name, val, period in [("hour", clock.hour, 24), ("year",clock.dayofyear-1,365.25)]:
        f[name+"_sin"] = np.sin(2*np.pi*val/period)
        f[name+"_cos"] = np.cos(2*np.pi*val/period)
    return pd.concat([x, flags, f, x.diff().add_suffix("_change"),
                      x.shift(24).add_suffix("_lag24"),
                      *[x.rolling(w).mean().add_suffix(f"_mean{w}") for w in (3,6,24)]], axis=1)


def split(raw, validation_days=7):
    y = hourly(raw)
    x = features(y)
    targets = y.shift(-24)
    start = y.index[-1] + pd.Timedelta(hours=1) - pd.Timedelta(days=validation_days)
    complete = x.notna().all(axis=1) & targets.notna().all(axis=1) & y.notna().all(axis=1)
    train = complete & (x.index + DAY < start)
    valid = complete & (x.index >= start)
    if not train.any() or not valid.any():
        raise ValueError("Need more complete hourly history for this split")
    pending = x.tail(24)
    assert (pending.index + DAY > y.index[-1]).all()
    return x[train], targets[train], x[valid], targets[valid], y.loc[valid], pending


def errors(actual, predicted, metric):
    a, p = np.asarray(actual, float), np.asarray(predicted, float)
    delta = p - a
    if metric == "wind_deg":
        delta = (delta+180)%360-180
    den = ((a-a.mean())**2).sum()
    return {"rmse": float(np.sqrt(np.mean(delta**2))), "mae":float(np.abs(delta).mean()),
            "r2": float(1-(delta**2).sum()/den) if den and metric!="wind_deg" else None}


def demo_data(days=60):
    """Artificial, not Karachi observations."""
    rng = np.random.default_rng(15)
    hour = np.arange(days*24)
    cycle = np.sin(2*np.pi*(hour-3)/24)
    index = pd.date_range("2025-01-01", periods=len(hour), freq="h", tz="UTC")
    x = pd.DataFrame(dict(aqi=90+20*cycle+rng.normal(0,5,len(hour)),
        temp_c=28+5*cycle+rng.normal(0,1,len(hour)),
        rain_mm=(rng.random(len(hour))<.08)*rng.exponential(2,len(hour)),
        humidity_pct=60-10*cycle+rng.normal(0,3,len(hour)), uv=8*np.maximum(0,cycle),
        wind_ms=4+2*rng.random(len(hour)), wind_deg=(355+10*cycle)%360), index=index)
    return x

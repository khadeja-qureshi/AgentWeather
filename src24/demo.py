"""Run from the root: python -m src24.demo [private-hourly.csv]."""
from pathlib import Path
import sys
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor, RandomForestClassifier
from .core import DAY, OUTPUTS, split, demo_data, errors


def run(raw):
    x, y, v, actual, naive, pending = split(raw)
    if pending.isna().any().any():
        raise ValueError("Missing live inputs: repair gaps or use explicit degraded mode")
    z = pd.concat([v,pending])
    result = pd.DataFrame(index=z.index)
    for c in OUTPUTS:
        args = dict(n_estimators=24, min_samples_leaf=4, random_state=11, n_jobs=2)
        if c == "rain_event":
            model = RandomForestClassifier(**args).fit(x,y[c])
            result[c] = model.predict_proba(z)[:, -1] if 1 in model.classes_ else 0.
        elif c == "wind_deg":
            angle = np.deg2rad(y[c])
            model = RandomForestRegressor(**args).fit(x,np.c_[np.sin(angle),np.cos(angle)])
            s,co = model.predict(z).T
            result[c] = np.rad2deg(np.arctan2(s,co))%360
        else:
            result[c] = RandomForestRegressor(**args).fit(x,y[c]).predict(z)
    scores = []
    for model, pred in [("naive",naive),("forest",result.loc[v.index])]:
        for c in OUTPUTS:
            scores.append(dict(model=model, metric=c, **errors(actual[c],pred[c],c)))
    forecast = result.loc[pending.index].rename(columns={"rain_event":"rain_probability"})
    forecast.index.name = "origin_utc"
    forecast.insert(0,"valid_utc",forecast.index+DAY)
    return forecast, pd.DataFrame(scores)


if __name__ == "__main__":
    folder = Path("output")
    folder.mkdir(exist_ok=True)
    if len(sys.argv)>1:
        raw = pd.read_csv(sys.argv[1], index_col="time_utc", parse_dates=True)
        print("User CSV: offline experiment. Check source and end time.")
    else:
        raw = demo_data()
        print("SYNTHETIC DATA — not live, not submission results")
    forecast, scores = run(raw)
    scores.to_csv(folder/"scores.csv",index=False)
    forecast.to_csv(folder/"forecast.csv")
    print(scores.round(3).to_string(index=False))
    print(f"{len(forecast)} hourly forecasts written to output/forecast.csv")

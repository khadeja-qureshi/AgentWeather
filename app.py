"""Preview only. Replace the local reader with a sanitized published snapshot."""
from pathlib import Path
import pandas as pd
import streamlit as st
from src24.core import TZ, CITY

st.set_page_config(page_title="Weather24 · Preview",layout="wide")
st.title(f"{CITY} · 24-hour forecast")
st.warning("Offline preview only. The default data is synthetic. Not a live forecast or warning service.")
if not Path("output/forecast.csv").exists():
    st.info("Run python -m src24.demo from the repository root first.")
    st.stop()
data = pd.read_csv("output/forecast.csv",parse_dates=["valid_utc"]).set_index("valid_utc")
data.index = data.index.tz_convert(TZ)
data.index.name = "Local hour"
data["rain_chance_pct"] = data.pop("rain_probability")*100
st.caption(f"Local time · {TZ} · 24 hourly predictions")
cards = [("AQI","aqi"),("Temperature (°C)","temp_c"),("Rain (mm)","rain_mm"),
         ("Rain chance (%)","rain_chance_pct"),("Humidity (%)","humidity_pct"),
         ("UV index","uv"),("Wind (m/s)","wind_ms"),("Wind from (°)","wind_deg")]
for i, (title, c) in enumerate(cards):
    if i%2 == 0:
        panels = st.columns(2)
    with panels[i%2]:
        st.subheader(title)
        if c in ["wind_deg","rain_mm"]:
            st.bar_chart(data[c],color="#118580")
        else:
            st.line_chart(data[c],color="#2674B2")
with st.expander("Hourly values"):
    st.dataframe(data.drop(columns="origin_utc").round(2))
st.subheader("Offline validation · last seven labeled days")
st.dataframe(pd.read_csv("output/scores.csv").round(3),hide_index=True)
st.caption("For wind direction use angular error. A blank R² means undefined or not applicable.")

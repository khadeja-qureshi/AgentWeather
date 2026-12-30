# Weather24 · technical report worksheet
Replace each prompt with findings, evidence, dates and links. Mark unavailable results as insufficient evidence, not zero. Do not publish restricted raw readings.

## Executive summary
City, coordinates, local timezone, study period, actual deployment URL, measured strongest and weakest outputs, limitations. Clarify fixed +24h versus dashboard lead and proxy vs station coverage.

## Architecture and sources
Draw: hourly scheduler → collectors → private raw observations → shared feature pipeline → Hopsworks features/labels → trainer → registry → four LangGraph nodes → ledger/logs → sanitized snapshot → Streamlit. Add feedback from drift to training. Give source, station, unit, license, cadence, coverage and fallback for every field. Document downtime and late readings.

## Data preparation and EDA
Show per-output coverage and missingness before/after, seasonal cycles, outlier investigations and the effect of source changes. Explain the causal fill limits, missing flags, label masks, circular wind, rain threshold, timezone and alignment tests. Include one exact t to t+24 example.

## Model choices and results
Include code revision, library lock, training and validation dates, gap, final test, candidate parameters, baseline and feature list. Export a full result table (one row per model, fold and output; include naive). Show at least:
|Output / unit|Model / version|Split dates|n|RMSE|MAE|R²|Additional score|Promote? Why?|
|---|---|---|---:|---:|---:|---:|---|---|
|Fill with measured results|||||||||

Show global SHAP ranking, local prediction example, scale of explanation and model explained. Discuss worse-than-baseline metrics honestly. Include promotion and rejection evidence. Report proxy and station outcomes separately.

## Agent performance
- Forecast: complete runs / scheduled hours, freshness, model and fallback usage, latency distribution. State monitoring interval.
- Alerts: freeze threshold version. Compare predicted vs observed rule events in matching windows. Define one-to-one matching; count TP, FP and FN, precision TP/(TP+FP), recall TP/(TP+FN), false alert rate and lead time by metric. Report human review for clarity by audience. Undefined denominators are N/A.
- Report: sample bulletins, numeric consistency checks, daily and new-alert triggers, cached skips, template uses.
- LLM: successful calls, failures by reason, attempts, failure fraction, median and p95 latency, fallback success, redacted failure example.
- Drift: reference windows, thresholds, matched settled forecasts, data and model score plots, team notification, retrain outcome, time to detection, false triggers and cooldown. Separate controlled replay from live events.

## Issues, fixes and residual risks
For each: symptom → cause → fix → regression test → remaining limitation. Include station vs grid bias, delayed truth, source rights, scarce extremes, service quotas, scheduler delays and nonofficial alerts.

## Reproduction and evidence
Public app, repository release tag, commands, workflow run links, redacted Hopsworks screenshots, source links/attributions, test summary, limitations and future work. Confirm public accessibility while signed out. No API tokens.

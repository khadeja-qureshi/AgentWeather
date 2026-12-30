# Build guide | from offline tests to public dashboard

This is a development plan. Code in this guide illustrates integrations to implement, not services already running. Always run modules from the repository root. For another city edit src24/core.py, station configuration, labels, validation thresholds and time-zone rules. Keep UTC in storage.

## 1 · Accounts and first real data — day 1
1. Create an OpenWeather key with Current Weather access (https://openweathermap.org/api/current). Request an AQICN token (https://aqicn.org/data-platform/token/). Create a private project at https://run.hopsworks.ai/ and generate a project key with only needed feature store and registry permissions. Set up https://console.groq.com/keys and pick an available text model from the console. Sign in to https://share.streamlit.io with GitHub.
2. Copy .env.example to .env (PowerShell: Copy-Item .env.example .env). Fill values locally, without quotes around the variable names. git check-ignore .env must print .env. If a key was ever committed, revoke it and remove it from history. Never paste real tokens into screenshots, chat or issues.
3. Install the collectors: python -m pip install requests python-dotenv. Run python -m src24.sources live. Check source status, timestamps, station and field names; the probe prints no keys. Check coordinates and station on the AQICN map. Lock a verified station ID by changing the geographic URL to a station feed using @ID, or reject unexpected station changes. Do not call a neighboring city Karachi. Check at least two consecutive cycles.
4. Create src24/ingest.py. Call live(), persist each returned row and each failure separately. Keep fetched_utc AND observed_utc. A successful HTTP response with an old station timestamp is stale, not a new observation. Retry transient problems with bounded backoff; don't retry a bad key indefinitely. Redact credential-bearing URLs on all error paths. Add a failure if every source is down. Start hourly collection immediately after step 2 below, before model training.
5. Weather in metric units: temperature °C, relative humidity %, wind m/s and degrees from north, precipitation mm per preceding hour (approximate rain-only in Karachi; check hour bounds). The probe keeps the PM2.5 individual index, not raw µg/m³. Extract other pollutant subindices when available. CAMS UV and US AQI are gridded estimates, not station observations. Do not average incompatible AQI scales. Check https://aqicn.org/api/ before public use: credit WAQI and the originating agency, follow any notification requirements, and never publish cached AQICN records. Check Open-Meteo attribution and noncommercial limits as well.
**Pass:** three sources checked or explicit failures recorded; verified city, station and units; no secrets in Git or public logs.

## 2 · Hopsworks storage and live fusion — days 1–2
Use the SDK line recommended by your project, in an isolated environment. Verify a tiny read/write before installing the full stack. Match your project's connection instructions if host or parameters differ. Example for src24/store.py:

```python
import os
import hopsworks
from dotenv import load_dotenv

def connect():
    load_dotenv()
    project = hopsworks.login(project=os.environ["HOPSWORKS_PROJECT"],
                              api_key_value=os.environ["HOPSWORKS_API_KEY"])
    return project.get_feature_store(), project.get_model_registry()

def write(fs, name, frame, keys, time):
    fg = fs.get_or_create_feature_group(name=name, version=1,
                primary_key=keys, event_time=time, online_enabled=False)
    fg.insert(frame, write_options={"wait_for_job": True})
    return fg
```

Try with two synthetic rows first, then read with fs.get_feature_group(name="observations",version=1).read(). Use lowercase column names, stable dtypes, non-null keys and consistent UTC timestamps in the format required by the installed SDK. Define the schema explicitly, especially for fields missing from the first batch. Batch inserts by table; check job completion and read visibility before dependent jobs. If offline reads lag, pass the just-written batch into the graph and combine with confirmed history. Check free capacity and job duration; use a unified event table with typed event_kind and JSON payloads if necessary. For a shared event table expose separate logical log filters.

|Private feature group|Unique key within city (include city)|Contents|
|---|---|---|
|observations|source, station_or_grid, observed_utc, fetched_utc|raw fields, units, request status, provenance|
|features|origin_utc|fused row, features, missing flags, source, available_at|
|labels|origin_utc|valid_utc, future truth, quality and source for each label|
|forecast_ledger|run_id, valid_utc, metric|origin_utc, issued_utc, predicted value, unit, version, data age|
|agent_state|run_id|completed snapshot, active alert keys, report date, drift cooldown, model map|
|decisions|run_id, agent, sequence|when, outcome, reason, inputs/version IDs, elapsed ms|
|llm_calls|call_id|run_id, attempt, model, sanitized prompt/response, latency, status|
|failures|failure_id|call_id if applicable, stage, UTC, safe error, retry and fallback|
|drift_events|event_id|UTC, metric, type, score, threshold, sample size, action|
|evaluations|experiment_id, metric, model|window, n, scores, validation errors, feature reference, SHAP summary|

Use an immutable run_id, for example GitHub run ID plus attempt; reuse the same ID when retrying a write. Give raw rows a stable station/grid identifier, even for weather. Never store tokens. On a store outage fail the workflow visibly, retain a private redacted retry batch where allowed and reconcile later. Do not rely on a local SQLite file surviving a runner restart.

Fuse by UTC hour after sorting and deduplicating each source. Use the latest timestamp within the bucket available at job cutoff, not the nearest future row. Prioritize OpenWeather for weather, verified AQICN for AQI, and CAMS for UV; mark fallback AQI separately. Keep source-specific features and a consistent evaluation series. A late measurement can settle truth but must not silently rewrite previously issued predictions. Distinguish missing/stale from zero. Use an hourly grid; forward fill continuous inputs for at most two hours plus flags. For missing rain, zero is a flagged input placeholder only. Leave missing targets unknown. Never backfill features with future rows. For longer gaps try a documented source or abstain with a stale banner. Do not silently label stale forecasts as current.
**Pass:** repeat the same batch twice; one canonical hourly feature remains per city and hour. Read the stored data in a new Python process. Inspect late and missing inputs.

## 3 · History, labels and EDA — days 2–4
Start with a small request, then work up to 12–24 months with several seasons. Example (UTC inclusive):
```bash
python -m src24.sources archive 2025-01-01 2025-01-07
python -m src24.sources archive 2024-01-01 2025-12-31
python -m src24.demo data/proxy.csv
```
The second request replaces the first CSV. Verify each variable is actually available and not all-null. Check archive lag and overlapping dates. If UV or AQI is missing, obtain another permitted archive or approved export; do not fabricate. See https://open-meteo.com/en/docs/historical-weather-api and https://open-meteo.com/en/docs/air-quality-api. Confirm your instructor accepts modeled data for backfill. Distinguish reanalysis, archived forecasts, and station measurements. The demonstration CSV contains no station labels. Request station history separately if required. Do not claim proxy accuracy equals station accuracy.

Write src24/backfill.py: normalize archive chunks to the same raw schema with source tags, store them privately, call the SAME fusion and core.hourly/features code, carry at least 24 prior hours plus fill context across chunks. For training read features and labels from Hopsworks, not the demo CSV. Recompute only matured targets: at time T join origin t to the truth at t+24h by time, not row count unless reindexed. Store labels separately; never include future columns in X. Keep each target's missing mask separately in the production trainer; the demo uses a simpler complete-case filter. Pending rows T−23h through T give valid hours T+1h through T+24h. Read extra context for LSTM. Explicitly test that latest data is fresh and that a graph delayed past a valid hour does not publish the past as future.

Create notebooks/01_eda.ipynb or src24/eda.py BEFORE modeling. For each metric record count, source coverage, gaps by month, min/max, median, quartiles, outliers, hourly and seasonal cycles, and lag-24 correlations. Plot a missingness heatmap, daily trends, wet-hour frequency and nonzero rain distribution, wind rose, day vs night UV, and weather vs AQI associations. Compare overlapping source bias and missingness. Investigate extremes; do not automatically delete them. Export permitted aggregate figures to the app. Fit transformations on training only.
**Pass:** continuous UTC grid, exactly 24 pending hours for complete data, no imputed truth, EDA conclusions linked to feature choices.

## 4 · Model experiment and registry — days 5–8
Create src24/train.py, src24/models.py and src24/explain.py. Use a separate environment with the managed project's recommended Hopsworks client. Install statsmodels, CPU PyTorch, SHAP and scikit-learn; use python -m pip check. Resolve SDK conflicts in separate jobs with private data transfer if necessary. Pin exact working versions after local and runner smoke tests; never blindly commit git URLs with tokens in a freeze.

1. Reserve the latest 30 labeled days for a final test. On earlier history use 3 expanding training windows with 14-day validation blocks. Purge origins where origin+24h reaches the next split's first origin. Fit scalers and imputers inside each fold only. Store boundaries. Use identical valid rows for each comparison. Evaluate against observed or documented proxy truth, not filled labels.
2. Baseline: forecast at valid time v equals actual at v−24h, i.e. y[t] for origin t. Do NOT use y[t−24h] for this comparison. Start the ledger immediately using an explicitly marked baseline until trained champions exist.
3. Statistical: use statsmodels.tsa.statespace.sarimax.SARIMAX on each target series (rain occurrence modeled separately). Start with order=(1,0,0), seasonal_order=(1,0,0,24), trend="c". Fit on a bounded recent window (try 60–90 days to control runtime). For each validation origin update the fitted state with observations only through that origin using extend, then call get_forecast(steps=24).predicted_mean.iloc[-1]. Don't call predict over a series containing future observations at shorter horizons. For speed replay at daily blocks with correct origins or cache filtered states; check against a short rolling example. Track convergence.
4. Classical: adapt src24/demo.py. Use the same data cuts and train-only preprocessing. For expected rain amount consider probability × conditional mean of positive amounts; handle no wet cases. Use held-out chronological calibration for probability where data permits. Document whether the rain event is precipitation ≥0.1 mm in one hour. Never train on another provider's future probability as observed truth.
5. Deep: in PyTorch create sequences X[i-47:i+1] and y[i+24] using the UNFILTERED hourly grid; skip invalid windows, don't bridge missing rows by compressing time. Standardize using train statistics. Begin with nn.LSTM(n_features,32,batch_first=True), last timestep → Linear(32,9): six continuous outputs (AQI, temperature, rain amount, humidity, UV and speed), two direction components, one rain logit. Combine normalized regression loss with BCEWithLogitsLoss; use sigmoid only at inference. Use Adam, batches of 64, fixed seeds and early stopping on an inner time split. Restore best weights. Provide 47 warm-up hours before the 24 origin rows at inference. Use causal windows for all models, not a centered smoother.
6. Score per output: RMSE, MAE and R² in original units. Use Brier score (mean squared probability error) and reliability bins for rain; also show requested metrics vs the binary outcome. Convert directions to sin/cos, then atan2(sin,cos) in degrees modulo 360. Exclude calm hours using a documented speed cutoff; report circular MAE/RMSE and R² for each component instead of misleading raw-degree R². If a target is constant, mark R² undefined. Enforce realistic output bounds consistently, e.g. nonnegative amounts, 0–100% humidity, 0–1 probability. Evaluate the values actually served. Verify local night UV and units.
7. Track baseline, statistical, forest and LSTM scores on identical hours. Prefer lowest mean validation RMSE per scalar, Brier for rain event and angular MAE for direction. Never average errors measured in unrelated units. Compare frozen deployed models versus candidates on a common out-of-sample period not used to train either. If needed use a fixed rolling qualification window and keep it out of every candidate's fit. Avoid repeated selection against the final test. Do not promote on ties, worse scores, inadequate data or failed quality checks. If the naive wins, serve and label it as the fallback and report why. Store each version, not just the winner. Keep a separate pointer per output, e.g. champion rows in the private ledger. Update after download and prediction checks, not before. Read those version IDs at inference; latest upload is not necessarily best.
8. Save artifacts in a temporary directory: preprocessor, ordered features, units, training cutoff, timezone, station, code revision, target schema, data distribution reference, validation RMSE/MAE, weights, library versions and inference wrapper. For example:

```python
entry = mr.python.create_model(name="karachi_temp_forest",
                               metrics={"rmse":float(rmse),"mae":float(mae)})
entry.save("artifacts/temp_forest")
path = mr.get_model(name="karachi_temp_forest", version=chosen_version).download()
```

Reload the trusted bundle in a fresh process and compare predictions with local outputs. Do not load untrusted serialized objects. In the first training run establish a champion per metric that passes the gate; log reject/retain decisions too.
9. For the forest, run shap.TreeExplainer(forest)(X_valid_sample) and store mean absolute contributions and one waterfall example per output. For classifiers select the positive class and identify the explained scale. Explain component models for wind. If another model wins, use a model-agnostic SHAP or LIME wrapper on the actual inference function with training-only reference data. For an LSTM reshape flattened lag windows back to sequences; for SARIMAX hold the earlier state fixed and replay a perturbed recent window. Bound cost with a small sample and precompute offline. A forest explanation must be labeled as such, never claimed for a different winner.
**Pass:** comparison table, reproducible experiment IDs, SHAP results, version download matches, deliberate worse candidate refused.

## 5 · Four agents and durable state — days 9–11
Install langgraph and groq; rerun tests to enable the optional graph test. Implement src24/agents.py and src24/hourly.py. Use src24/graph.py as follows:

```python
previous = load_latest_completed_state(city)
graph = build(forecast_node, alert_node, report_node, drift_node, write_decision)
state = graph.invoke({"run_id":run_id, "city":city, "previous":previous})
save_completed_snapshot(state)
```

The names above are your functions to write. Persist outputs inside each node before returning a small JSON-safe change and a reason. Save only the IDs and fields needed to resume, not an ever-growing nested copy of previous. Restore last valid state on the next fresh runner; do not mark partial runs completed. Log decisions including skipped actions, timeouts, fallback, alert suppression and retraining refusal. Store concise operational reasons, not hidden chain-of-thought.

**Forecast:** read the champion map and latest available features including lookback; check freshness, align columns, predict and write one row per numeric output per valid time. 24 × 8 = 192 rows per complete run. Include units and uncertainty/data quality flags. Reuse a downloaded multi-output model across outputs. If unavailable use the naive value or skip that output with a reason. Don't let an LLM generate numbers.

**Alert:** store versioned thresholds in config/alerts.json. Compare each forecast hour against fixed rules. For example, use US AQI categories only for validated US AQI (https://www.airnow.gov/aqi/aqi-basics/) and WHO UV categories (https://www.who.int/news-room/questions-and-answers/item/radiation-the-ultraviolet-(uv)-index). For temperature include both high and low, for precipitation include mm plus probability, for humidity include high humidity with heat, for wind compare sustained speed with direction as context. Agree thresholds with your instructor using local authority sources; label custom cutoffs as academic flags, not official warnings. Direction alone is not a hazard. Unit-test values below, at and above each boundary. Merge adjacent hours, fingerprint by city, metric, severity and overlapping interval, and mark new/escalated/continued/resolved alerts. Write separate reviewed messages for the public, sensitive groups and outdoor workers. Never let a language model set severity or suppress a rule. If missing input, show unknown rather than safe.

**Report:** each invocation checks local date and new/escalated alert IDs. If neither changed, reuse the prior bulletin and log skipped. Otherwise prepare a fact object with local times, extremes, rain totals, peak risk windows, units and alert IDs. Use Groq chat completions with low temperature and a short timeout. Prompt example: "Write a 100-word city weather bulletin using only the supplied facts. Preserve times, units, alert levels and uncertainty. Do not invent numbers, causes or official warnings." Validate every factual claim against inputs; better, insert deterministic values into approved placeholders. If credentials are absent, request times out, values change or output fails validation, use a deterministic template with the same verified facts. Store each sanitized prompt and returned text (or null on timeout), model, duration, status and attempt in llm_calls; also write each failure to failures. No raw station dumps or keys in prompts. Provider documentation: https://console.groq.com/docs/text-chat.

**Drift:** run every cycle. For data drift compare recent 7 days of each feature with a training reference matched for hour and season; use fixed training quantile bins and population stability index, summing (live fraction − reference fraction) × log(live fraction / reference fraction) with smoothing and clipping of out-of-range bins. Handle constant features and track missingness/source switches separately. Example starting trigger PSI >0.20; calibrate by historical replay. For performance drift join previously issued forecasts to actuals at valid_utc, same city, source, version and comparable horizon. Select ONE fixed-lead prediction per hour or evaluate lead buckets independently. Avoid 24 duplicate errors for the same actual. Compare last 72 settled hours with the matching validation reference. Example: at least 48 eligible errors, MAE >1.3 × validation MAE plus an absolute noise floor, two consecutive breaches and a 24-hour cooldown. Use Brier for probability and angular MAE for direction. Zero validation error needs an absolute threshold. Insufficient evidence ≠ no drift. On a real breach persist the event, send a GitHub issue notification with non-sensitive counts or a private team webhook, request training and record the result. Source outages should trigger repair rather than training on junk. Deduplicate and retry failed notifications; never bypass the model gate.
**Pass:** force an LLM timeout, replay the same alert, perturb features, inject bad matured predictions, test insufficient history and restart a process. Verify ledger, logs, fallback, team message and retraining state.

## 6 · Automation — days 12–13
GitHub → Settings → Secrets and variables → Actions → New repository secret. Add the five secret keys from .env.example (including the project name for the example below). Put GROQ_MODEL under Variables. Use minimum permissions. Keep credentials away from untrusted pull requests. Only trusted maintainers should edit operational workflows. Pin actions to reviewed commit SHAs for production.

Keep the supplied CI. Create .github/workflows/operate.yml ONLY when you implement src24.hourly, src24.train and a tested requirements-pipeline.txt. Begin with workflow_dispatch only. Example single workflow with separate commands (UTC):

```yaml
name: Operate Weather24
on:
  workflow_dispatch:
    inputs:
      mode:
        description: Job
        type: choice
        options: [hourly, train]
        default: hourly
  schedule:
    - cron: "17 * * * *"
    - cron: "43 21 * * *"
permissions:
  contents: read
concurrency:
  group: weather24-writer
  cancel-in-progress: false
jobs:
  run:
    runs-on: ubuntu-latest
    timeout-minutes: 50
    env:
      HOPSWORKS_PROJECT: ${{ secrets.HOPSWORKS_PROJECT }}
      HOPSWORKS_API_KEY: ${{ secrets.HOPSWORKS_API_KEY }}
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
          cache: pip
          cache-dependency-path: requirements-pipeline.txt
      - run: python -m pip install -r requirements-pipeline.txt
      - name: Collect, settle truth, engineer and run graph
        id: hourly
        if: github.event.schedule == '17 * * * *' || inputs.mode == 'hourly'
        env:
          OPENWEATHER_API_KEY: ${{ secrets.OPENWEATHER_API_KEY }}
          AQICN_TOKEN: ${{ secrets.AQICN_TOKEN }}
          GROQ_API_KEY: ${{ secrets.GROQ_API_KEY }}
          GROQ_MODEL: ${{ vars.GROQ_MODEL }}
        run: python -m src24.hourly
      - name: Daily, manual or drift training
        if: github.event.schedule == '43 21 * * *' || inputs.mode == 'train' || steps.hourly.outputs.retrain == 'true'
        run: python -m src24.train
```

At the end of hourly.py use:
```python
import os
if os.getenv("GITHUB_OUTPUT"):
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        print("retrain=" + str(bool(state["retrain"])).lower(), file=out)
```
Use a dedicated least-privilege team notification secret if needed. Persist a pending training request before emitting the output and clear only on success, so the next job can retry. No second schedule is needed for a drift request. At 21:43 UTC it is 02:43 the next day in Karachi. Test hourly → daily → forced drift in a private test namespace. Keep test logs clearly flagged. Check that no duplicate job is running, and send operational failure notifications separately. If training is too slow, split into another workflow using workflow_dispatch with limited actions:write permission and a single-training lock. Use CPU builds, cap epochs, avoid reinstalling unused packages, measure daily job cost. A cron schedule is not a delivery guarantee. Each job should check the last completed timestamp, repair missing hours from approved history if possible and mark repairs, never invent missed live forecasts. Check scheduled workflows remain enabled.
**Pass:** observe scheduled jobs on main, confirm stored rows and hourly forecasts, manual and drift runs, test a delayed job, document actual runtime.

## 7 · Dashboard and deployment — days 14–16
1. Replace local output CSV reads with a managed, read-only source. Use a narrow Hopsworks credential only if its scope really prevents access to restricted tables. Otherwise push a curated JSON snapshot from the workflow to a separate private managed store or separate private GitHub data repository using a fine-grained writer. Streamlit reads with an independent read-only key using st.secrets. Never ship credentials to the browser. Only publish content you have permission to display, e.g. model-derived predictions, aggregates and redacted statuses, never AQICN archives or full internal prompts. Include source attribution. Do not use output/ on a separate GitHub runner as Streamlit storage.
2. Build pages: Overview (generated_at, data cutoff, local hours, model versions, report and eight outputs grouped into six categories); Agent Activity (rules, audience, severity, times, fallback status, decisions); EDA (all six, data completeness and provenance); Models (comparison table and labeled SHAP charts); Monitoring (data and performance drift time series, thresholds, actions, failed calls, stale and empty states). Cache reads for 5–15 minutes. Show the latest COMPLETE run and a stale banner after missed cycles. Never treat no data as no hazards. Do not train inside Streamlit.
3. Run python -m streamlit run app.py locally pointing at cloud data. Check mobile width, missing logs, failed reads, one full local day including midnight, units and timezone. Remove the synthetic preview notice only after replacing all demo readers. Add an educational disclaimer and links to official advisories.
4. Push to main. At https://share.streamlit.io/ choose Create app → GitHub repository, main, app.py. Match the tested Python version in settings, add only needed app secrets via Advanced settings, deploy, and set public access. Open the shared URL in a signed-out window and check all pages. Confirm forecast timestamps change after the next hourly cycle. Paste the verified URL at the top of README and in the GitHub About website field. Check again before grading.
**Pass:** a visitor without GitHub or Hopsworks login can see all required panels without accessing secrets or private raw data.

## 8 · Evaluation and submission — days 17–21 or longer
Run long enough for forecasts to mature. Save evidence while working: redacted run links, table counts, experiment versions, plots, real dates, report examples and failures. Never claim a detection, alert, accuracy or uptime you did not measure. A short live run may have no rain or drift; documented replay is valid evidence of behavior, not live performance. Fill REPORT.md and replace README starter notes with real status, architecture, environment setup, reproducibility commands, source credits, known issues, screenshots, the dashboard and report links. Use a clean clone to retest. Verify repo and dashboard access in incognito. Remove synthetic results, raw data, model binaries, placeholders and all secrets from published material. Submit only https://github.com/YOUR_USERNAME/weather24 with your actual username.

### Troubleshooting
- 401 or provider error: check activation, subscription, token variable and station; never log the full request URL. 429: cache requests privately as permitted, batch by month, respect retry headers and limits.
- Training frame empty: print counts by source, field and hour; check UTC units, numeric AQI, UV coverage, label shift, and long gaps before reducing quality requirements.
- Hopsworks insert schema differs: normalize dtypes and keys, compare event timestamp format, use a deliberate new version for a schema change. Do not silently recreate tables each run.
- Streamlit says no file: the offline preview is not a deployment; provide the cloud reader and deploy requirements separately.
- Two drift events per hour: use stable event IDs, persistent cooldown and a single writer. Check whether you counted the same target from multiple runs.

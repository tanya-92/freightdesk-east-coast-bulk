# FreightDesk — East Coast Bulk: Complete Technical & Functional Guide

> **Problem Statement:** *"Development of an Intelligent Freight Forecasting Model for Optimized Vessel Chartering and Bulk Cargo Procurement from overseas to East Coast of India"* (Ministry of Steel PSU Chartering & Procurement Desk).

FreightDesk is a server-rendered **Django 5 + SQLite + Machine Learning** decision-support application designed for steel-plant chartering managers and raw-material procurement officers (coking coal, thermal coal, limestone) importing into East Coast India ports (**Paradip, Visakhapatnam, Gangavaram, Dhamra, Haldia**). It operates **100% offline** with zero external CDN dependencies.

---

## 1. End-to-End Architecture

```mermaid
flowchart LR
  CSV["data/freight_project_dataset.csv<br/>(310 monthly rows, 2001-01 to 2026-10)"] -->|import_dataset| DB[(SQLite: db.sqlite3)]
  FIX["apps/voyage/fixtures/*.json<br/>(Ports, Vessels, Routes, Assumptions)"] -->|loaddata| DB

  DB --> ML["ML Pipeline<br/>features.py + backtest.py + conformal.py"]
  ML -->|manage.py backtest| BT["BacktestResult Table<br/>(5,964 OOS rows)"]
  ML -->|manage.py train| ART["media/models/*.joblib<br/>+ model_card.json"]

  ART --> SVC["Forecast Service<br/>(services.py + explain.py)"]
  DB --> SVC
  SVC --> CALC["Pure Domain Calc<br/>(apps/voyage/calc.py)"]
  SVC --> STRAT["Charter & Procurement Engine<br/>(apps/strategy/engine.py)"]
  CALC --> STRAT

  BT --> VIEWS["Django Views & Templates<br/>(7 Screens + HTMX + ECharts 5)"]
  SVC --> VIEWS
  CALC --> VIEWS
  STRAT --> VIEWS
```

---

## 2. Technology Stack & Design Choices

| Layer | Technology | Role in This Project | Why Chosen |
|---|---|---|---|
| **Runtime & Web** | Python `3.14.4`, Django `5.1.15` | Routing, ORM, Django Forms validation, Templates, Admin config | Server-rendered HTML is fast, deterministic, auditable, and needs no Node build chain |
| **Database** | SQLite (`db.sqlite3`) | Stores `MonthlyObservation`, `BacktestResult`, `TrainedModel`, `Scenario`, `Port`, `VesselClass`, `Route`, `Assumption` | Single-file ACID persistence; `/model/` reads precomputed backtests directly from SQLite |
| **Static Assets** | WhiteNoise `6.12.0` + `static/css/app.css` | Serves CSS, JS, fonts, and charts offline without Nginx/CDN | Hand-written CSS variables support Light/Dark themes and A4 print stylesheets |
| **Interactivity** | HTMX `2.0.3` + Vanilla JS (`shortcuts.js`) | Partial DOM swaps on `/voyage/` & `/procurement/`, keyboard navigation (`g d`, `g v`, ...) | Live updates without SPA state bloat; standard POST fallback works everywhere |
| **Charts** | Apache ECharts `5.5.1` (`charts.js`) | Historical BDI + forecast fan, SHAP bars, 12M cumulative spend, residuals | Canvas rendering handles 310+ points with zoom brush, log/linear switch, and resize |
| **ML & Econometrics** | `statsmodels 0.15.0`, `lightgbm 4.7.0`, `shap 0.54.1`, `scikit-learn 1.9.1`, `joblib 1.6.0` | Walk-forward ARIMA/SARIMAX/LightGBM, conformal intervals, TreeExplainer SHAP | Small monthly sample (310 rows) demands regularized shallow trees + econometric anchors |
| **Testing** | `pytest 9.2.0` + `pytest-django 4.14.0` | Unit math verification, future-leakage assertions, HTTP & HTMX view integration tests | Prevents subtle multi-horizon leakage and port-draft validation regressions |

### Python 3.14 Compatibility Shim
Django `5.1.15` uses `copy(super())` inside `django.template.context.BaseContext.__copy__`, which raises an `AttributeError` under Python `3.14` during Admin rendering and Django test client template capture. [apps/core/apps.py](file:///c:/Users/ASUS/Desktop/freight%20manager/apps/core/apps.py) applies a startup patch in `CoreConfig.ready()` so all Admin pages and tests run cleanly.

---

## 3. Codebase Map

```text
freightdesk/
  settings.py               # Env-driven DEBUG/SECRET_KEY/ALLOWED_HOSTS, Asia/Kolkata TZ, WhiteNoise
  urls.py                   # Routes for all 7 screens, HTMX partials, JSON/CSV APIs, /admin/
apps/
  core/
    apps.py                 # Startup patch for Python 3.14 BaseContext.__copy__
    context_processors.py   # Injects ui_theme, ui_horizon (1M/3M), ui_currency (USD/INR), latest BDI/FX
    templatetags/fmt.py     # |inr (Indian comma grouping), |inr_cr, |usd, |pts, |comma, {% cur %}
    views.py                # /theme/, /preferences/, /api/forecast.json, /api/history.json
  market/
    models.py               # MonthlyObservation (310 rows: raw + engineered + target columns)
    forms.py                # MonthlyObservationForm (validates & snaps date to 1st of month)
    views.py                # /data/ CRUD + feature recomputation + CSV export + background retrain thread
    management/commands/
      import_dataset.py     # Idempotent loader for data/freight_project_dataset.csv
  forecasting/
    models.py               # TrainedModel, ForecastRun, BacktestResult, RetrainJob
    services.py             # Loads joblib bundles, runs live/shocked inference, decomposes ensemble
    views.py                # /model/ dashboard reading BacktestResult & TrainedModel from SQLite
    ml/
      features.py           # Zero-leakage feature builder, CSV parity verifier, staleness tracker
      backtest.py           # Expanding-window walk-forward validator (1M & 3M) + model fitting
      conformal.py          # Rolling signed log-residual 80% conformal interval calibration
      ensemble.py           # Dynamic inverse-MAPE weighting of top 2 models
      explain.py            # LightGBM SHAP -> integer index points + plain-English summaries
    management/commands/
      backtest.py           # Populates BacktestResult table across primary_2013 & early_2005 schedules
      train.py              # Fits production t+1M & t+3M bundles, writes joblib + model_card.json
  voyage/
    models.py               # VesselClass, Port, Route, Assumption (editable in Django Admin)
    calc.py                 # Pure-Python freight, demurrage, draft constraint & landed cost formulas
    forms.py                # VoyageCalculatorForm with berth draft validation
    views.py                # /voyage/ controller + HTMX OOB comparison renderer
    admin.py                # Django Admin registrations
    fixtures/               # Seed JSONs: vessels, ports, routes (50 pairs), assumptions
  strategy/
    models.py               # Scenario, RecommendationLog
    engine.py               # Spot vs 3/6/12M Period/COA, CFR vs FOB, 4x12 procurement calendar
    forms.py                # StrategyForm, ScenarioShockForm
    views.py                # /, /strategy/, /procurement/, /scenarios/, /scenarios/compare/
templates/                  # Server-rendered Django templates + HTMX partials
static/                     # Hand-written app.css, ECharts/shortcut JS, offline vendor assets
notebooks/                  # 01_eda.ipynb & 02_backtest_report.ipynb (executed with saved plots)
tests/                      # pytest suite (test_ml_pipeline.py, test_voyage_calc.py, test_views.py)
```

---

## 4. Data & Machine Learning Pipeline (`apps/forecasting/`)

### 4.1 Dataset Audit & Live Inference Handling
- **Source:** `data/freight_project_dataset.csv` (`310` rows from `2001-01-01` to `2026-10-01`, `is_filled = 0` everywhere).
- **Raw Drivers:** `bdi`, `brent_usd_bbl`, `usd_inr`, `coal_aus_usd_mt`, `iron_ore_usd_mt`, `wheat_usd_mt`, `maize_usd_mt`, `natgas_eu_usd_mmbtu`.
- **Target Range & Transform:** BDI ranges from `317` to `11,440` (`2008` peak). ADF tests confirm raw `bdi` is non-stationary (`p = 0.07409`), whereas `log_bdi` (`p = 0.01225`) and `target_log_ret_next1` (`p < 0.0001`) are stationary. All forecasting operates in **log / log-return space**:
  $$\text{target\_log\_ret\_next}h_t = \ln(\text{BDI}_{t+h}) - \ln(\text{BDI}_t)$$
- **Missing Live Data (`2026-10`):** Five commodity columns (`coal_aus_usd_mt`, `iron_ore_usd_mt`, `wheat_usd_mt`, `maize_usd_mt`, `natgas_eu_usd_mmbtu`) have `NaN` in the final row (`last: Sep 2026`). Training drops rows lacking future targets (`target_bdi_next1` last 1 row, `target_bdi_next3` last 3 rows), while live inference **retains `2026-10`** by carrying forward `Sep 2026` levels (`0.00%` m/m) and surfacing `stale (last: Sep 2026)` badges and amber banners in the UI.

### 4.2 Zero-Leakage Guarantee (`features.py` & `backtest.py`)
1. **Backward-Only Feature Recomputation:** `recompute_backward_features()` derives `log_bdi`, `bdi_lag{1,2,3,6,12}`, `bdi_ma{3,6}`, `bdi_mom1`, `bdi_vol6` (`pct_change(1).rolling(6).std(ddof=1)`), `<driver>_chg1`, `bdi_ratio_ma{3,6}`, and calendar cycles strictly from data at `<= t`, verified by `np.allclose` assertions against the CSV.
2. **Multi-Horizon Target Cutoff Guard:** At any walk-forward evaluation cutoff date $t_{\text{cut}}$, a training row $(X_s, y_{s,h})$ is included **only if** its target date satisfies $s + h \le t_{\text{cut}}$. Thus, when predicting at `2020-06-01` for `t+3M`, rows `2020-04-01`..`2020-06-01` are excluded from fitting because their 3-month future BDI is not yet realized at `2020-06-01`.
3. **Rolling Causal Calibration:** Ensemble weights and conformal residual quantiles at step $t$ only read historical `BacktestResult` predictions whose `target_month <= t`.

### 4.3 Walk-Forward Validation & Models
Two walk-forward schedules run (step `1M`, refit every `12M`):
- **`primary_2013`:** First training end `2012-12-01` (OOS `2013–2026`, `n=166` for 1M, `n=164` for 3M).
- **`early_2005`:** Supplementary early pass (`2004-12-01` start, `n=262`/`260`) to evaluate `2001-08 Boom` and `2008-09 Crash` out-of-sample without leakage.

Models compared:
1. **Naive:** $\hat{y}_{t+h} = \text{BDI}_t$
2. **Seasonal Naive:** $\hat{y}_{t+h} = \text{BDI}_{t+h-12}$
3. **ARIMA on `log_bdi`:** Low-order ARIMA updated causally via `res.apply(hist_log)` without refitting parameters between 12-month checkpoints.
4. **SARIMAX:** `SARIMAX(order=(1,0,0), trend='c')` on standardized stationary/mean-reversion covariates (`log_bdi`, `iron_ore_usd_mt_chg1`, `coal_aus_usd_mt_chg1`, `monsoon`, `month_cos`).
5. **LightGBM Regressor (1M & direct 3M):** Regularized shallow trees (`max_depth=3, num_leaves=7` for 1M; `max_depth=2, num_leaves=4, reg_lambda=8.0` for 3M, monotonic constraints off) with time-ordered tail early stopping inside the fold window.
6. **LightGBM Quantile (`0.1 / 0.5 / 0.9`) vs. Rolling Conformal Intervals:** Trailing 60-month signed log-residual quantiles (`P10` / `P90`) achieved `79.5%` (1M) and `75.6%` (3M) empirical 80% coverage on the `primary_2013` OOS window (within the `75–85%` target band), outperforming raw quantile trees (`70.5%` / `77.4%` average calibration), so conformal intervals are selected.
7. **Inverse-MAPE Ensemble:** Dynamically blends the **top 2** models by trailing OOS MAPE (`~51% LightGBM + 49% SARIMAX` on 1M; `~53% LightGBM + 47% ARIMA` on 3M), beating Naive MAPE on both horizons (`20.34%` vs `21.31%` at 1M; `34.94%` vs `36.14%` at 3M).

### 4.4 Transparent Model Attribution (`explain.py` & `services.py`)
- **Contribution Bar:** Shows exact arithmetic from each component model to the ensemble move:
  $$\Delta \text{Ensemble} = w_1 \Delta M_1 + w_2 \Delta M_2$$
- **LightGBM SHAP:** Uses `shap.TreeExplainer` relative to the model's training-mean expectation (`Baseline -> LightGBM prediction`) converted into signed BDI index points, with color semantics matching procurement impact (**Red** = pushes freight higher/adverse; **Green** = pushes freight lower/favorable).
- **SARIMAX / ARIMA Decomposition:** Algebraically breaks down the partner model's log-return forecast into `BDI mean-reversion (log_bdi)`, `Seasonal cycle`, `Exogenous drivers`, and `Trend & AR(1) state`.

---

## 5. Maritime Domain & Decision Layer (`apps/voyage/` & `apps/strategy/`)

### 5.1 East Coast Port Draft Matrix (Stored in SQLite, Editable in `/admin/`)
| Discharge Port | Draft (m) | Max Permitted Class | Cargo Cap | Operational Constraint |
|---|---:|---|---|---|
| **Gangavaram** | `18.5m` | Capesize | `180,000 mt` | Full deep-water Cape berth |
| **Dhamra** | `18.0m` | Capesize | `180,000 mt` | Full deep-draft Cape berth |
| **Paradip** | `12.5m` | Capesize (partial) | `135,000 mt` | Light-loaded Capesize or Panamax |
| **Visakhapatnam** | `13.0m` | Panamax / Kamsarmax | `82,000 mt` | Capesize blocked in inner coal terminal |
| **Haldia** | `8.2m` | Supramax (lightered) | `42,000 mt` | Capesize & Panamax blocked; Supramax incurs `+$3.50/mt` Sagar lightering; Handysize direct |

Draft constraints are enforced both **client-side** (disabled `<option>` tags with explanatory tooltips in `/voyage/`) and **server-side** (`VoyageCalculatorForm.clean()` and `validate_port_vessel_compatibility()` in `calc.py`).

### 5.2 Voyage & Landed-Cost Formulas (`apps/voyage/calc.py`)
1. **Vessel Daily Hire (TCE):** $\text{TCE} = \text{BDI} \times \text{tce\_ratio\_to\_bdi}$ (`Cape 10.2`, `Panamax 7.0`, `Supramax 6.1`, `Handy 5.2`; overridable).
2. **Bunker Proxy (VLSFO):** $\text{VLSFO USD/mt} = \text{Brent USD/bbl} \times 7.25$ (calibrated to 2026 observed bunker `$611–684/t` at Brent `$84–94/bbl`; overridable).
3. **Voyage Days:** $\text{Sea Days} = \frac{\text{Distance (nm)}}{\text{Speed (kn)} \times 24} \times \text{Positioning Factor}$, $\text{Voyage Days} = \text{Sea Days} + \text{Port Days}$.
4. **Sea Freight (USD/t):**
   $$\text{Freight} = \frac{\text{TCE} \times \text{Voyage Days} + (\text{Sea Days} \cdot c_{\text{sea}} + \text{Port Days} \cdot c_{\text{port}}) \cdot \text{VLSFO} + \text{Port Cost} + 0}{\text{Cargo Tonnes}}$$
5. **Weather Demurrage Risk:** Expected delay days scale by East Coast arrival month:
   - `Jan–May`: Fair weather (`1.5 days`)
   - `Jun–Sep`: SW Monsoon (`3.5 days`)
   - `Oct–Dec`: Bay of Bengal cyclone window (`4.5 days`)
   - Cost per tonne = $(\text{Delay Days} \times \text{Class Demurrage Rate}) / \text{Cargo Tonnes}$.
6. **All-In Landed Cost:**
   $$\text{Landed USD/t} = \text{FOB} + \text{Freight} + \text{Insurance (0.15\%)} + \text{Port Handling} + \text{Lightering} + \text{Demurrage Risk}$$
   $$\text{Landed INR/t} = \text{Landed USD/t} \times \text{USD/INR FX}$$

### 5.3 Charter Strategy & Procurement Timing (`apps/strategy/engine.py`)
- **Spot vs. Period/COA (`/strategy/`):** Builds a 12-month spot BDI trajectory (`1M` → `2M` → `3M` ensemble outputs smoothly mean-reverting toward `1,850` beyond 3M), compares cumulative spot freight spend (`P10`–`P90` band) against a user's fixed Period TCE quote across `3M`, `6M`, and `12M` tenors, identifies the breakeven month, and benchmarks **Supplier CFR Quote** vs **`FOB + Modeled Freight`**.
- **Procurement Timing Grid (`/procurement/`):** Evaluates 4 benchmark PSU lanes (`Hay Point -> Dhamra`, `Hampton Roads -> Gangavaram`, `Richards Bay -> Paradip`, `Muscat -> Visakhapatnam`) across the next 12 months, highlighting weather-risk surcharges (`SWM` / `CYC`) and optimal stems; clicking any cell loads the full cost breakdown via HTMX.

---

## 6. Screens & Navigation Reference

| Screen | URL | Shortcut | Primary Purpose |
|---|---|---|---|
| **Desk Overview** | `/` | `g d` | KPI strip, 2001–Present BDI chart (Linear/Log + Zoom), 1M/2M/3M Horizon table, Recommendations, LightGBM SHAP + SARIMAX/ARIMA breakdown |
| **Voyage & Landed** | `/voyage/` | `g v` | Draft-validated voyage calculator, full USD/INR Cost Waterfall, 5-port East Coast comparison, A4 print view |
| **Charter Strategy** | `/strategy/` | `g s` | Cumulative 12M Spot vs Fixed TCE chart, 3/6/12M Period matrix, CFR vs FOB benchmark |
| **Procurement Grid** | `/procurement/` | `g p` | 4 cargoes × 12 months landed-cost heatmap with HTMX inspection drawer |
| **Scenarios** | `/scenarios/` | `g c` | Shock macro/commodity drivers (`±%`, Monsoon On/Off), re-run ensemble, persist & compare up to 3 scenarios |
| **Model Validation** | `/model/` | `g m` | SQLite-backed OOS leaderboard across models & regimes (`primary_2013` / `early_2005`), residual bar plot, LightGBM split importance, Model Card |
| **Market Data** | `/data/` | `g a` | Searchable (`/` shortcut) monthly table, stale/live badges, CSV export, manual month upsert + feature recompute, background model retrain trigger |
| **Admin Config** | `/admin/` | — | Edit `Port`, `VesselClass`, `Route`, and `Assumption` tables (`admin` / `freightdesk2026`) |

Global header utilities persist via HTTP cookies: **`1M / 3M`** horizon selector, **`USD / INR`** site-wide currency toggle (including Indian comma formatting `₹1,23,45,678` & `₹ Cr` ECharts scaling), and **`Light / Dark`** theme.

---

## 7. Operational Commands

```powershell
# Initial full setup (install, migrate, fixtures, CSV import, backtest, train, collectstatic)
make setup

# Start local development server
make run

# Run full pytest suite (leakage, voyage hand-calculation math, draft locks, all views & INR toggle)
.\.venv\Scripts\python.exe -m pytest -v

# Recompute walk-forward OOS history or retrain persisted joblib bundles manually
.\.venv\Scripts\python.exe manage.py backtest
.\.venv\Scripts\python.exe manage.py train

# Deployment security check (only 4 HTTPS-related warnings remain when DJANGO_DEBUG=false)
$env:DJANGO_DEBUG="false"; .\.venv\Scripts\python.exe manage.py check --deploy
```

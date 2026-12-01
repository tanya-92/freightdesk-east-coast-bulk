# FreightDesk — East Coast Bulk

Decision-support web application for Indian steel PSU dry-bulk chartering and raw-material procurement desks importing coking coal, thermal coal, and limestone to East Coast India ports (Paradip, Visakhapatnam, Gangavaram, Dhamra, Haldia).

---

## Quickstart (Offline Ready)

```powershell
make setup
make run
```

Or run step-by-step on Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py loaddata vessels ports routes assumptions
.\.venv\Scripts\python.exe manage.py import_dataset
.\.venv\Scripts\python.exe manage.py backtest
.\.venv\Scripts\python.exe manage.py train
.\.venv\Scripts\python.exe manage.py collectstatic --noinput
.\.venv\Scripts\python.exe manage.py runserver
```

Environment variables for production deployment:
- `DJANGO_SECRET_KEY`: cryptographically random secret string
- `DJANGO_DEBUG`: `false` in production
- `DJANGO_ALLOWED_HOSTS`: comma-separated hostnames (e.g. `127.0.0.1,localhost`)

---

## Screens & Keyboard Shortcuts

| Route | Screen | Shortcut |
|---|---|---|
| `/` | Desk Overview (BDI history, 1M/3M ensemble fan, recommendations, SHAP) | `g d` |
| `/voyage/` | Voyage Freight & Landed Cost Calculator (`USD/t` & `INR/t`, 5-port comparison) | `g v` |
| `/strategy/` | Charter Strategy (Spot vs 3/6/12M Period/COA, CFR vs FOB tender benchmark) | `g s` |
| `/procurement/` | 12-Month Procurement Timing Grid (Monsoon & Cyclone demurrage risk) | `g p` |
| `/scenarios/` | Macro Driver Shock Simulator, Persistence & Side-by-Side Comparison | `g c` |
| `/model/` | Walk-Forward Validation Leaderboard, Regimes, Residuals & Model Card | `g m` |
| `/data/` | Monthly Market Data, Missingness Flags, CSV Export & Model Retrain | `g a` |

Global utilities in the top bar: `1M / 3M` horizon switch, `USD / INR` currency toggle, `Light / Dark` cookie-persisted theme, and A4 Print formatting on `/` and `/voyage/`.

---

## Key EDA Findings (`notebooks/01_eda.ipynb`)

1. **Stationarity & Log Transform**: Raw BDI (`317 -> 11,440`) fails ADF stationarity (`stat = -2.6997, p = 0.07409`), whereas `log_bdi` rejects the unit root (`stat = -3.3639, p = 0.01225`) and `target_log_ret_next1` is strongly stationary (`stat = -8.7237, p < 0.0001`).
2. **Macro & Mean-Reversion Drivers**: Next-month log returns correlate strongest with `brent_usd_bbl_chg1` (`+0.2468`), `usd_inr_chg1` (`-0.1928`), `log_bdi` (`-0.1885` at 1M, `-0.3203` at 3M), and `iron_ore_usd_mt_chg1` (`+0.1291` at 1M, `+0.1446` at 3M).
3. **Seasonality & Monsoon/Cyclone Cycle**: Freight returns show sharp winter softening entering Nov (`-13.0%`) and Dec (`-26.2%` mean next-month log return), followed by Q1 restocking rebounds (`Jan +14.3%`, `Feb +8.6%`) and pre-winter restocking (`Aug +9.0%`).
4. **Regime Volatility**: One-month log-return volatility surged 3x from `0.149` (`2001-08 Boom`) to `0.454` (`2008-09 Crash`) and `0.359` (`2020-22 COVID/Ukraine`).
5. **Live Inference Row**: `2026-10` contains missing current-month values in coal, iron ore, wheat, maize, and EU natural gas (`target_bdi_next1` NaN for last 1 row; `target_bdi_next3` NaN for last 3 rows). It is retained in live inference via explicit carry-forward imputation and surfaced in the UI.

---

## Walk-Forward Validation Results (`notebooks/02_backtest_report.ipynb`)

Expanding window starting `2012-12` (`primary_2013`), step `1` month, refit every `12` months, strict `target_month <= cutoff_month` zero-leakage guard:

| Horizon | Model | n | MAPE (%) | RMSE (pts) | Dir Acc (%) | 80% Cov (%) | Beats Naive |
|---|---|---|---|---|---|---|---|
| `t+1M` | **Ensemble** | 166 | **20.34%** | **402.8** | **65.7%** | **79.5%** | **Yes** |
| `t+1M` | SARIMAX | 166 | 20.22% | 403.5 | 63.9% | — | Yes |
| `t+1M` | LightGBM | 166 | 20.99% | 419.2 | 54.2% | 76.5% | Yes |
| `t+1M` | Naive | 166 | 21.31% | 424.8 | 0.0% | — | Baseline |
| `t+3M` | **Ensemble** | 164 | **34.94%** | **582.0** | **62.2%** | **75.6%** | **Yes** |
| `t+3M` | LightGBM | 164 | 34.15% | 578.3 | 58.5% | 75.0% | Yes |
| `t+3M` | Naive | 164 | 36.14% | 636.0 | 0.0% | — | Baseline |

Empirical 80% conformal coverage is `79.5%` (1M) and `75.6%` (3M), outperforming LightGBM Quantile (`70.5%` 1M, `77.4%` 3M) on average calibration. On the supplementary `early_2005` pass covering all 5 historical regimes (`2001-08 Boom`, `2008-09 Crash`, `2010-19 Post-GFC`, `2020-22 COVID/Ukraine`, `2023+ Current`), the Ensemble beats Naive overall (`20.73%` vs `21.50%` at 1M; `42.56%` vs `43.07%` at 3M), winning 4/5 regimes at 1M and 3/5 at 3M.

---

## Domain Layer Calibration (`apps/voyage/calc.py`)

- **East Coast India Draft Limits**: Gangavaram (`18.5m`, Capesize), Dhamra (`18.0m`, Capesize), Paradip (`12.5m`, partial Capesize <= `135,000 mt`), Visakhapatnam (`13.0m`, Panamax/Kamsarmax inner coal berth), Haldia (`8.2m`, Supramax Sagar-lightered or Handysize direct; Capesize & Panamax rejected in forms and UI).
- **Formulas**:
  - `TCE (USD/day) = BDI * tce_ratio_to_bdi` (Cape `10.2`, Panamax `7.0`, Supramax `6.1`, Handy `5.2`)
  - `VLSFO (USD/mt) = Brent (USD/bbl) * 7.25`
  - `Freight (USD/mt) = (TCE * voyage_days + bunker_cost + port_costs + canal_0) / cargo_tonnes`
  - `Landed (USD/mt) = FOB + Freight + Insurance (0.15%) + Port Handling + Lightering + Demurrage Risk` (monsoon Jun–Sep `3.5d`, cyclone Oct–Dec `4.5d`, fair weather `1.5d`).

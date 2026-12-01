"""Leakage-free feature engineering and verification for BDI forecasting."""
from __future__ import annotations

import numpy as np
import pandas as pd

RAW_DRIVERS = [
    "brent_usd_bbl",
    "usd_inr",
    "coal_aus_usd_mt",
    "iron_ore_usd_mt",
    "wheat_usd_mt",
    "maize_usd_mt",
    "natgas_eu_usd_mmbtu",
]

DRIVER_LABELS = {
    "brent_usd_bbl": "Brent crude",
    "usd_inr": "USD/INR FX",
    "coal_aus_usd_mt": "Australian coal",
    "iron_ore_usd_mt": "Iron ore",
    "wheat_usd_mt": "Wheat",
    "maize_usd_mt": "Maize",
    "natgas_eu_usd_mmbtu": "EU natural gas",
}

MODEL_FEATURES = [
    "log_bdi",
    "bdi_mom1",
    "bdi_vol6",
    "bdi_ratio_ma3",
    "bdi_ratio_ma6",
    "brent_usd_bbl_chg1",
    "usd_inr_chg1",
    "coal_aus_usd_mt_chg1",
    "iron_ore_usd_mt_chg1",
    "wheat_usd_mt_chg1",
    "maize_usd_mt_chg1",
    "natgas_eu_usd_mmbtu_chg1",
    "brent_usd_bbl",
    "usd_inr",
    "coal_aus_usd_mt",
    "iron_ore_usd_mt",
    "month_sin",
    "month_cos",
    "monsoon",
]

EXOG_STATIONARY_COLS = [
    "bdi_mom1",
    "brent_usd_bbl_chg1",
    "usd_inr_chg1",
    "coal_aus_usd_mt_chg1",
    "iron_ore_usd_mt_chg1",
    "monsoon",
    "month_sin",
    "month_cos",
]

FEATURE_HUMAN_LABELS = {
    "log_bdi": "BDI level (log)",
    "bdi_mom1": "BDI 1M momentum",
    "bdi_vol6": "BDI 6M volatility",
    "bdi_ratio_ma3": "BDI vs 3M avg",
    "bdi_ratio_ma6": "BDI vs 6M avg",
    "brent_usd_bbl_chg1": "Brent crude m/m",
    "usd_inr_chg1": "USD/INR m/m",
    "coal_aus_usd_mt_chg1": "Coking coal proxy m/m",
    "iron_ore_usd_mt_chg1": "Iron ore price m/m",
    "wheat_usd_mt_chg1": "Wheat price m/m",
    "maize_usd_mt_chg1": "Maize price m/m",
    "natgas_eu_usd_mmbtu_chg1": "EU natural gas m/m",
    "brent_usd_bbl": "Brent crude level",
    "usd_inr": "USD/INR level",
    "coal_aus_usd_mt": "Australian coal level",
    "iron_ore_usd_mt": "Iron ore level",
    "month_sin": "Calendar cycle (sin)",
    "month_cos": "Calendar cycle (cos)",
    "monsoon": "Monsoon window (Jun-Sep)",
}


def assign_regime(month_ts) -> str:
    ym = pd.Timestamp(month_ts).strftime("%Y-%m")
    if ym <= "2008-05":
        return "2001-08 Boom"
    if ym <= "2009-12":
        return "2008-09 Crash"
    if ym <= "2019-12":
        return "2010-19 Post-GFC"
    if ym <= "2022-12":
        return "2020-22 COVID/Ukraine"
    return "2023+ Current"


def recompute_backward_features(df: pd.DataFrame, verify_against_csv: bool = False) -> pd.DataFrame:
    """Recompute backward-looking features strictly from raw series at or before month t."""
    out = df.sort_values("month").reset_index(drop=True).copy()
    out["month"] = pd.to_datetime(out["month"])

    recomputed = pd.DataFrame(index=out.index)
    recomputed["log_bdi"] = np.log(out["bdi"])

    for k in (1, 2, 3, 6, 12):
        recomputed[f"bdi_lag{k}"] = out["bdi"].shift(k)

    recomputed["bdi_ma3"] = out["bdi"].rolling(3, min_periods=3).mean()
    recomputed["bdi_ma6"] = out["bdi"].rolling(6, min_periods=6).mean()
    recomputed["bdi_mom1"] = out["bdi"].pct_change(1)
    recomputed["bdi_vol6"] = recomputed["bdi_mom1"].rolling(6, min_periods=6).std(ddof=1)

    for col in RAW_DRIVERS:
        lag1 = out[col].shift(1)
        recomputed[f"{col}_lag1"] = lag1
        recomputed[f"{col}_chg1"] = (out[col] - lag1) / lag1

    recomputed["month_num"] = out["month"].dt.month
    recomputed["quarter"] = out["month"].dt.quarter
    recomputed["month_sin"] = np.sin(2 * np.pi * recomputed["month_num"] / 12.0)
    recomputed["month_cos"] = np.cos(2 * np.pi * recomputed["month_num"] / 12.0)
    recomputed["monsoon"] = recomputed["month_num"].isin([6, 7, 8, 9]).astype(int)

    if verify_against_csv:
        assert np.allclose(out["log_bdi"], recomputed["log_bdi"], rtol=1e-7, atol=1e-9), "log_bdi mismatch"
        assert np.allclose(out["bdi_ma3"].iloc[2:], recomputed["bdi_ma3"].iloc[2:], rtol=1e-7, atol=1e-9), "bdi_ma3 mismatch"
        assert np.allclose(out["bdi_ma6"].iloc[5:], recomputed["bdi_ma6"].iloc[5:], rtol=1e-7, atol=1e-9), "bdi_ma6 mismatch"
        assert np.allclose(out["bdi_mom1"].iloc[1:], recomputed["bdi_mom1"].iloc[1:], rtol=1e-7, atol=1e-9), "bdi_mom1 mismatch"
        assert np.allclose(out["bdi_vol6"].iloc[6:], recomputed["bdi_vol6"].iloc[6:], rtol=1e-7, atol=1e-9), "bdi_vol6 mismatch"
        assert np.array_equal(out["monsoon"].to_numpy(), recomputed["monsoon"].to_numpy()), "monsoon mismatch"
        assert np.allclose(out["month_sin"], recomputed["month_sin"], rtol=1e-7, atol=1e-9), "month_sin mismatch"
        assert np.allclose(out["month_cos"], recomputed["month_cos"], rtol=1e-7, atol=1e-9), "month_cos mismatch"

        for k in (1, 2, 3, 6, 12):
            assert np.allclose(
                out[f"bdi_lag{k}"].iloc[k:],
                recomputed[f"bdi_lag{k}"].iloc[k:],
                rtol=1e-7,
                atol=1e-9,
            ), f"bdi_lag{k} mismatch"

        for col in RAW_DRIVERS:
            chg_col = f"{col}_chg1"
            valid = out[chg_col].notna() & recomputed[chg_col].notna()
            assert np.allclose(
                out.loc[valid, chg_col],
                recomputed.loc[valid, chg_col],
                rtol=1e-7,
                atol=1e-9,
            ), f"{chg_col} mismatch"

    # Overwrite backward features from recomputed series where available, preserving initial pre-2001 lags
    for col in recomputed.columns:
        if col in out.columns:
            out[col] = recomputed[col].combine_first(out[col])
        else:
            out[col] = recomputed[col]

    out["bdi_ratio_ma3"] = out["bdi"] / out["bdi_ma3"]
    out["bdi_ratio_ma6"] = out["bdi"] / out["bdi_ma6"]
    out["target_log_ret_next1"] = np.log(out["target_bdi_next1"]) - out["log_bdi"]
    out["target_log_ret_next3"] = np.log(out["target_bdi_next3"]) - out["log_bdi"]
    out["target_month_next1"] = out["month"] + pd.DateOffset(months=1)
    out["target_month_next3"] = out["month"] + pd.DateOffset(months=3)
    out["regime"] = out["month"].apply(assign_regime)
    return out


def get_raw_driver_last_dates(df: pd.DataFrame) -> dict[str, dict]:
    """Return last non-null month and staleness flag relative to the latest observation."""
    work = df.sort_values("month").reset_index(drop=True)
    if work.empty:
        return {}
    latest_ts = pd.Timestamp(work["month"].iloc[-1])
    info: dict[str, dict] = {}
    for col in ["bdi"] + RAW_DRIVERS:
        valid_months = work.loc[work[col].notna(), "month"]
        if valid_months.empty:
            continue
        last_ts = pd.Timestamp(valid_months.max())
        info[col] = {
            "last_month": last_ts.strftime("%b %Y"),
            "is_stale": last_ts < latest_ts,
            "label": DRIVER_LABELS.get(col, col.upper()),
        }
    return info


def prepare_live_feature_frame(
    df: pd.DataFrame,
    shocks: dict | None = None,
) -> tuple[pd.DataFrame, list[str]]:
    """
    Prepare inference-ready DataFrame retaining the latest row (e.g. 2026-10)
    with explicit carried-forward imputation for missing current-month drivers,
    then optionally apply driver shocks strictly to the final row.
    """
    work = df.sort_values("month").reset_index(drop=True).copy()
    last_idx = len(work) - 1
    notices: list[str] = []

    if last_idx >= 1:
        latest_month_str = pd.Timestamp(work.loc[last_idx, "month"]).strftime("%b %Y")
        prev_month_str = pd.Timestamp(work.loc[last_idx - 1, "month"]).strftime("%b %Y")
        missing_names = []
        for col in RAW_DRIVERS:
            if pd.isna(work.loc[last_idx, col]):
                prior_val = work.loc[last_idx - 1, col]
                if pd.notna(prior_val):
                    work.loc[last_idx, col] = float(prior_val)
                    missing_names.append(DRIVER_LABELS.get(col, col))
        if missing_names:
            notices.append(
                f"{', '.join(missing_names)} missing for {latest_month_str}; "
                f"carrying forward {prev_month_str} level (0.0% m/m)."
            )

    if shocks and last_idx >= 0:
        pct_map = {
            "brent_pct": "brent_usd_bbl",
            "usd_inr_pct": "usd_inr",
            "coal_pct": "coal_aus_usd_mt",
            "iron_ore_pct": "iron_ore_usd_mt",
            "wheat_pct": "wheat_usd_mt",
            "maize_pct": "maize_usd_mt",
            "natgas_pct": "natgas_eu_usd_mmbtu",
        }
        for key, col in pct_map.items():
            pct = float(shocks.get(key) or 0.0)
            if pct != 0.0 and pd.notna(work.loc[last_idx, col]):
                work.loc[last_idx, col] = float(work.loc[last_idx, col]) * (1.0 + pct / 100.0)

    featured = recompute_backward_features(work, verify_against_csv=False)

    if shocks and last_idx >= 0:
        monsoon_override = shocks.get("monsoon", "auto")
        if monsoon_override == "on":
            featured.loc[last_idx, "monsoon"] = 1
        elif monsoon_override == "off":
            featured.loc[last_idx, "monsoon"] = 0

    return featured, notices

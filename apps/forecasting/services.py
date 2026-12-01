"""Forecast inference, scenario simulation, and SHAP explanation services."""
from __future__ import annotations

import os
import tempfile
from functools import lru_cache
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", tempfile.gettempdir())

import joblib
import numpy as np
import pandas as pd
from django.conf import settings

from apps.forecasting.ml.backtest import predict_single_step
from apps.forecasting.ml.conformal import apply_conformal_band
from apps.forecasting.ml.explain import compute_shap_drivers, fmt_signed_pts
from apps.forecasting.ml.features import get_raw_driver_last_dates, prepare_live_feature_frame
from apps.forecasting.models import ForecastRun, TrainedModel
from apps.market.models import MonthlyObservation


def _decompose_sarimax_move(fold, row_df: pd.DataFrame, base_bdi: float, pred_sarimax: float) -> list[dict]:
    """Decompose SARIMAX log-return move into Trend/AR, BDI Mean-Reversion, Seasonal, and Exogenous drivers."""
    delta_total = float(pred_sarimax - base_bdi)
    if fold.sarimax_res is None:
        return [{"component": "Fallback persistence", "points": 0, "points_text": fmt_signed_pts(0)}]

    params = dict(zip(fold.sarimax_res.param_names, fold.sarimax_res.params))
    x_sx = row_df[fold.sarimax_cols].fillna(fold.sarimax_mean).fillna(0.0)
    x_sx_z = ((x_sx - fold.sarimax_mean) / fold.sarimax_std).fillna(0.0).iloc[0]

    # Map sarimax_cols indices x1..xk cleanly
    ret_map = {}
    for idx, col in enumerate(fold.sarimax_cols, start=1):
        ret_map[col] = float(params.get(f"x{idx}", 0.0)) * float(x_sx_z[col])

    ret_intercept = float(params.get("intercept", 0.0))
    ret_mean_rev = ret_map.get("log_bdi", 0.0)
    ret_seasonal = ret_map.get("monsoon", 0.0) + ret_map.get("month_cos", 0.0)
    ret_exog = ret_map.get("iron_ore_usd_mt_chg1", 0.0) + ret_map.get("coal_aus_usd_mt_chg1", 0.0)
    total_log_ret = float(np.log(max(pred_sarimax, 1.0) / max(base_bdi, 1.0)))
    ret_ar_state = total_log_ret - (ret_intercept + ret_mean_rev + ret_seasonal + ret_exog)

    raw_items = [
        ("BDI mean-reversion (log_bdi)", ret_mean_rev),
        ("Seasonal cycle (month_cos + monsoon)", ret_seasonal),
        ("Exogenous drivers (iron ore + coal)", ret_exog),
        ("Trend & AR(1) state", ret_intercept + ret_ar_state),
    ]
    raw_sum = sum(v for _, v in raw_items)
    scale = (delta_total / raw_sum) if abs(raw_sum) > 1e-9 else 0.0

    # Integer points that sum exactly to round(delta_total)
    target_int = int(round(delta_total))
    exact_pts = [v * scale for _, v in raw_items]
    int_pts = [int(round(p)) for p in exact_pts]
    diff = target_int - sum(int_pts)
    if diff != 0:
        max_i = max(range(len(exact_pts)), key=lambda k: abs(exact_pts[k]))
        int_pts[max_i] += diff

    return [
        {"component": name, "points": pts, "points_text": fmt_signed_pts(pts, 0)}
        for (name, _), pts in zip(raw_items, int_pts)
    ]


def _decompose_arima_move(fold, base_bdi: float, pred_arima: float) -> list[dict]:
    """Decompose ARIMA log_bdi forecast move into mean-reversion & AR/MA persistence."""
    target_int = int(round(pred_arima - base_bdi))
    return [
        {
            "component": "Log-BDI AR/MA mean reversion",
            "points": target_int,
            "points_text": fmt_signed_pts(target_int, 0),
        }
    ]


def _load_bundle_for_horizon(horizon: int) -> dict | None:
    tm = (
        TrainedModel.objects.filter(is_active=True, model_type="ensemble", horizon=horizon)
        .order_by("-trained_at")
        .first()
    )
    if tm and tm.artifact_path and Path(tm.artifact_path).exists():
        return joblib.load(tm.artifact_path)
    fallback = Path(settings.MODELS_DIR) / f"freightdesk_h{horizon}.joblib"
    if fallback.exists():
        return joblib.load(fallback)
    return None


def _get_observations_df() -> pd.DataFrame:
    qs = MonthlyObservation.objects.order_by("month").values(
        "month",
        "bdi",
        "brent_usd_bbl",
        "usd_inr",
        "coal_aus_usd_mt",
        "iron_ore_usd_mt",
        "wheat_usd_mt",
        "maize_usd_mt",
        "natgas_eu_usd_mmbtu",
        "is_filled",
        "log_bdi",
        "bdi_lag1",
        "bdi_lag2",
        "bdi_lag3",
        "bdi_lag6",
        "bdi_lag12",
        "bdi_ma3",
        "bdi_ma6",
        "bdi_mom1",
        "bdi_vol6",
        "target_bdi_next1",
        "target_bdi_next3",
    )
    df = pd.DataFrame(list(qs))
    if not df.empty:
        df["month"] = pd.to_datetime(df["month"])
    return df


def run_live_forecast(horizon: int = 1, shocks: dict | None = None, log_run: bool = False) -> dict:
    """
    Evaluate 1M or 3M forecast from the latest MonthlyObservation row,
    optionally applying macro driver shocks, returning P10/P50/P90 + top 5 SHAP drivers.
    """
    df = _get_observations_df()
    if df.empty:
        from datetime import date
        return {
            "available": False,
            "error": "No dataset observations loaded.",
            "reference_month": date.today(),
            "base_bdi": 0.0,
            "p10": 0.0,
            "p50": 0.0,
            "p90": 0.0,
            "delta_pts": 0.0,
            "delta_pct": 0.0,
            "shap_drivers": [],
            "notices": ["No dataset observations loaded."],
            "models": {},
            "metrics": {},
        }

    bundle = _load_bundle_for_horizon(horizon)
    raw_last_dates = get_raw_driver_last_dates(df)
    featured, notices = prepare_live_feature_frame(df, shocks=shocks)
    last_idx = len(featured) - 1
    row = featured.iloc[last_idx]
    base_bdi = float(row["bdi"])
    ref_month = pd.Timestamp(row["month"]).date()

    if not bundle:
        return {
            "available": False,
            "reference_month": ref_month,
            "base_bdi": base_bdi,
            "baseline_bdi": base_bdi,
            "p10": base_bdi * 0.8,
            "p50": base_bdi,
            "p90": base_bdi * 1.2,
            "delta_pts": 0.0,
            "delta_pct": 0.0,
            "shap_drivers": [],
            "stale_drivers": [],
            "secondary_decomp": [],
            "contribution_line": "",
            "notices": notices + ["Trained model artifact missing. Run `manage.py train`."],
            "models": {},
        }

    fold = bundle["fold"]
    weights = bundle["ensemble_weights"]
    q_low = float(bundle["conformal_q_low"])
    q_high = float(bundle["conformal_q_high"])
    interval_method = bundle.get("interval_method", "conformal")

    preds = predict_single_step(
        df_featured=featured,
        row_idx=last_idx,
        fold=fold,
        horizon=horizon,
        trailing_conformal=(q_low, q_high),
        ensemble_weights=weights,
    )

    ens_pred = preds["Ensemble"]["pred"]
    if interval_method == "quantile":
        q_res = preds["LightGBMQuantile"]
        ratio_low = q_res["p10"] / max(q_res["pred"], 1.0)
        ratio_high = q_res["p90"] / max(q_res["pred"], 1.0)
        p50 = float(ens_pred)
        p10 = float(min(p50, max(1.0, p50 * ratio_low)))
        p90 = float(max(p50, p50 * ratio_high))
    else:
        p10, p50, p90 = apply_conformal_band(ens_pred, q_low, q_high)

    x_lgb = featured.iloc[[last_idx]][fold.feature_cols].fillna(0.0)
    shap_drivers, lgbm_baseline_bdi = compute_shap_drivers(
        lgbm_model=fold.lgbm_point,
        x_row=x_lgb,
        base_bdi=base_bdi,
        pred_bdi=preds["LightGBM"]["pred"],
        top_k=5,
        ref_month_label=ref_month.strftime("%b"),
        raw_last_dates=raw_last_dates,
    )

    stale_drivers = [
        f"{d['label']} (last: {d['last_month']})"
        for d in shap_drivers
        if d.get("is_stale") and d.get("last_month")
    ]

    lgbm_delta = round(float(preds["LightGBM"]["pred"]) - base_bdi, 1)
    component_deltas = []
    contrib_parts = []
    for m_name, w in weights.items():
        if m_name in preds:
            d_raw = float(preds[m_name]["pred"]) - base_bdi
            w_contrib = float(w) * d_raw
            component_deltas.append({
                "model": m_name,
                "weight_dec": round(float(w), 2),
                "weight_pct": int(round(float(w) * 100.0)),
                "delta_pts": int(round(d_raw)),
                "delta_text": fmt_signed_pts(d_raw, 0),
                "weighted_text": fmt_signed_pts(w_contrib, 1),
            })
            contrib_parts.append(f"{m_name} {float(w):.2f} x {fmt_signed_pts(d_raw, 0)} = {fmt_signed_pts(w_contrib, 1)}")

    delta_pts = p50 - base_bdi
    contribution_line = " | ".join(contrib_parts) + f" | Ensemble = {fmt_signed_pts(delta_pts, 0)}"

    # Decompose secondary partner model (SARIMAX on 1M, ARIMA on 3M)
    secondary_model = next((m for m in weights if m != "LightGBM"), None)
    secondary_decomp = []
    if secondary_model == "SARIMAX":
        secondary_decomp = _decompose_sarimax_move(fold, featured.iloc[[last_idx]], base_bdi, preds["SARIMAX"]["pred"])
    elif secondary_model == "ARIMA":
        secondary_decomp = _decompose_arima_move(fold, base_bdi, preds["ARIMA"]["pred"])

    delta_pct = (delta_pts / base_bdi) * 100.0 if base_bdi else 0.0
    implied_log_ret = float(np.log(max(p50, 1.0) / max(base_bdi, 1.0)))

    if log_run:
        ForecastRun.objects.create(
            reference_month=ref_month,
            horizon=horizon,
            model_name=f"Ensemble (t+{horizon}M)",
            base_bdi=base_bdi,
            p10=p10,
            p50=p50,
            p90=p90,
            implied_log_ret=implied_log_ret,
            shap_drivers_json=shap_drivers,
            imputation_notes_json=notices,
            is_shocked=bool(shocks),
        )

    return {
        "available": True,
        "reference_month": ref_month,
        "base_bdi": round(base_bdi, 1),
        "baseline_bdi": lgbm_baseline_bdi,
        "horizon": horizon,
        "p10": round(p10, 1),
        "p50": round(p50, 1),
        "p90": round(p90, 1),
        "delta_pts": round(delta_pts, 1),
        "delta_text": fmt_signed_pts(delta_pts, 0),
        "delta_pct": round(delta_pct, 2),
        "lgbm_pred": round(float(preds["LightGBM"]["pred"]), 1),
        "lgbm_delta_text": fmt_signed_pts(lgbm_delta, 0),
        "lgbm_weight_pct": next((c["weight_pct"] for c in component_deltas if c["model"] == "LightGBM"), 50),
        "secondary_model": secondary_model,
        "secondary_weight_pct": next((c["weight_pct"] for c in component_deltas if c["model"] == secondary_model), 50),
        "secondary_delta_text": fmt_signed_pts(float(preds[secondary_model]["pred"]) - base_bdi, 0) if secondary_model else "",
        "secondary_decomp": secondary_decomp,
        "contribution_line": contribution_line,
        "stale_drivers": stale_drivers,
        "implied_log_ret": round(implied_log_ret, 4),
        "interval_method": interval_method,
        "ensemble_weights": weights,
        "component_deltas": component_deltas,
        "shap_drivers": shap_drivers,
        "notices": notices,
        "models": {k: {mk: (round(mv, 1) if mv is not None else None) for mk, mv in v.items()} for k, v in preds.items()},
        "metrics": bundle.get("metrics", {}),
        "inputs_used": {
            "bdi": round(float(row["bdi"]), 1),
            "brent_usd_bbl": round(float(row["brent_usd_bbl"]), 2),
            "usd_inr": round(float(row["usd_inr"]), 2),
            "coal_aus_usd_mt": round(float(row["coal_aus_usd_mt"]), 2),
            "iron_ore_usd_mt": round(float(row["iron_ore_usd_mt"]), 2),
            "monsoon": int(row["monsoon"]),
        },
    }

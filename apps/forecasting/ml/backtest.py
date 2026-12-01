"""Strict walk-forward validation engine for 1M and 3M BDI horizons."""
from __future__ import annotations

from dataclasses import dataclass
import warnings

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor, early_stopping
from statsmodels.tsa.arima.model import ARIMA
from statsmodels.tsa.statespace.sarimax import SARIMAX

from .conformal import apply_conformal_band, compute_conformal_log_bounds
from .ensemble import compute_inverse_mape_weights, weighted_forecast
from .features import EXOG_STATIONARY_COLS, MODEL_FEATURES, assign_regime, recompute_backward_features


MODEL_NAMES = [
    "Naive",
    "SeasonalNaive",
    "ARIMA",
    "SARIMAX",
    "LightGBM",
    "LightGBMQuantile",
    "Ensemble",
]


@dataclass
class FoldModels:
    arima_res: object | None
    sarimax_res: object | None
    sarimax_mean: pd.Series | None
    sarimax_std: pd.Series | None
    sarimax_cols: list[str]
    lgbm_point: LGBMRegressor | None
    lgbm_q10: LGBMRegressor | None
    lgbm_q50: LGBMRegressor | None
    lgbm_q90: LGBMRegressor | None
    feature_cols: list[str]
    cutoff_month: pd.Timestamp


def _fit_arima_safe(log_bdi_series: pd.Series):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for order, trend in [((1, 0, 1), "c"), ((1, 1, 0), "n"), ((1, 0, 0), "c")]:
            try:
                res = ARIMA(log_bdi_series.to_numpy(dtype=float), order=order, trend=trend).fit()
                if np.isfinite(res.aic):
                    return res
            except Exception:
                continue
    return None


def _fit_sarimax_safe(
    target_log_ret: pd.Series,
    exog_df: pd.DataFrame,
):
    cols = list(exog_df.columns)
    means = exog_df.mean().fillna(0.0)
    stds = exog_df.std().replace(0.0, 1.0).fillna(1.0)
    exog_z = ((exog_df - means) / stds).fillna(0.0)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for order in [(1, 0, 0), (0, 0, 1), (0, 0, 0)]:
            try:
                res = SARIMAX(
                    target_log_ret.to_numpy(dtype=float),
                    exog=exog_z.to_numpy(dtype=float),
                    order=order,
                    trend="c",
                    enforce_stationarity=False,
                    enforce_invertibility=False,
                ).fit(disp=False, maxiter=150)
                if np.isfinite(res.aic):
                    return res, means, stds, cols
            except Exception:
                continue
    return None, means, stds, cols


def fit_fold_models(
    df_featured: pd.DataFrame,
    cutoff_month: pd.Timestamp,
    horizon: int,
) -> FoldModels:
    """
    Fit ARIMA, SARIMAX, LightGBM (point) and LightGBM Quantile (0.1/0.5/0.9)
    strictly on data observable on or before cutoff_month.
    Critical multi-horizon leakage guard: training rows must satisfy
    target_month <= cutoff_month.
    """
    target_col = f"target_log_ret_next{horizon}"
    target_bdi_col = f"target_bdi_next{horizon}"
    target_month_col = f"target_month_next{horizon}"

    # 1) ARIMA observes log_bdi up to cutoff_month
    obs_up_to_cutoff = df_featured[df_featured["month"] <= cutoff_month].copy()
    arima_res = _fit_arima_safe(obs_up_to_cutoff["log_bdi"])

    # 2) Supervised models only use rows whose target is resolved at cutoff_month
    train_df = df_featured[
        (df_featured["month"] <= cutoff_month)
        & (df_featured[target_month_col] <= cutoff_month)
        & df_featured[target_bdi_col].notna()
        & df_featured[target_col].notna()
        & df_featured["bdi_ma6"].notna()
    ].copy()

    # Fill rare early NaNs in driver features using only training-window medians
    feature_cols = list(MODEL_FEATURES)
    train_X = train_df[feature_cols].copy()
    train_medians = train_X.median().fillna(0.0)
    train_X = train_X.fillna(train_medians)
    train_y = train_df[target_col].astype(float)

    # SARIMAX exogenous regression with AR(1) residual structure on compact drivers
    sarimax_cols = ["log_bdi", "iron_ore_usd_mt_chg1", "coal_aus_usd_mt_chg1", "monsoon", "month_cos"]
    sarimax_X = train_df[sarimax_cols].fillna(train_df[sarimax_cols].median().fillna(0.0))
    sarimax_res, sx_mean, sx_std, sx_cols = _fit_sarimax_safe(train_y, sarimax_X)

    # Time-ordered early stopping validation tail inside the training window
    val_size = min(18, max(8, len(train_X) // 6))
    if len(train_X) > val_size + 24:
        X_tr, X_val = train_X.iloc[:-val_size], train_X.iloc[-val_size:]
        y_tr, y_val = train_y.iloc[:-val_size], train_y.iloc[-val_size:]
    else:
        X_tr, X_val = train_X, train_X
        y_tr, y_val = train_y, train_y

    if horizon == 1:
        lgbm_params = dict(
            max_depth=3,
            num_leaves=7,
            learning_rate=0.03,
            n_estimators=240,
            min_child_samples=18,
            subsample=0.85,
            colsample_bytree=0.85,
            reg_alpha=0.2,
            reg_lambda=3.0,
            monotonic_constraints=None,
            random_state=42,
            verbosity=-1,
            n_jobs=1,
        )
    else:
        lgbm_params = dict(
            max_depth=2,
            num_leaves=4,
            learning_rate=0.025,
            n_estimators=200,
            min_child_samples=24,
            subsample=0.8,
            colsample_bytree=0.8,
            reg_alpha=0.5,
            reg_lambda=8.0,
            monotonic_constraints=None,
            random_state=42,
            verbosity=-1,
            n_jobs=1,
        )

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        lgbm_point = LGBMRegressor(**lgbm_params)
        lgbm_point.fit(
            X_tr,
            y_tr,
            eval_set=[(X_val, y_val)],
            callbacks=[early_stopping(stopping_rounds=25, verbose=False)],
        )

        quantiles = {}
        for alpha_q in (0.1, 0.5, 0.9):
            q_model = LGBMRegressor(objective="quantile", alpha=alpha_q, **lgbm_params)
            q_model.fit(
                X_tr,
                y_tr,
                eval_set=[(X_val, y_val)],
                callbacks=[early_stopping(stopping_rounds=25, verbose=False)],
            )
            quantiles[alpha_q] = q_model

    return FoldModels(
        arima_res=arima_res,
        sarimax_res=sarimax_res,
        sarimax_mean=sx_mean,
        sarimax_std=sx_std,
        sarimax_cols=sx_cols,
        lgbm_point=lgbm_point,
        lgbm_q10=quantiles[0.1],
        lgbm_q50=quantiles[0.5],
        lgbm_q90=quantiles[0.9],
        feature_cols=feature_cols,
        cutoff_month=cutoff_month,
    )


def predict_single_step(
    df_featured: pd.DataFrame,
    row_idx: int,
    fold: FoldModels,
    horizon: int,
    trailing_conformal: tuple[float, float],
    ensemble_weights: dict[str, float],
) -> dict[str, dict]:
    """Produce point and interval predictions at row_idx using fixed fold models."""
    row = df_featured.iloc[row_idx]
    bdi_now = float(row["bdi"])

    # 1) Naive
    pred_naive = bdi_now

    # 2) Seasonal naive: BDI_{t + h - 12}
    lag_offset = 12 - horizon
    if row_idx - lag_offset >= 0:
        pred_snaive = float(df_featured.iloc[row_idx - lag_offset]["bdi"])
    else:
        pred_snaive = bdi_now

    # 3) ARIMA on log_bdi using history strictly up to row_idx
    pred_arima = bdi_now
    if fold.arima_res is not None:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                hist_log = df_featured.iloc[: row_idx + 1]["log_bdi"].to_numpy(dtype=float)
                applied = fold.arima_res.apply(hist_log)
                fc = applied.forecast(steps=horizon)
                pred_arima = float(np.clip(np.exp(fc[-1]), 200.0, 20000.0))
        except Exception:
            pred_arima = bdi_now

    # 4) SARIMAX predicting next-h log return directly from t-known stationary exog
    pred_sarimax = bdi_now
    if fold.sarimax_res is not None:
        try:
            x_sx = df_featured.iloc[[row_idx]][fold.sarimax_cols].fillna(fold.sarimax_mean).fillna(0.0)
            x_sx_z = ((x_sx - fold.sarimax_mean) / fold.sarimax_std).fillna(0.0)
            ret_hat = float(fold.sarimax_res.forecast(steps=1, exog=x_sx_z.to_numpy(dtype=float))[0])
            ret_hat = float(np.clip(ret_hat, -0.75, 0.75))
            pred_sarimax = float(np.clip(bdi_now * np.exp(ret_hat), 200.0, 20000.0))
        except Exception:
            pred_sarimax = bdi_now

    # 5) LightGBM point model on target_log_ret_next{h}
    x_lgb = df_featured.iloc[[row_idx]][fold.feature_cols].copy()
    x_lgb = x_lgb.fillna(0.0)
    ret_lgb = float(np.clip(fold.lgbm_point.predict(x_lgb)[0], -0.75, 0.75))
    pred_lgbm = float(np.clip(bdi_now * np.exp(ret_lgb), 200.0, 20000.0))

    # 6) LightGBM quantile model (0.1 / 0.5 / 0.9)
    q10_ret = float(np.clip(fold.lgbm_q10.predict(x_lgb)[0], -0.9, 0.9))
    q50_ret = float(np.clip(fold.lgbm_q50.predict(x_lgb)[0], -0.75, 0.75))
    q90_ret = float(np.clip(fold.lgbm_q90.predict(x_lgb)[0], -0.9, 0.9))
    b_q10 = float(bdi_now * np.exp(min(q10_ret, q50_ret)))
    b_q50 = float(bdi_now * np.exp(q50_ret))
    b_q90 = float(bdi_now * np.exp(max(q90_ret, q50_ret)))

    # 7) Ensemble (inverse trailing MAPE weighted)
    point_candidates = {
        "ARIMA": pred_arima,
        "SARIMAX": pred_sarimax,
        "LightGBM": pred_lgbm,
    }
    pred_ens = weighted_forecast(point_candidates, ensemble_weights)
    q_low, q_high = trailing_conformal
    ens_p10, ens_p50, ens_p90 = apply_conformal_band(pred_ens, q_low, q_high)
    lgb_p10, lgb_p50, lgb_p90 = apply_conformal_band(pred_lgbm, q_low, q_high)

    return {
        "Naive": {"pred": pred_naive, "p10": None, "p90": None},
        "SeasonalNaive": {"pred": pred_snaive, "p10": None, "p90": None},
        "ARIMA": {"pred": pred_arima, "p10": None, "p90": None},
        "SARIMAX": {"pred": pred_sarimax, "p10": None, "p90": None},
        "LightGBM": {"pred": lgb_p50, "p10": lgb_p10, "p90": lgb_p90},
        "LightGBMQuantile": {"pred": b_q50, "p10": b_q10, "p90": b_q90},
        "Ensemble": {"pred": ens_p50, "p10": ens_p10, "p90": ens_p90},
    }


def run_walk_forward_backtest(
    df_raw: pd.DataFrame,
    horizon: int = 1,
    first_train_end: str = "2012-12-01",
    refit_every_months: int = 12,
    schedule_name: str = "primary_2013",
) -> tuple[pd.DataFrame, dict]:
    """
    Expanding-window walk-forward backtest:
    - First fold trained on <= first_train_end (e.g. 2012-12)
    - Step 1 month forward, refit every refit_every_months (12M)
    - Strict target_month <= cutoff_month zero-leakage rule
    """
    df_feat = recompute_backward_features(df_raw, verify_against_csv=False)
    target_bdi_col = f"target_bdi_next{horizon}"
    target_month_col = f"target_month_next{horizon}"
    cutoff_start = pd.Timestamp(first_train_end)

    eval_indices = df_feat.index[
        (df_feat["month"] >= cutoff_start) & df_feat[target_bdi_col].notna()
    ].tolist()

    fold: FoldModels | None = None
    months_since_refit = refit_every_months

    trailing_errs: dict[str, list[float]] = {m: [] for m in ("ARIMA", "SARIMAX", "LightGBM")}
    ens_actuals: list[float] = []
    ens_preds: list[float] = []
    records: list[dict] = []

    for row_idx in eval_indices:
        cur_month = pd.Timestamp(df_feat.loc[row_idx, "month"])
        if fold is None or months_since_refit >= refit_every_months:
            fold = fit_fold_models(df_feat, cutoff_month=cur_month, horizon=horizon)
            months_since_refit = 0

        # Resolve only errors whose targets were strictly known ON OR BEFORE cur_month
        resolved_rows = [r for r in records if pd.Timestamp(r["target_month"]) <= cur_month]
        resolved_map: dict[str, list[float]] = {m: [] for m in ("ARIMA", "SARIMAX", "LightGBM")}
        res_actuals = []
        res_preds = []
        for r in resolved_rows:
            if r["model_name"] in resolved_map:
                resolved_map[r["model_name"]].append(r["abs_pct_error"])
            elif r["model_name"] == "Ensemble":
                res_actuals.append(r["actual_bdi"])
                res_preds.append(r["pred_bdi"])

        weights = compute_inverse_mape_weights(resolved_map, ("ARIMA", "SARIMAX", "LightGBM"), top_n=2, min_obs=6)
        q_low, q_high = compute_conformal_log_bounds(np.array(res_actuals[-60:]), np.array(res_preds[-60:]))

        preds = predict_single_step(
            df_featured=df_feat,
            row_idx=row_idx,
            fold=fold,
            horizon=horizon,
            trailing_conformal=(q_low, q_high),
            ensemble_weights=weights,
        )

        actual_bdi = float(df_feat.loc[row_idx, target_bdi_col])
        base_bdi = float(df_feat.loc[row_idx, "bdi"])
        target_month = pd.Timestamp(df_feat.loc[row_idx, target_month_col])
        regime = assign_regime(cur_month)

        for model_name, res_dict in preds.items():
            pred_val = float(res_dict["pred"])
            ape = abs(actual_bdi - pred_val) / actual_bdi * 100.0
            sq_err = (actual_bdi - pred_val) ** 2
            dir_actual = np.sign(actual_bdi - base_bdi)
            dir_pred = np.sign(pred_val - base_bdi)
            dir_ok = bool(dir_actual == dir_pred) if dir_pred != 0 else bool(dir_actual == 0)

            p10 = res_dict["p10"]
            p90 = res_dict["p90"]
            in_iv = None
            if p10 is not None and p90 is not None:
                in_iv = bool(p10 <= actual_bdi <= p90)

            records.append({
                "schedule": schedule_name,
                "horizon": horizon,
                "model_name": model_name,
                "month": cur_month,
                "target_month": target_month,
                "regime": regime,
                "actual_bdi": actual_bdi,
                "pred_bdi": pred_val,
                "p10": p10,
                "p90": p90,
                "abs_pct_error": ape,
                "sq_error": sq_err,
                "direction_correct": dir_ok,
                "in_interval": in_iv,
            })

        months_since_refit += 1

    res_df = pd.DataFrame(records)
    summary = summarize_backtest(res_df)
    return res_df, summary


def summarize_backtest(res_df: pd.DataFrame) -> dict:
    """Compute overall and per-regime MAPE, RMSE, directional accuracy, and 80% coverage."""
    overall = {}
    for model_name, grp in res_df.groupby("model_name"):
        cov = grp["in_interval"].dropna()
        overall[model_name] = {
            "n": int(len(grp)),
            "mape": round(float(grp["abs_pct_error"].mean()), 2),
            "rmse": round(float(np.sqrt(grp["sq_error"].mean())), 1),
            "dir_acc": round(float(grp["direction_correct"].mean() * 100.0), 1),
            "coverage_80": round(float(cov.mean() * 100.0), 1) if len(cov) > 0 else None,
        }

    regimes = {}
    for (regime, model_name), grp in res_df.groupby(["regime", "model_name"]):
        cov = grp["in_interval"].dropna()
        regimes.setdefault(regime, {})[model_name] = {
            "n": int(len(grp)),
            "mape": round(float(grp["abs_pct_error"].mean()), 2),
            "rmse": round(float(np.sqrt(grp["sq_error"].mean())), 1),
            "dir_acc": round(float(grp["direction_correct"].mean() * 100.0), 1),
            "coverage_80": round(float(cov.mean() * 100.0), 1) if len(cov) > 0 else None,
        }

    return {"overall": overall, "regimes": regimes}

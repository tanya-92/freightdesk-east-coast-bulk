"""Train final 1M and 3M forecasting bundles, calibrate conformal intervals, and persist artifacts."""
import json
import os
import tempfile
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", tempfile.gettempdir())

import joblib
import numpy as np
import pandas as pd
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.forecasting.ml.backtest import fit_fold_models, summarize_backtest
from apps.forecasting.ml.conformal import compute_conformal_log_bounds
from apps.forecasting.ml.ensemble import compute_inverse_mape_weights
from apps.forecasting.ml.features import recompute_backward_features
from apps.forecasting.models import BacktestResult, TrainedModel
from apps.forecasting.management.commands.backtest import _observations_dataframe


class Command(BaseCommand):
    help = "Fit production 1M & 3M models, persist joblib bundles + model_card.json, and update TrainedModel."

    def handle(self, *args, **options):
        df = _observations_dataframe()
        if df.empty:
            self.stderr.write(self.style.ERROR("No observations found."))
            return

        df_feat = recompute_backward_features(df, verify_against_csv=False)
        # Use resolved rows only up to the last row with target_bdi_next1 present for cutoff fitting
        models_dir = Path(settings.MODELS_DIR)
        models_dir.mkdir(parents=True, exist_ok=True)

        with transaction.atomic():
            TrainedModel.objects.filter(is_active=True).update(is_active=False)

            cards = {}
            for horizon in (1, 3):
                target_col = f"target_bdi_next{horizon}"
                resolved = df_feat[df_feat[target_col].notna()]
                cutoff_month = pd.Timestamp(resolved["month"].max())
                # Fitting window cutoff must allow target_month <= latest_observed_month
                latest_obs_month = pd.Timestamp(df_feat["month"].max())
                fold = fit_fold_models(df_feat, cutoff_month=latest_obs_month, horizon=horizon)

                # Inspect persisted BacktestResult (primary_2013) to calibrate ensemble & compare interval coverage
                bt_qs = BacktestResult.objects.filter(
                    schedule=BacktestResult.SCHEDULE_PRIMARY,
                    horizon=horizon,
                ).order_by("month")

                bt_df = pd.DataFrame(list(bt_qs.values(
                    "model_name", "month", "regime", "actual_bdi", "pred_bdi",
                    "abs_pct_error", "sq_error", "direction_correct", "in_interval"
                )))

                if bt_df.empty:
                    weights = {"ARIMA": 0.34, "SARIMAX": 0.33, "LightGBM": 0.33}
                    q_low, q_high = (-0.25, 0.25)
                    interval_method = "conformal"
                    metrics_summary = {}
                else:
                    trailing_errs = {
                        m: bt_df[bt_df["model_name"] == m]["abs_pct_error"].tail(60).tolist()
                        for m in ("ARIMA", "SARIMAX", "LightGBM")
                    }
                    weights = compute_inverse_mape_weights(trailing_errs, ("ARIMA", "SARIMAX", "LightGBM"))
                    ens_bt = bt_df[bt_df["model_name"] == "Ensemble"]
                    q_low, q_high = compute_conformal_log_bounds(
                        ens_bt["actual_bdi"].to_numpy(),
                        ens_bt["pred_bdi"].to_numpy(),
                        window=60,
                    )
                    summary = summarize_backtest(bt_df)
                    conf_cov = summary["overall"].get("Ensemble", {}).get("coverage_80")
                    quant_cov = summary["overall"].get("LightGBMQuantile", {}).get("coverage_80")
                    if conf_cov is not None and 75.0 <= conf_cov <= 85.0:
                        interval_method = "conformal"
                    elif quant_cov is not None and conf_cov is not None:
                        interval_method = (
                            "quantile"
                            if abs(quant_cov - 80.0) < abs(conf_cov - 80.0)
                            else "conformal"
                        )
                    else:
                        interval_method = "conformal"
                    metrics_summary = {
                        "overall": summary["overall"],
                        "regimes": summary["regimes"],
                        "ensemble_weights": {k: round(v, 4) for k, v in weights.items()},
                        "interval_method": interval_method,
                        "conformal_cov_80": conf_cov,
                        "quantile_cov_80": quant_cov,
                    }

                train_start = pd.Timestamp(resolved["month"].min()).date()
                train_end = cutoff_month.date()
                artifact_file = models_dir / f"freightdesk_h{horizon}.joblib"
                bundle = {
                    "horizon": horizon,
                    "fold": fold,
                    "ensemble_weights": weights,
                    "conformal_q_low": q_low,
                    "conformal_q_high": q_high,
                    "interval_method": interval_method,
                    "train_start": str(train_start),
                    "train_end": str(train_end),
                    "features": fold.feature_cols,
                    "metrics": metrics_summary,
                }
                joblib.dump(bundle, artifact_file)

                TrainedModel.objects.create(
                    name=f"Ensemble (t+{horizon}M)",
                    model_type="ensemble",
                    horizon=horizon,
                    artifact_path=str(artifact_file),
                    train_start=train_start,
                    train_end=train_end,
                    features_json=fold.feature_cols,
                    metrics_json=metrics_summary,
                    conformal_q_low=q_low,
                    conformal_q_high=q_high,
                    is_active=True,
                )

                # Also register component LightGBM entry for Model page transparency
                TrainedModel.objects.create(
                    name=f"LightGBM (t+{horizon}M)",
                    model_type="lightgbm",
                    horizon=horizon,
                    artifact_path=str(artifact_file),
                    train_start=train_start,
                    train_end=train_end,
                    features_json=fold.feature_cols,
                    metrics_json=metrics_summary.get("overall", {}).get("LightGBM", {}),
                    conformal_q_low=q_low,
                    conformal_q_high=q_high,
                    is_active=True,
                )

                cards[f"horizon_{horizon}m"] = {
                    "model": f"Ensemble (t+{horizon}M)",
                    "train_window": f"{train_start} -> {train_end}",
                    "features": fold.feature_cols,
                    "ensemble_weights": weights,
                    "interval_method": interval_method,
                    "conformal_log_bounds": [round(q_low, 4), round(q_high, 4)],
                    "metrics": metrics_summary.get("overall", {}),
                }

        card_path = models_dir / "model_card.json"
        card_path.write_text(json.dumps(cards, indent=2), encoding="utf-8")
        self.stdout.write(self.style.SUCCESS(f"Saved trained bundles and {card_path}"))

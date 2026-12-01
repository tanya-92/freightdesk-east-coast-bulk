"""Views for Model Validation screen querying SQLite BacktestResult & TrainedModel."""
from __future__ import annotations

import json
import numpy as np
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.forecasting.ml.features import FEATURE_HUMAN_LABELS
from apps.forecasting.models import BacktestResult, TrainedModel
from apps.forecasting.services import _load_bundle_for_horizon


@require_GET
def model_validation_view(request: HttpRequest) -> HttpResponse:
    try:
        horizon = int(request.GET.get("horizon") or request.COOKIES.get("freightdesk_horizon") or 1)
    except ValueError:
        horizon = 1
    horizon = 3 if horizon == 3 else 1

    schedule = request.GET.get("schedule", BacktestResult.SCHEDULE_PRIMARY)
    if schedule not in (BacktestResult.SCHEDULE_PRIMARY, BacktestResult.SCHEDULE_EARLY):
        schedule = BacktestResult.SCHEDULE_PRIMARY

    qs = BacktestResult.objects.filter(schedule=schedule, horizon=horizon).order_by("model_name", "month")

    # Compute overall & per-regime aggregates strictly from persisted BacktestResult rows
    overall_map: dict[str, list] = {}
    regime_map: dict[tuple[str, str], list] = {}
    ens_residuals = {"months": [], "pct_errors": []}

    for r in qs:
        overall_map.setdefault(r.model_name, []).append(r)
        regime_map.setdefault((r.regime, r.model_name), []).append(r)
        if r.model_name == "Ensemble":
            ens_residuals["months"].append(r.month.strftime("%Y-%m"))
            signed_pct = ((r.pred_bdi - r.actual_bdi) / r.actual_bdi) * 100.0
            ens_residuals["pct_errors"].append(round(signed_pct, 1))

    def _agg(items):
        if not items:
            return None
        mape = float(np.mean([x.abs_pct_error for x in items]))
        rmse = float(np.sqrt(np.mean([x.sq_error for x in items])))
        dir_acc = float(np.mean([100.0 if x.direction_correct else 0.0 for x in items]))
        covs = [100.0 if x.in_interval else 0.0 for x in items if x.in_interval is not None]
        cov80 = float(np.mean(covs)) if covs else None
        return {
            "n": len(items),
            "mape": round(mape, 2),
            "rmse": round(rmse, 1),
            "dir_acc": round(dir_acc, 1),
            "cov80": round(cov80, 1) if cov80 is not None else None,
        }

    overall_rows = []
    naive_stats = _agg(overall_map.get("Naive", []))
    naive_mape = naive_stats["mape"] if naive_stats else 999.0
    model_order = ["Ensemble", "LightGBM", "SARIMAX", "ARIMA", "LightGBMQuantile", "Naive", "SeasonalNaive"]

    best_mape = min(
        (_agg(overall_map[m])["mape"] for m in model_order if m in overall_map),
        default=999.0,
    )

    lagging_models = []
    for m in model_order:
        if m not in overall_map:
            continue
        st = _agg(overall_map[m])
        beats = st["mape"] < naive_mape
        if m != "Naive" and not beats:
            lagging_models.append(m)
        overall_rows.append({
            "model": m,
            "is_naive": m == "Naive",
            "beats_naive": beats,
            "is_best": st["mape"] == best_mape,
            **st,
        })

    regime_order = [
        "2001-08 Boom",
        "2008-09 Crash",
        "2010-19 Post-GFC",
        "2020-22 COVID/Ukraine",
        "2023+ Current",
    ]
    regime_rows = []
    for reg in regime_order:
        ens_list = regime_map.get((reg, "Ensemble"), [])
        nai_list = regime_map.get((reg, "Naive"), [])
        if not ens_list or not nai_list:
            continue
        ens_st = _agg(ens_list)
        nai_st = _agg(nai_list)
        regime_rows.append({
            "regime": reg,
            "n": ens_st["n"],
            "ens_mape": ens_st["mape"],
            "nai_mape": nai_st["mape"],
            "ens_rmse": ens_st["rmse"],
            "ens_dir": ens_st["dir_acc"],
            "ens_cov": ens_st["cov80"],
            "beats": ens_st["mape"] < nai_st["mape"],
        })

    # Feature importance from persisted LightGBM bundle
    feature_importance = []
    bundle = _load_bundle_for_horizon(horizon)
    if bundle and bundle.get("fold") and bundle["fold"].lgbm_point is not None:
        lgbm = bundle["fold"].lgbm_point
        cols = bundle["features"]
        imps = lgbm.feature_importances_
        total_imp = max(float(np.sum(imps)), 1.0)
        for col, imp in zip(cols, imps):
            feature_importance.append({
                "feature": col,
                "label": FEATURE_HUMAN_LABELS.get(col, col),
                "gain_splits": int(imp),
                "share_pct": round(float(imp) / total_imp * 100.0, 1),
            })
        feature_importance.sort(key=lambda x: x["gain_splits"], reverse=True)

    active_model = TrainedModel.objects.filter(is_active=True, model_type="ensemble", horizon=horizon).first()

    return render(
        request,
        "model/index.html",
        {
            "nav_active": "model",
            "horizon": horizon,
            "schedule": schedule,
            "overall_rows": overall_rows,
            "regime_rows": regime_rows,
            "lagging_models": lagging_models,
            "residuals_payload": ens_residuals,
            "feature_importance": feature_importance[:12],
            "active_model": active_model,
        },
    )

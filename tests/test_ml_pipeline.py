"""Leakage and walk-forward validation tests for FreightDesk ML pipeline."""
import os
import tempfile

os.environ.setdefault("MPLCONFIGDIR", tempfile.gettempdir())

import numpy as np
import pandas as pd
import pytest

from apps.forecasting.ml.backtest import fit_fold_models, predict_single_step
from apps.forecasting.ml.ensemble import compute_inverse_mape_weights
from apps.forecasting.ml.features import (
    MODEL_FEATURES,
    prepare_live_feature_frame,
    recompute_backward_features,
)


@pytest.fixture(scope="module")
def raw_df():
    return pd.read_csv("data/freight_project_dataset.csv", parse_dates=["month"])


def test_backward_features_match_csv_exactly(raw_df):
    featured = recompute_backward_features(raw_df, verify_against_csv=True)
    assert len(featured) == 310
    assert featured["month"].min() == pd.Timestamp("2001-01-01")
    assert featured["month"].max() == pd.Timestamp("2026-10-01")


def test_no_future_leakage_in_features_or_fold_training(raw_df):
    cutoff = pd.Timestamp("2020-06-01")
    clean_feat = recompute_backward_features(raw_df, verify_against_csv=False)

    # Perturb everything strictly AFTER cutoff (2020-07-01 onward)
    perturbed = raw_df.copy()
    future_mask = pd.to_datetime(perturbed["month"]) > cutoff
    perturbed.loc[future_mask, "bdi"] = perturbed.loc[future_mask, "bdi"] * 2.5
    perturbed.loc[future_mask, "brent_usd_bbl"] = 199.0
    perturbed.loc[future_mask, "iron_ore_usd_mt"] = 499.0
    perturbed.loc[future_mask, "target_bdi_next1"] = 9999.0
    perturbed.loc[future_mask, "target_bdi_next3"] = 9999.0
    # Also perturb target_bdi_next3 on months where t+h > cutoff
    near_cutoff_3m = (pd.to_datetime(perturbed["month"]) >= pd.Timestamp("2020-04-01")) & (
        pd.to_datetime(perturbed["month"]) <= cutoff
    )
    perturbed.loc[near_cutoff_3m, "target_bdi_next3"] = 9999.0
    # And target_bdi_next1 on 2020-06-01 (whose target is 2020-07-01 > cutoff)
    perturbed.loc[pd.to_datetime(perturbed["month"]) == cutoff, "target_bdi_next1"] = 9999.0

    pert_feat = recompute_backward_features(perturbed, verify_against_csv=False)

    # All backward features at or before cutoff must be identical
    past_mask = clean_feat["month"] <= cutoff
    for col in MODEL_FEATURES:
        s1 = clean_feat.loc[past_mask, col].dropna()
        s2 = pert_feat.loc[past_mask, col].dropna()
        assert np.allclose(s1, s2, rtol=1e-12, atol=1e-12), f"Leakage in feature {col}"

    # Fit both h=1 and h=3 folds at cutoff and assert identical predictions at cutoff
    cutoff_idx = int(clean_feat.index[clean_feat["month"] == cutoff][0])
    weights = {"ARIMA": 0.34, "SARIMAX": 0.33, "LightGBM": 0.33}
    for h in (1, 3):
        f_clean = fit_fold_models(clean_feat, cutoff_month=cutoff, horizon=h)
        f_pert = fit_fold_models(pert_feat, cutoff_month=cutoff, horizon=h)
        p_clean = predict_single_step(clean_feat, cutoff_idx, f_clean, h, (-0.2, 0.2), weights)
        p_pert = predict_single_step(pert_feat, cutoff_idx, f_pert, h, (-0.2, 0.2), weights)
        for m in p_clean:
            assert np.isclose(p_clean[m]["pred"], p_pert[m]["pred"], rtol=1e-9), (
                f"Future perturbation altered {m} at h={h}"
            )


def test_live_inference_retains_latest_row_with_imputation_notice(raw_df):
    featured, notices = prepare_live_feature_frame(raw_df)
    assert featured["month"].iloc[-1] == pd.Timestamp("2026-10-01")
    assert len(notices) == 1
    assert "Oct 2026" in notices[0]
    assert featured[MODEL_FEATURES].iloc[-1].notna().all()


def test_inverse_mape_weights_sum_to_one():
    w = compute_inverse_mape_weights({"ARIMA": [10.0] * 10, "SARIMAX": [8.0] * 10, "LightGBM": [5.0] * 10}, top_n=3)
    assert abs(sum(w.values()) - 1.0) < 1e-9
    assert w["LightGBM"] > w["SARIMAX"] > w["ARIMA"]

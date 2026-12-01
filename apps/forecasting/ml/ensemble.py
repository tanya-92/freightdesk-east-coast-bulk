"""Inverse-error-weighted ensemble combination using strictly trailing OOS errors."""
from __future__ import annotations

import numpy as np


def compute_inverse_mape_weights(
    trailing_errors_by_model: dict[str, list[float]],
    candidate_models: tuple[str, ...] = ("ARIMA", "SARIMAX", "LightGBM"),
    top_n: int = 2,
    min_obs: int = 6,
) -> dict[str, float]:
    """
    Rank candidate models by trailing out-of-sample MAPE and return normalized
    inverse-MAPE weights for the top 2-3 models.
    """
    scored = []
    for name in candidate_models:
        errs = trailing_errors_by_model.get(name, [])
        if len(errs) >= min_obs:
            mape = float(np.mean(errs))
            scored.append((name, max(mape, 1e-4)))

    if len(scored) < 2:
        # Cold-start prior to sufficient OOS history: balanced priors
        defaults = {name: 1.0 / len(candidate_models) for name in candidate_models}
        return defaults

    scored.sort(key=lambda x: x[1])
    selected = scored[:top_n]
    inv = {name: 1.0 / mape for name, mape in selected}
    total = sum(inv.values())
    return {name: val / total for name, val in inv.items()}


def weighted_forecast(preds_by_model: dict[str, float], weights: dict[str, float]) -> float:
    num = 0.0
    den = 0.0
    for name, w in weights.items():
        if name in preds_by_model and np.isfinite(preds_by_model[name]):
            num += w * float(preds_by_model[name])
            den += w
    if den <= 0.0:
        valid = [float(v) for v in preds_by_model.values() if np.isfinite(v)]
        return float(np.mean(valid)) if valid else 1500.0
    return float(num / den)

"""Conformal prediction intervals vs quantile interval calibration."""
from __future__ import annotations

import numpy as np


def compute_conformal_log_bounds(
    actuals: np.ndarray,
    preds: np.ndarray,
    alpha: float = 0.20,
    window: int = 60,
) -> tuple[float, float]:
    """
    Compute asymmetric trailing signed log-residual quantiles (P10, P90)
    so interval [pred * exp(q_low), pred * exp(q_high)] targets (1 - alpha) coverage.
    """
    actuals = np.asarray(actuals, dtype=float)
    preds = np.asarray(preds, dtype=float)
    valid = (actuals > 0) & (preds > 0) & np.isfinite(actuals) & np.isfinite(preds)
    actuals = actuals[valid]
    preds = preds[valid]

    if len(actuals) < 12:
        return (-0.28, 0.28)

    if len(actuals) > window:
        actuals = actuals[-window:]
        preds = preds[-window:]

    # Multiplicative log residuals: log(actual) - log(pred)
    log_res = np.log(actuals) - np.log(preds)
    n = len(log_res)
    # Finite-sample conformal quantile adjustment
    q_low_prob = max(0.01, np.floor((alpha / 2.0) * (n + 1)) / (n + 1))
    q_high_prob = min(0.99, np.ceil((1.0 - alpha / 2.0) * (n + 1)) / (n + 1))
    q_low = float(np.quantile(log_res, q_low_prob))
    q_high = float(np.quantile(log_res, q_high_prob))
    return (min(q_low, -0.02), max(q_high, 0.02))


def apply_conformal_band(pred_bdi: float, q_low: float, q_high: float) -> tuple[float, float, float]:
    p50 = float(max(pred_bdi, 1.0))
    p10 = float(max(p50 * np.exp(q_low), 1.0))
    p90 = float(max(p50 * np.exp(q_high), p50))
    return (min(p10, p50), p50, max(p90, p50))

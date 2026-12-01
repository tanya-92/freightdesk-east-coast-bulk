"""SHAP explainability converted into plain-language BDI index-point attributions."""
from __future__ import annotations

import numpy as np
import pandas as pd
import shap

from .features import FEATURE_HUMAN_LABELS


def fmt_signed_pts(val: float, decimals: int = 0) -> str:
    """Single consistent formatter for signed BDI index points."""
    num = float(val)
    if decimals == 0:
        rounded = int(round(num))
        if rounded == 0:
            return "0 pts"
        return f"{rounded:+d} pts"
    if abs(num) < 0.05:
        return f"{0.0:.{decimals}f} pts"
    return f"{num:+.{decimals}f} pts"


def compute_shap_drivers(
    lgbm_model,
    x_row: pd.DataFrame,
    base_bdi: float,
    pred_bdi: float,
    top_k: int = 5,
    ref_month_label: str | None = None,
    raw_last_dates: dict[str, dict] | None = None,
) -> tuple[list[dict], float]:
    """
    Compute TreeExplainer SHAP values in log-return space and convert into
    signed BDI index-point contributions plus baseline expected BDI level.
    """
    explainer = shap.TreeExplainer(lgbm_model)
    expected_log_ret = float(np.asarray(explainer.expected_value).ravel()[0])
    baseline_bdi = float(base_bdi * np.exp(expected_log_ret))

    shap_vals = explainer.shap_values(x_row)
    if isinstance(shap_vals, list):
        shap_vals = shap_vals[0]
    phi = np.asarray(shap_vals, dtype=float).ravel()

    # Exact decomposition of LightGBM move from baseline_bdi to pred_bdi
    raw_pts = base_bdi * np.expm1(phi)
    total_raw = float(np.sum(raw_pts))
    actual_delta = float(pred_bdi - baseline_bdi)
    if abs(total_raw) > 1e-6 and abs(actual_delta) > 1e-6:
        if np.sign(total_raw) == np.sign(actual_delta):
            raw_pts = raw_pts * (actual_delta / total_raw)

    raw_last_dates = raw_last_dates or {}
    drivers = []
    for idx, col in enumerate(x_row.columns):
        pts_exact = float(raw_pts[idx])
        pts_int = int(round(pts_exact))
        val = float(x_row.iloc[0, idx])
        label = FEATURE_HUMAN_LABELS.get(col, col)
        verb = "added" if pts_exact >= 0 else "subtracted"

        # Match derived feature back to raw driver for staleness audit
        base_col = col[:-5] if col.endswith("_chg1") else col
        stale_meta = raw_last_dates.get(base_col, {})
        is_stale = bool(stale_meta.get("is_stale", False))
        last_month = stale_meta.get("last_month")

        if col.endswith("_chg1") or col == "bdi_mom1":
            val_text = f"{val * 100:+.2f}% m/m"
        elif col in ("month_sin", "month_cos"):
            label = "Seasonal Calendar Cycle"
            val_text = f"{ref_month_label} pattern" if ref_month_label else f"phase {val:+.2f}"
        elif col == "monsoon":
            val_text = "active" if val >= 0.5 else "off-season"
        elif col.startswith("bdi_ratio_"):
            val_text = f"{val:.2f}x"
        elif col == "bdi_vol6":
            val_text = f"{val * 100:.2f}% vol"
        elif col == "log_bdi":
            val_text = f"BDI {base_bdi:,.0f}"
        else:
            val_text = f"{val:,.1f}"

        drivers.append({
            "feature": col,
            "label": label,
            "value": round(val, 5),
            "value_text": val_text,
            "is_stale": is_stale,
            "last_month": last_month,
            "points": pts_int,
            "points_text": fmt_signed_pts(pts_int, 0),
            "abs_points": abs(pts_exact),
            "direction": "up" if pts_exact >= 0 else "down",
            "summary": f"{label} ({val_text}) {verb} ~{abs(pts_int):,d} pts",
        })

    drivers.sort(key=lambda d: d["abs_points"], reverse=True)
    return drivers[:top_k], round(baseline_bdi, 1)

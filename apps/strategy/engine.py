"""Chartering strategy (Spot vs Period/COA, CFR vs FOB) and 12M procurement timing engine."""
from __future__ import annotations

from datetime import date
import math

from apps.voyage.calc import (
    VoyageInputs,
    calculate_voyage_economics,
    demurrage_days_for_month,
)


def _add_months(d: date, months: int) -> date:
    total = (d.year * 12 + (d.month - 1)) + months
    y, m0 = divmod(total, 12)
    return date(y, m0 + 1, 1)


def project_12m_bdi_paths(
    bdi_now: float,
    fc_1m: dict,
    fc_3m: dict,
    long_run_anchor: float = 1850.0,
) -> list[dict]:
    """
    Build a smooth 12-month BDI projection from live t+1M and t+3M ensemble
    forecasts with damped mean-reversion toward the 25-year post-GFC equilibrium.
    """
    ref_month = fc_1m.get("reference_month") or date(2026, 10, 1)
    p10_1 = float(fc_1m.get("p10", bdi_now * 0.85))
    p50_1 = float(fc_1m.get("p50", bdi_now))
    p90_1 = float(fc_1m.get("p90", bdi_now * 1.15))

    p10_3 = float(fc_3m.get("p10", bdi_now * 0.78))
    p50_3 = float(fc_3m.get("p50", bdi_now))
    p90_3 = float(fc_3m.get("p90", bdi_now * 1.25))

    p10_2 = 0.5 * (p10_1 + p10_3)
    p50_2 = 0.5 * (p50_1 + p50_3)
    p90_2 = 0.5 * (p90_1 + p90_3)

    path = []
    half_life_decay = 0.84
    spread_low = max(0.05, 1.0 - p10_3 / max(p50_3, 1.0))
    spread_high = max(0.05, p90_3 / max(p50_3, 1.0) - 1.0)

    cur_p50 = p50_3
    for step in range(1, 13):
        m_date = _add_months(ref_month, step)
        if step == 1:
            b10, b50, b90 = p10_1, p50_1, p90_1
        elif step == 2:
            b10, b50, b90 = p10_2, p50_2, p90_2
        elif step == 3:
            b10, b50, b90 = p10_3, p50_3, p90_3
        else:
            cur_p50 = long_run_anchor + (cur_p50 - long_run_anchor) * half_life_decay
            widen = min(1.35, 1.0 + 0.03 * (step - 3))
            b50 = cur_p50
            b10 = max(350.0, b50 * max(0.35, 1.0 - spread_low * widen))
            b90 = b50 * (1.0 + spread_high * widen)

        path.append({
            "step": step,
            "month": m_date,
            "month_label": m_date.strftime("%b %Y"),
            "month_iso": m_date.strftime("%Y-%m"),
            "bdi_p10": round(b10, 1),
            "bdi_p50": round(b50, 1),
            "bdi_p90": round(b90, 1),
        })
    return path


def _fmt_cur_text(usd_val: float, currency: str, usd_inr: float, per_unit: str = "") -> str:
    if currency == "INR":
        return f"₹{round(usd_val * usd_inr):,.0f}{per_unit}"
    return f"${usd_val:,.0f}{per_unit}"


def _fmt_cur_dec(usd_val: float, currency: str, usd_inr: float, per_unit: str = "") -> str:
    if currency == "INR":
        return f"₹{round(usd_val * usd_inr):,.0f}{per_unit}"
    return f"${usd_val:,.2f}{per_unit}"


def evaluate_charter_strategy(
    route,
    vessel,
    assumption,
    bdi_now: float,
    brent_now: float,
    usd_inr_now: float,
    fc_1m: dict,
    fc_3m: dict,
    cargo_tonnes: float,
    fob_usd_mt: float,
    fixed_period_tce_usd_day: float,
    supplier_cfr_quote_usd_mt: float,
    shipments_per_month: float = 1.0,
    currency: str = "USD",
) -> dict:
    """Evaluate Spot vs Period TCE (3M/6M/12M) and CFR vs FOB economics."""
    path = project_12m_bdi_paths(bdi_now, fc_1m, fc_3m)
    port_days = route.load_port.base_port_days + route.discharge_port.base_port_days
    dem_rate = _demurrage_rate_for_vessel(assumption, vessel.code)

    monthly_rows = []
    cum_spot_p10 = 0.0
    cum_spot_p50 = 0.0
    cum_spot_p90 = 0.0
    cum_fixed = 0.0
    breakeven_month = None

    for pt in path:
        dem_days, weather_label = demurrage_days_for_month(
            pt["month"].month,
            assumption.normal_demurrage_days,
            assumption.monsoon_demurrage_days,
            assumption.cyclone_demurrage_days,
        )
        common_kwargs = dict(
            brent_usd_bbl=brent_now,
            usd_inr=usd_inr_now,
            distance_nm=route.distance_nm,
            cargo_tonnes=cargo_tonnes,
            fob_usd_mt=fob_usd_mt,
            speed_kn=vessel.speed_kn,
            consumption_sea_t_day=vessel.consumption_sea_t_day,
            consumption_port_t_day=vessel.consumption_port_t_day,
            tce_ratio_to_bdi=vessel.tce_ratio_to_bdi,
            port_cost_usd=vessel.default_port_cost_usd,
            canal_cost_usd=route.canal_cost_usd,
            port_days=port_days,
            port_handling_usd_mt=route.discharge_port.port_handling_usd_mt,
            vlsfo_brent_ratio=assumption.vlsfo_brent_ratio,
            insurance_pct=assumption.insurance_pct,
            expected_demurrage_days=dem_days,
            demurrage_rate_usd_day=dem_rate,
        )
        res_p10 = calculate_voyage_economics(VoyageInputs(bdi=pt["bdi_p10"], **common_kwargs))
        res_p50 = calculate_voyage_economics(VoyageInputs(bdi=pt["bdi_p50"], **common_kwargs))
        res_p90 = calculate_voyage_economics(VoyageInputs(bdi=pt["bdi_p90"], **common_kwargs))
        res_fix = calculate_voyage_economics(
            VoyageInputs(bdi=pt["bdi_p50"], tce_override_usd_day=fixed_period_tce_usd_day, **common_kwargs)
        )

        tonnes_m = cargo_tonnes * shipments_per_month
        cum_spot_p10 += res_p10.freight_usd_mt * tonnes_m
        cum_spot_p50 += res_p50.freight_usd_mt * tonnes_m
        cum_spot_p90 += res_p90.freight_usd_mt * tonnes_m
        cum_fixed += res_fix.freight_usd_mt * tonnes_m

        if breakeven_month is None and cum_fixed < cum_spot_p50:
            breakeven_month = pt["step"]

        monthly_rows.append({
            **pt,
            "weather_label": weather_label,
            "spot_tce_p50": res_p50.tce_usd_day,
            "fixed_tce": round(fixed_period_tce_usd_day, 0),
            "spot_freight_p50": res_p50.freight_usd_mt,
            "fixed_freight": res_fix.freight_usd_mt,
            "spot_landed_p50": res_p50.landed_usd_mt,
            "cum_spot_p10_usd": round(cum_spot_p10, 0),
            "cum_spot_p50_usd": round(cum_spot_p50, 0),
            "cum_spot_p90_usd": round(cum_spot_p90, 0),
            "cum_fixed_usd": round(cum_fixed, 0),
        })

    # Period options (3M, 6M, 12M) vs Spot baseline
    options = []
    for tenor in (3, 6, 12):
        sub = monthly_rows[:tenor]
        avg_spot_fr = sum(r["spot_freight_p50"] for r in sub) / tenor
        avg_fix_fr = sum(r["fixed_freight"] for r in sub) / tenor
        total_tonnes = cargo_tonnes * shipments_per_month * tenor
        saving_usd = (avg_spot_fr - avg_fix_fr) * total_tonnes
        saving_inr_cr = (saving_usd * usd_inr_now) / 1e7
        tail_risk_saved_usd = (sub[-1]["cum_spot_p90_usd"] - sub[-1]["cum_fixed_usd"])
        options.append({
            "tenor": f"{tenor}M Period / COA",
            "months": tenor,
            "avg_spot_freight": round(avg_spot_fr, 2),
            "fixed_freight": round(avg_fix_fr, 2),
            "saving_usd": round(saving_usd, 0),
            "saving_inr_cr": round(saving_inr_cr, 2),
            "p90_protection_usd": round(tail_risk_saved_usd, 0),
            "verdict": "Fix Period/COA" if saving_usd > 0 else "Stay Spot",
        })

    # CFR vs FOB at t+1M (upcoming tender)
    m1 = monthly_rows[0]
    modeled_fob_plus_freight = fob_usd_mt + m1["spot_freight_p50"]
    cfr_diff_per_mt = supplier_cfr_quote_usd_mt - modeled_fob_plus_freight
    cfr_total_usd = cfr_diff_per_mt * cargo_tonnes
    cfr_total_inr_cr = (cfr_total_usd * usd_inr_now) / 1e7
    cfr_verdict = "Buy FOB + Desk Charter" if cfr_diff_per_mt > 0.5 else (
        "Accept Supplier CFR" if cfr_diff_per_mt < -0.5 else "Neutral (FOB Preferred for Control)"
    )

    # Top ranked desk recommendations
    best_opt = max(options, key=lambda o: abs(o["saving_usd"]))
    spot_1m_tce = m1["spot_tce_p50"]
    dir_acc = (fc_1m.get("metrics", {}).get("overall", {}).get("Ensemble", {}).get("dir_acc")) or 60.0
    conf_label = "High" if dir_acc >= 62 else ("Medium" if dir_acc >= 55 else "Low")

    recommendations = []
    fixed_tce_str = _fmt_cur_text(fixed_period_tce_usd_day, currency, usd_inr_now, "/day")
    if best_opt["saving_usd"] > 0:
        avg_spot_tce = sum(r["spot_tce_p50"] for r in monthly_rows[: best_opt["months"]]) / best_opt["months"]
        avg_spot_tce_str = _fmt_cur_text(avg_spot_tce, currency, usd_inr_now, "/day")
        sav_str = (
            f"₹{best_opt['saving_inr_cr']:,.2f} Cr"
            if currency == "INR"
            else f"${best_opt['saving_usd']:,.0f}"
        )
        recommendations.append({
            "category": "Chartering",
            "action": f"Fix {best_opt['tenor']} at {fixed_tce_str}",
            "expected_saving_usd": best_opt["saving_usd"],
            "expected_saving_inr_cr": best_opt["saving_inr_cr"],
            "confidence": conf_label,
            "reason": (
                f"Projected spot TCE averages {avg_spot_tce_str} over {best_opt['months']}M, "
                f"saving {sav_str} vs floating spot while capping P90 spike risk."
            ),
        })
    else:
        spot_adv = abs(best_opt["saving_usd"])
        spot_adv_cr = abs(best_opt["saving_inr_cr"])
        spot_1m_str = _fmt_cur_text(spot_1m_tce, currency, usd_inr_now, "/day")
        recommendations.append({
            "category": "Chartering",
            "action": "Stay on Spot Charter (defer Period lock)",
            "expected_saving_usd": round(spot_adv, 0),
            "expected_saving_inr_cr": round(spot_adv_cr, 2),
            "confidence": conf_label,
            "reason": (
                f"Ensemble expects spot TCE ({spot_1m_str} at 1M) to soften below the "
                f"{fixed_tce_str} period quote over {best_opt['months']}M."
            ),
        })

    cfr_str = _fmt_cur_dec(supplier_cfr_quote_usd_mt, currency, usd_inr_now, "/t")
    fob_fr_str = _fmt_cur_dec(modeled_fob_plus_freight, currency, usd_inr_now, "/t")
    spread_str = _fmt_cur_dec(abs(cfr_diff_per_mt), currency, usd_inr_now, "/t")
    recommendations.append({
        "category": "Procurement",
        "action": cfr_verdict,
        "expected_saving_usd": round(abs(cfr_total_usd), 0),
        "expected_saving_inr_cr": round(abs(cfr_total_inr_cr), 2),
        "confidence": conf_label,
        "reason": (
            f"Supplier CFR ({cfr_str}) vs FOB+Spot Freight ({fob_fr_str}) "
            f"implies {spread_str} spread on {cargo_tonnes:,.0f} mt."
        ),
    })

    if brent_now >= 100.0:
        vlsfo_str = _fmt_cur_text(brent_now * assumption.vlsfo_brent_ratio, currency, usd_inr_now, "/t")
        brent_str = _fmt_cur_dec(brent_now, currency, usd_inr_now, "/bbl")
        recommendations.append({
            "category": "Bunker / Stemming",
            "action": "Prioritize Gangavaram/Dhamra full Cape stems to dilute bunker cost/t",
            "expected_saving_usd": round(cargo_tonnes * 1.4, 0),
            "expected_saving_inr_cr": round((cargo_tonnes * 1.4 * usd_inr_now) / 1e7, 2),
            "confidence": "High",
            "reason": (
                f"At VLSFO ~{vlsfo_str} (Brent {brent_str}), "
                "deep-draft 160k+ parcels reduce bunker burn per tonne vs split Panamax/Haldia stems."
            ),
        })

    return {
        "monthly_rows": monthly_rows,
        "breakeven_month": breakeven_month,
        "options": options,
        "cfr_vs_fob": {
            "supplier_cfr": round(supplier_cfr_quote_usd_mt, 2),
            "modeled_fob_freight": round(modeled_fob_plus_freight, 2),
            "freight_component": m1["spot_freight_p50"],
            "spread_usd_mt": round(cfr_diff_per_mt, 2),
            "parcel_usd": round(cfr_total_usd, 0),
            "parcel_inr_cr": round(cfr_total_inr_cr, 2),
            "verdict": cfr_verdict,
        },
        "recommendations": recommendations,
    }


def build_procurement_calendar(
    routes_by_slug: dict,
    vessels_by_code: dict,
    assumption,
    bdi_now: float,
    brent_now: float,
    usd_inr_now: float,
    fc_1m: dict,
    fc_3m: dict,
) -> dict:
    """Build 4 benchmark cargoes x 12 months landed-cost matrix."""
    benchmarks = [
        {
            "slug": "aus-coking-dhamra",
            "label": "Aus Coking Coal (Hay Point -> Dhamra)",
            "cargo_type": "Coking Coal",
            "load_code": "hay-point",
            "discharge_code": "dhamra",
            "vessel_code": "cape",
            "cargo_tonnes": 160000,
            "fob_usd_mt": 215.0,
        },
        {
            "slug": "us-coking-gangavaram",
            "label": "US Coking Coal (Hampton Roads -> Gangavaram)",
            "cargo_type": "Coking Coal",
            "load_code": "hampton-roads",
            "discharge_code": "gangavaram",
            "vessel_code": "cape",
            "cargo_tonnes": 150000,
            "fob_usd_mt": 225.0,
        },
        {
            "slug": "sa-thermal-paradip",
            "label": "SA Thermal/PCI Coal (Richards Bay -> Paradip)",
            "cargo_type": "Thermal Coal",
            "load_code": "richards-bay",
            "discharge_code": "paradip",
            "vessel_code": "panamax",
            "cargo_tonnes": 75000,
            "fob_usd_mt": 112.0,
        },
        {
            "slug": "oman-limestone-vizag",
            "label": "Oman Limestone (Muscat -> Visakhapatnam)",
            "cargo_type": "Limestone",
            "load_code": "muscat",
            "discharge_code": "visakhapatnam",
            "vessel_code": "panamax",
            "cargo_tonnes": 75000,
            "fob_usd_mt": 24.0,
        },
    ]

    path = project_12m_bdi_paths(bdi_now, fc_1m, fc_3m)
    rows = []

    for bm in benchmarks:
        route = routes_by_slug.get((bm["load_code"], bm["discharge_code"]))
        vessel = vessels_by_code.get(bm["vessel_code"])
        if not route or not vessel:
            continue
        port_days = route.load_port.base_port_days + route.discharge_port.base_port_days
        dem_rate = _demurrage_rate_for_vessel(assumption, vessel.code)

        cells = []
        costs = []
        for pt in path:
            dem_days, weather_label = demurrage_days_for_month(
                pt["month"].month,
                assumption.normal_demurrage_days,
                assumption.monsoon_demurrage_days,
                assumption.cyclone_demurrage_days,
            )
            res = calculate_voyage_economics(
                VoyageInputs(
                    bdi=pt["bdi_p50"],
                    brent_usd_bbl=brent_now,
                    usd_inr=usd_inr_now,
                    distance_nm=route.distance_nm,
                    cargo_tonnes=bm["cargo_tonnes"],
                    fob_usd_mt=bm["fob_usd_mt"],
                    speed_kn=vessel.speed_kn,
                    consumption_sea_t_day=vessel.consumption_sea_t_day,
                    consumption_port_t_day=vessel.consumption_port_t_day,
                    tce_ratio_to_bdi=vessel.tce_ratio_to_bdi,
                    port_cost_usd=vessel.default_port_cost_usd,
                    canal_cost_usd=route.canal_cost_usd,
                    port_days=port_days,
                    port_handling_usd_mt=route.discharge_port.port_handling_usd_mt,
                    vlsfo_brent_ratio=assumption.vlsfo_brent_ratio,
                    insurance_pct=assumption.insurance_pct,
                    expected_demurrage_days=dem_days,
                    demurrage_rate_usd_day=dem_rate,
                )
            )
            costs.append(res.landed_usd_mt)
            cells.append({
                "cargo_slug": bm["slug"],
                "cargo_label": bm["label"],
                "month_iso": pt["month_iso"],
                "month_label": pt["month_label"],
                "month_num": pt["month"].month,
                "is_monsoon": pt["month"].month in (6, 7, 8, 9),
                "is_cyclone": pt["month"].month in (10, 11, 12),
                "weather_label": weather_label,
                "bdi_p50": pt["bdi_p50"],
                "freight_usd_mt": res.freight_usd_mt,
                "demurrage_usd_mt": res.demurrage_risk_usd_mt,
                "landed_usd_mt": res.landed_usd_mt,
                "landed_inr_mt": res.landed_inr_mt,
                "result": res,
            })

        min_c, max_c = min(costs), max(costs)
        span = max(max_c - min_c, 0.01)
        for c in cells:
            ratio = (c["landed_usd_mt"] - min_c) / span
            c["heat_band"] = "low" if ratio <= 0.33 else ("mid" if ratio <= 0.66 else "high")
            c["is_best"] = c["landed_usd_mt"] == min_c
        rows.append({"benchmark": bm, "cells": cells, "min_usd": min_c, "max_usd": max_c})

    return {"months": path, "rows": rows}


def _demurrage_rate_for_vessel(assumption, vessel_code: str) -> float:
    return {
        "cape": assumption.demurrage_rate_cape_usd,
        "panamax": assumption.demurrage_rate_panamax_usd,
        "supramax": assumption.demurrage_rate_supramax_usd,
        "handy": assumption.demurrage_rate_handy_usd,
    }.get(vessel_code, assumption.demurrage_rate_panamax_usd)

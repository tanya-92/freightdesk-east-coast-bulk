"""Views for Desk Overview, Charter Strategy, Procurement Calendar, and Scenarios."""
from __future__ import annotations

import json
from datetime import date

from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.forecasting.models import BacktestResult
from apps.forecasting.services import run_live_forecast
from apps.market.models import MonthlyObservation
from apps.strategy.engine import (
    _add_months,
    build_procurement_calendar,
    evaluate_charter_strategy,
)
from apps.strategy.forms import ScenarioShockForm, StrategyForm
from apps.strategy.models import Scenario
from apps.voyage.calc import calculate_voyage_economics, demurrage_days_for_month, VoyageInputs
from apps.voyage.models import Assumption, Port, Route, VesselClass


def _get_default_assumption() -> Assumption:
    obj = Assumption.objects.filter(key="default").first()
    if obj:
        return obj
    return Assumption.objects.create(key="default")


def _monsoon_mark_areas(months: list[str]) -> list[list[dict]]:
    areas = []
    start = None
    prev = None
    for ym in months:
        m = int(ym.split("-")[1])
        if m in (6, 7, 8, 9):
            if start is None:
                start = ym
            prev = ym
        else:
            if start is not None:
                areas.append([{"xAxis": start}, {"xAxis": prev}])
                start = None
                prev = None
    if start is not None:
        areas.append([{"xAxis": start}, {"xAxis": prev}])
    return areas


@require_GET
def desk_view(request: HttpRequest) -> HttpResponse:
    horizon = int(request.GET.get("horizon") or request.COOKIES.get("freightdesk_horizon") or 1)
    horizon = 3 if horizon == 3 else 1

    fc_1m = run_live_forecast(horizon=1)
    fc_3m = run_live_forecast(horizon=3)
    active_fc = fc_3m if horizon == 3 else fc_1m

    obs_list = list(MonthlyObservation.objects.order_by("month").values("month", "bdi", "bdi_mom1", "brent_usd_bbl", "usd_inr"))
    latest = obs_list[-1] if obs_list else None
    mom_pct = (latest["bdi_mom1"] * 100.0) if (latest and latest["bdi_mom1"] is not None) else 0.0

    # Backtest dotted line from SQLite (t prediction plotted at target_month = t+1)
    bt_qs = BacktestResult.objects.filter(
        schedule=BacktestResult.SCHEDULE_PRIMARY,
        horizon=1,
        model_name="Ensemble",
    ).values("month", "pred_bdi")
    bt_map = {_add_months(r["month"], 1).strftime("%Y-%m"): round(float(r["pred_bdi"]), 1) for r in bt_qs}

    months = [o["month"].strftime("%Y-%m") for o in obs_list]
    actual = [round(float(o["bdi"]), 1) for o in obs_list]
    backtest = [bt_map.get(ym) for ym in months]

    ref_month = fc_1m.get("reference_month") or date(2026, 10, 1)
    f_months = [_add_months(ref_month, k).strftime("%Y-%m") for k in (1, 2, 3)]
    all_months = months + f_months
    all_actual = actual + [None, None, None]
    all_backtest = backtest + [None, None, None]

    n_hist = len(months)
    p10_arr = [None] * n_hist + [None, None, None]
    p50_arr = [None] * n_hist + [None, None, None]
    p90_arr = [None] * n_hist + [None, None, None]

    if n_hist > 0 and fc_1m.get("available") and fc_3m.get("available"):
        base_bdi = float(fc_1m["base_bdi"])
        p10_arr[n_hist - 1] = base_bdi
        p50_arr[n_hist - 1] = base_bdi
        p90_arr[n_hist - 1] = base_bdi

        p10_arr[n_hist] = fc_1m["p10"]
        p50_arr[n_hist] = fc_1m["p50"]
        p90_arr[n_hist] = fc_1m["p90"]

        p10_arr[n_hist + 1] = round(0.5 * (fc_1m["p10"] + fc_3m["p10"]), 1)
        p50_arr[n_hist + 1] = round(0.5 * (fc_1m["p50"] + fc_3m["p50"]), 1)
        p90_arr[n_hist + 1] = round(0.5 * (fc_1m["p90"] + fc_3m["p90"]), 1)

        p10_arr[n_hist + 2] = fc_3m["p10"]
        p50_arr[n_hist + 2] = fc_3m["p50"]
        p90_arr[n_hist + 2] = fc_3m["p90"]

    chart_payload = {
        "months": all_months,
        "actual": all_actual,
        "backtest": all_backtest,
        "p10": p10_arr,
        "p50": p50_arr,
        "p90": p90_arr,
        "monsoon_areas": _monsoon_mark_areas(all_months[-96:]),
    }

    # Benchmark strategy recommendations on Desk (Hay Point -> Gangavaram Capesize)
    recommendations = []
    benchmark_voyage = None
    assumption = _get_default_assumption()
    route = Route.objects.filter(load_port__code="hay-point", discharge_port__code="gangavaram").select_related("load_port", "discharge_port").first()
    vessel = VesselClass.objects.filter(code="cape").first()
    if route and vessel and latest and fc_1m.get("available"):
        bdi_now = float(latest["bdi"])
        brent_now = float(latest["brent_usd_bbl"])
        usd_inr_now = float(latest["usd_inr"])
        spot_tce_now = bdi_now * vessel.tce_ratio_to_bdi
        dem_days, _ = demurrage_days_for_month(
            ref_month.month,
            assumption.normal_demurrage_days,
            assumption.monsoon_demurrage_days,
            assumption.cyclone_demurrage_days,
        )
        benchmark_voyage = calculate_voyage_economics(
            VoyageInputs(
                bdi=bdi_now,
                brent_usd_bbl=brent_now,
                usd_inr=usd_inr_now,
                distance_nm=route.distance_nm,
                cargo_tonnes=vessel.default_cargo_tonnes,
                fob_usd_mt=route.load_port.default_fob_usd_mt or 215.0,
                speed_kn=vessel.speed_kn,
                consumption_sea_t_day=vessel.consumption_sea_t_day,
                consumption_port_t_day=vessel.consumption_port_t_day,
                tce_ratio_to_bdi=vessel.tce_ratio_to_bdi,
                port_cost_usd=vessel.default_port_cost_usd,
                canal_cost_usd=route.canal_cost_usd,
                port_days=route.load_port.base_port_days + route.discharge_port.base_port_days,
                port_handling_usd_mt=route.discharge_port.port_handling_usd_mt,
                vlsfo_brent_ratio=assumption.vlsfo_brent_ratio,
                insurance_pct=assumption.insurance_pct,
                expected_demurrage_days=dem_days,
                demurrage_rate_usd_day=assumption.demurrage_rate_cape_usd,
            )
        )
        ui_currency = (request.GET.get("currency") or request.COOKIES.get("freightdesk_currency") or "USD").upper()
        strat = evaluate_charter_strategy(
            route=route,
            vessel=vessel,
            assumption=assumption,
            bdi_now=bdi_now,
            brent_now=brent_now,
            usd_inr_now=usd_inr_now,
            fc_1m=fc_1m,
            fc_3m=fc_3m,
            cargo_tonnes=float(vessel.default_cargo_tonnes),
            fob_usd_mt=route.load_port.default_fob_usd_mt or 215.0,
            fixed_period_tce_usd_day=round(spot_tce_now * 0.94, 0),
            supplier_cfr_quote_usd_mt=round((route.load_port.default_fob_usd_mt or 215.0) + benchmark_voyage.freight_usd_mt + 2.2, 2),
            currency="INR" if ui_currency == "INR" else "USD",
        )
        recommendations = strat["recommendations"]

    # Horizon forecast table (1M / 2M / 3M) for Desk left column
    horizon_rows = []
    if n_hist > 0 and fc_1m.get("available") and fc_3m.get("available"):
        base_bdi = float(fc_1m["base_bdi"])
        pts_123 = [
            ("1M", _add_months(ref_month, 1), fc_1m["p10"], fc_1m["p50"], fc_1m["p90"]),
            (
                "2M",
                _add_months(ref_month, 2),
                round(0.5 * (fc_1m["p10"] + fc_3m["p10"]), 1),
                round(0.5 * (fc_1m["p50"] + fc_3m["p50"]), 1),
                round(0.5 * (fc_1m["p90"] + fc_3m["p90"]), 1),
            ),
            ("3M", _add_months(ref_month, 3), fc_3m["p10"], fc_3m["p50"], fc_3m["p90"]),
        ]
        for lbl, m_dt, h10, h50, h90 in pts_123:
            move_pct = ((h50 - base_bdi) / base_bdi) * 100.0 if base_bdi else 0.0
            fr_usd = None
            if route and vessel and latest:
                d_days, _ = demurrage_days_for_month(
                    m_dt.month,
                    assumption.normal_demurrage_days,
                    assumption.monsoon_demurrage_days,
                    assumption.cyclone_demurrage_days,
                )
                vr = calculate_voyage_economics(
                    VoyageInputs(
                        bdi=float(h50),
                        brent_usd_bbl=float(latest["brent_usd_bbl"]),
                        usd_inr=float(latest["usd_inr"]),
                        distance_nm=route.distance_nm,
                        cargo_tonnes=vessel.default_cargo_tonnes,
                        fob_usd_mt=route.load_port.default_fob_usd_mt or 215.0,
                        speed_kn=vessel.speed_kn,
                        consumption_sea_t_day=vessel.consumption_sea_t_day,
                        consumption_port_t_day=vessel.consumption_port_t_day,
                        tce_ratio_to_bdi=vessel.tce_ratio_to_bdi,
                        port_cost_usd=vessel.default_port_cost_usd,
                        canal_cost_usd=route.canal_cost_usd,
                        port_days=route.load_port.base_port_days + route.discharge_port.base_port_days,
                        port_handling_usd_mt=route.discharge_port.port_handling_usd_mt,
                        vlsfo_brent_ratio=assumption.vlsfo_brent_ratio,
                        insurance_pct=assumption.insurance_pct,
                        expected_demurrage_days=d_days,
                        demurrage_rate_usd_day=assumption.demurrage_rate_cape_usd,
                    )
                )
                fr_usd = vr.freight_usd_mt
            horizon_rows.append({
                "horizon": lbl,
                "month": m_dt,
                "p10": h10,
                "p50": h50,
                "p90": h90,
                "move_pct": round(move_pct, 1),
                "freight_usd": fr_usd,
            })

    m1_ens = fc_1m.get("metrics", {}).get("overall", {}).get("Ensemble", {})
    m1_nai = fc_1m.get("metrics", {}).get("overall", {}).get("Naive", {})
    m3_ens = fc_3m.get("metrics", {}).get("overall", {}).get("Ensemble", {})

    return render(
        request,
        "desk/index.html",
        {
            "nav_active": "desk",
            "fc_1m": fc_1m,
            "fc_3m": fc_3m,
            "active_fc": active_fc,
            "mom_pct": round(mom_pct, 1),
            "chart_payload": chart_payload,
            "horizon_rows": horizon_rows,
            "shap_drivers": active_fc.get("shap_drivers", []),
            "recommendations": recommendations,
            "benchmark_voyage": benchmark_voyage,
            "benchmark_route": route,
            "benchmark_vessel": vessel,
            "m1_ens": m1_ens,
            "m1_nai": m1_nai,
            "m3_ens": m3_ens,
        },
    )


@require_http_methods(["GET", "POST"])
def strategy_view(request: HttpRequest) -> HttpResponse:
    assumption = _get_default_assumption()
    latest = MonthlyObservation.objects.order_by("-month").first()
    bdi_now = float(latest.bdi) if latest else 2714.0
    brent_now = float(latest.brent_usd_bbl) if latest else 123.9
    usd_inr_now = float(latest.usd_inr) if latest else 95.5
    fc_1m = run_live_forecast(horizon=1)
    fc_3m = run_live_forecast(horizon=3)

    default_route = Route.objects.filter(load_port__code="hay-point", discharge_port__code="gangavaram").select_related("load_port", "discharge_port").first()
    default_vessel = VesselClass.objects.filter(code="cape").first()
    spot_tce = round(bdi_now * (default_vessel.tce_ratio_to_bdi if default_vessel else 10.2), 0)

    initial = {
        "route": default_route.id if default_route else None,
        "vessel_class": default_vessel.id if default_vessel else None,
        "cargo_tonnes": default_vessel.default_cargo_tonnes if default_vessel else 160000,
        "fob_usd_mt": default_route.load_port.default_fob_usd_mt if default_route else 215.0,
        "fixed_period_tce_usd_day": round(spot_tce * 0.94, 0),
        "supplier_cfr_quote_usd_mt": 230.0,
        "shipments_per_month": 1.0,
    }

    form = StrategyForm(request.POST if request.method == "POST" else None, initial=initial)
    result = None
    chart_payload = {}
    spot_tce_now = spot_tce

    if form.is_valid() if form.is_bound else True:
        cd = form.cleaned_data if form.is_bound else {
            "route": default_route,
            "vessel_class": default_vessel,
            "cargo_tonnes": initial["cargo_tonnes"],
            "fob_usd_mt": initial["fob_usd_mt"],
            "fixed_period_tce_usd_day": initial["fixed_period_tce_usd_day"],
            "supplier_cfr_quote_usd_mt": initial["supplier_cfr_quote_usd_mt"],
            "shipments_per_month": 1.0,
        }
        route = cd["route"]
        vessel = cd["vessel_class"]
        if route and vessel:
            ui_currency = (request.GET.get("currency") or request.COOKIES.get("freightdesk_currency") or "USD").upper()
            spot_tce_now = round(bdi_now * vessel.tce_ratio_to_bdi, 0)
            result = evaluate_charter_strategy(
                route=route,
                vessel=vessel,
                assumption=assumption,
                bdi_now=bdi_now,
                brent_now=brent_now,
                usd_inr_now=usd_inr_now,
                fc_1m=fc_1m,
                fc_3m=fc_3m,
                cargo_tonnes=float(cd["cargo_tonnes"]),
                fob_usd_mt=float(cd["fob_usd_mt"]),
                fixed_period_tce_usd_day=float(cd["fixed_period_tce_usd_day"]),
                supplier_cfr_quote_usd_mt=float(cd["supplier_cfr_quote_usd_mt"]),
                shipments_per_month=float(cd["shipments_per_month"]),
                currency="INR" if ui_currency == "INR" else "USD",
            )
            chart_payload = {
                "currency": "INR" if ui_currency == "INR" else "USD",
                "usd_inr": usd_inr_now,
                "months": [r["month_label"] for r in result["monthly_rows"]],
                "spot_p10": [r["cum_spot_p10_usd"] for r in result["monthly_rows"]],
                "spot_p50": [r["cum_spot_p50_usd"] for r in result["monthly_rows"]],
                "spot_p90": [r["cum_spot_p90_usd"] for r in result["monthly_rows"]],
                "fixed": [r["cum_fixed_usd"] for r in result["monthly_rows"]],
            }

    return render(
        request,
        "strategy/index.html",
        {
            "nav_active": "strategy",
            "form": form,
            "result": result,
            "chart_payload": chart_payload,
            "spot_tce_now": spot_tce_now,
        },
    )


def _build_calendar_context():
    assumption = _get_default_assumption()
    latest = MonthlyObservation.objects.order_by("-month").first()
    bdi_now = float(latest.bdi) if latest else 2714.0
    brent_now = float(latest.brent_usd_bbl) if latest else 123.9
    usd_inr_now = float(latest.usd_inr) if latest else 95.5
    fc_1m = run_live_forecast(horizon=1)
    fc_3m = run_live_forecast(horizon=3)
    routes_by_slug = {
        (r.load_port.code, r.discharge_port.code): r
        for r in Route.objects.select_related("load_port", "discharge_port").all()
    }
    vessels_by_code = {v.code: v for v in VesselClass.objects.all()}
    return build_procurement_calendar(
        routes_by_slug=routes_by_slug,
        vessels_by_code=vessels_by_code,
        assumption=assumption,
        bdi_now=bdi_now,
        brent_now=brent_now,
        usd_inr_now=usd_inr_now,
        fc_1m=fc_1m,
        fc_3m=fc_3m,
    )


@require_GET
def procurement_view(request: HttpRequest) -> HttpResponse:
    cal = _build_calendar_context()
    cargo_filter = request.GET.get("cargo", "all").lower()
    filter_map = {
        "coking": "Coking Coal",
        "thermal": "Thermal Coal",
        "limestone": "Limestone",
    }
    if cargo_filter in filter_map:
        filtered_rows = [r for r in cal["rows"] if r["benchmark"]["cargo_type"] == filter_map[cargo_filter]]
    else:
        filtered_rows = cal["rows"]

    initial_cell = None
    if filtered_rows and filtered_rows[0]["cells"]:
        initial_cell = filtered_rows[0]["cells"][0]

    return render(
        request,
        "procurement/index.html",
        {
            "nav_active": "procurement",
            "calendar": cal,
            "filtered_rows": filtered_rows,
            "cargo_filter": cargo_filter,
            "monsoon_nums": {6, 7, 8, 9},
            "cyclone_nums": {10, 11, 12},
            "initial_cell": initial_cell,
        },
    )


@require_GET
def procurement_cell_view(request: HttpRequest, cargo_slug: str, month_iso: str) -> HttpResponse:
    cal = _build_calendar_context()
    found = None
    for row in cal["rows"]:
        if row["benchmark"]["slug"] == cargo_slug:
            for c in row["cells"]:
                if c["month_iso"] == month_iso:
                    found = c
                    break
    if not found:
        return render(request, "partials/_error.html", {"error_message": "Selected cargo/month cell not found."})
    return render(request, "procurement/_cell_drawer.html", {"cell": found})


@require_http_methods(["GET", "POST"])
def scenarios_view(request: HttpRequest) -> HttpResponse:
    assumption = _get_default_assumption()
    latest = MonthlyObservation.objects.order_by("-month").first()
    bdi_now = float(latest.bdi) if latest else 2714.0
    brent_now = float(latest.brent_usd_bbl) if latest else 123.9
    usd_inr_now = float(latest.usd_inr) if latest else 95.5

    base_1m = run_live_forecast(horizon=1)
    base_3m = run_live_forecast(horizon=3)
    shocks = {"brent_pct": 0.0, "usd_inr_pct": 0.0, "coal_pct": 0.0, "iron_ore_pct": 0.0, "wheat_pct": 0.0, "natgas_pct": 0.0, "monsoon": "auto"}

    form = ScenarioShockForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        shocks = {
            "brent_pct": cd["brent_pct"],
            "usd_inr_pct": cd["usd_inr_pct"],
            "coal_pct": cd["coal_pct"],
            "iron_ore_pct": cd["iron_ore_pct"],
            "wheat_pct": cd["wheat_pct"],
            "natgas_pct": cd["natgas_pct"],
            "monsoon": cd["monsoon"],
        }

    shock_1m = run_live_forecast(horizon=1, shocks=shocks)
    shock_3m = run_live_forecast(horizon=3, shocks=shocks)

    if request.method == "POST" and form.is_valid() and request.POST.get("action") == "save":
        name = (form.cleaned_data.get("save_name") or "").strip() or (
            f"Brent {shocks['brent_pct']:+.0f}% / FX {shocks['usd_inr_pct']:+.0f}% / Ore {shocks['iron_ore_pct']:+.0f}%"
        )
        Scenario.objects.create(
            name=name,
            notes=form.cleaned_data.get("save_notes", ""),
            reference_month=base_1m["reference_month"],
            shocks_json=shocks,
            result_1m_json={"p10": shock_1m["p10"], "p50": shock_1m["p50"], "p90": shock_1m["p90"]},
            result_3m_json={"p10": shock_3m["p10"], "p50": shock_3m["p50"], "p90": shock_3m["p90"]},
        )
        messages.success(request, f"Saved scenario '{name}'.")

    # Compute landed impact on Hay Point -> Gangavaram Capesize at 1M
    route = Route.objects.filter(load_port__code="hay-point", discharge_port__code="gangavaram").select_related("load_port", "discharge_port").first()
    vessel = VesselClass.objects.filter(code="cape").first()
    base_landed = base_landed_inr = shock_landed = shock_landed_inr = shock_vlsfo = 0.0
    if route and vessel:
        dem_days, _ = demurrage_days_for_month(11, assumption.normal_demurrage_days, assumption.monsoon_demurrage_days, assumption.cyclone_demurrage_days)
        common = dict(
            distance_nm=route.distance_nm,
            cargo_tonnes=vessel.default_cargo_tonnes,
            speed_kn=vessel.speed_kn,
            consumption_sea_t_day=vessel.consumption_sea_t_day,
            consumption_port_t_day=vessel.consumption_port_t_day,
            tce_ratio_to_bdi=vessel.tce_ratio_to_bdi,
            port_cost_usd=vessel.default_port_cost_usd,
            canal_cost_usd=route.canal_cost_usd,
            port_days=route.load_port.base_port_days + route.discharge_port.base_port_days,
            port_handling_usd_mt=route.discharge_port.port_handling_usd_mt,
            vlsfo_brent_ratio=assumption.vlsfo_brent_ratio,
            insurance_pct=assumption.insurance_pct,
            expected_demurrage_days=dem_days,
            demurrage_rate_usd_day=assumption.demurrage_rate_cape_usd,
        )
        fob_base = route.load_port.default_fob_usd_mt or 215.0
        fob_shock = fob_base * (1.0 + shocks["coal_pct"] / 100.0)
        brent_shock = brent_now * (1.0 + shocks["brent_pct"] / 100.0)
        fx_shock = usd_inr_now * (1.0 + shocks["usd_inr_pct"] / 100.0)
        res_base = calculate_voyage_economics(VoyageInputs(bdi=base_1m["p50"], brent_usd_bbl=brent_now, usd_inr=usd_inr_now, fob_usd_mt=fob_base, **common))
        res_shock = calculate_voyage_economics(VoyageInputs(bdi=shock_1m["p50"], brent_usd_bbl=brent_shock, usd_inr=fx_shock, fob_usd_mt=fob_shock, **common))
        base_landed, base_landed_inr = res_base.landed_usd_mt, res_base.landed_inr_mt
        shock_landed, shock_landed_inr, shock_vlsfo = res_shock.landed_usd_mt, res_shock.landed_inr_mt, res_shock.vlsfo_usd_mt

    chart_payload = {
        "labels": ["Current (Actual)", "t+1M", "t+3M"],
        "baseline": [bdi_now, base_1m["p50"], base_3m["p50"]],
        "shocked": [bdi_now, shock_1m["p50"], shock_3m["p50"]],
    }

    return render(
        request,
        "scenarios/index.html",
        {
            "nav_active": "scenarios",
            "form": form,
            "base_1m": base_1m,
            "base_3m": base_3m,
            "shock_1m": shock_1m,
            "shock_3m": shock_3m,
            "diff_1m": round(shock_1m["p50"] - base_1m["p50"], 1),
            "diff_3m": round(shock_3m["p50"] - base_3m["p50"], 1),
            "base_landed": base_landed,
            "base_landed_inr": base_landed_inr,
            "shock_landed": shock_landed,
            "shock_landed_inr": shock_landed_inr,
            "shock_vlsfo": shock_vlsfo,
            "diff_landed": round(shock_landed - base_landed, 2),
            "chart_payload": chart_payload,
            "saved_scenarios": Scenario.objects.order_by("-created_at")[:25],
        },
    )


@require_GET
def scenario_compare_view(request: HttpRequest) -> HttpResponse:
    raw_ids = request.GET.getlist("ids")[:3]
    scenarios = list(Scenario.objects.filter(id__in=raw_ids).order_by("-created_at"))
    return render(
        request,
        "scenarios/compare.html",
        {
            "nav_active": "scenarios",
            "scenarios": scenarios,
        },
    )

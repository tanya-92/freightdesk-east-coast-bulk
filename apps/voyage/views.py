"""Views for Voyage & Landed Cost Calculator with draft constraint validation."""
from __future__ import annotations

import json

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from apps.forecasting.services import run_live_forecast
from apps.market.models import MonthlyObservation
from apps.voyage.calc import (
    VoyageInputs,
    calculate_voyage_economics,
    demurrage_days_for_month,
    validate_port_vessel_compatibility,
)
from apps.voyage.forms import VoyageCalculatorForm
from apps.voyage.models import Assumption, Port, Route, VesselClass


def _dem_rate(assumption: Assumption, vessel_code: str) -> float:
    return {
        "cape": assumption.demurrage_rate_cape_usd,
        "panamax": assumption.demurrage_rate_panamax_usd,
        "supramax": assumption.demurrage_rate_supramax_usd,
        "handy": assumption.demurrage_rate_handy_usd,
    }.get(vessel_code, assumption.demurrage_rate_panamax_usd)


def _compute_port_comparison(
    load_port: Port,
    preferred_vessel: VesselClass,
    assumption: Assumption,
    bdi_val: float,
    brent_val: float,
    usd_inr_val: float,
    fob_val: float,
    arrival_month: int,
    positioning_factor: float,
    tce_override: float | None,
    vlsfo_override: float | None,
    port_cost_override: float | None,
) -> list[dict]:
    discharge_ports = Port.objects.filter(side=Port.SIDE_DISCHARGE).select_related("max_vessel_class").order_by("draft_m")
    routes = {
        r.discharge_port_id: r
        for r in Route.objects.filter(load_port=load_port).select_related("discharge_port")
    }
    dem_days, weather_label = demurrage_days_for_month(
        arrival_month,
        assumption.normal_demurrage_days,
        assumption.monsoon_demurrage_days,
        assumption.cyclone_demurrage_days,
    )

    rows = []
    for dp in discharge_ports:
        route = routes.get(dp.id)
        if not route:
            continue
        is_ok, note, eff_cargo, lightering = validate_port_vessel_compatibility(
            discharge_port_code=dp.code,
            discharge_draft_m=dp.draft_m,
            discharge_max_rank=dp.max_vessel_class.rank_order,
            discharge_max_cargo=dp.max_cargo_tonnes,
            vessel_code=preferred_vessel.code,
            vessel_rank=preferred_vessel.rank_order,
            vessel_draft_m=preferred_vessel.draft_required_m,
            vessel_default_cargo=preferred_vessel.default_cargo_tonnes,
        )
        if not is_ok:
            rows.append({
                "port": dp,
                "route": route,
                "allowed": False,
                "vessel_used": preferred_vessel.name,
                "reason": note,
                "result": None,
                "weather_label": weather_label,
            })
            continue

        res = calculate_voyage_economics(
            VoyageInputs(
                bdi=bdi_val,
                brent_usd_bbl=brent_val,
                usd_inr=usd_inr_val,
                distance_nm=route.distance_nm,
                cargo_tonnes=eff_cargo,
                fob_usd_mt=fob_val,
                speed_kn=preferred_vessel.speed_kn,
                consumption_sea_t_day=preferred_vessel.consumption_sea_t_day,
                consumption_port_t_day=preferred_vessel.consumption_port_t_day,
                tce_ratio_to_bdi=preferred_vessel.tce_ratio_to_bdi,
                port_cost_usd=port_cost_override or preferred_vessel.default_port_cost_usd,
                canal_cost_usd=route.canal_cost_usd,
                port_days=load_port.base_port_days + dp.base_port_days,
                port_handling_usd_mt=dp.port_handling_usd_mt,
                vlsfo_brent_ratio=assumption.vlsfo_brent_ratio,
                insurance_pct=assumption.insurance_pct,
                expected_demurrage_days=dem_days,
                demurrage_rate_usd_day=_dem_rate(assumption, preferred_vessel.code),
                positioning_factor=positioning_factor,
                lightering_usd_mt=lightering,
                tce_override_usd_day=tce_override,
                vlsfo_override_usd_mt=vlsfo_override,
            )
        )
        rows.append({
            "port": dp,
            "route": route,
            "allowed": True,
            "vessel_used": preferred_vessel.name,
            "cargo_tonnes": int(eff_cargo),
            "reason": note,
            "result": res,
            "weather_label": weather_label,
        })
    return rows


@require_http_methods(["GET", "POST"])
def voyage_view(request: HttpRequest) -> HttpResponse:
    assumption = Assumption.objects.filter(key="default").first() or Assumption.objects.create(key="default")
    latest = MonthlyObservation.objects.order_by("-month").first()
    bdi_actual = float(latest.bdi) if latest else 2714.0
    brent_val = float(latest.brent_usd_bbl) if latest else 123.9
    usd_inr_val = float(latest.usd_inr) if latest else 95.5

    fc_1m = run_live_forecast(horizon=1)
    fc_3m = run_live_forecast(horizon=3)

    default_lp = Port.objects.filter(code="hay-point").first() or Port.objects.filter(side=Port.SIDE_LOAD).first()
    default_dp = Port.objects.filter(code="paradip").first() or Port.objects.filter(side=Port.SIDE_DISCHARGE).first()
    default_vc = VesselClass.objects.filter(code="cape").first() or VesselClass.objects.first()

    initial = {
        "load_port": default_lp.id if default_lp else None,
        "discharge_port": default_dp.id if default_dp else None,
        "vessel_class": default_vc.id if default_vc else None,
        "cargo_tonnes": 135000,
        "fob_usd_mt": default_lp.default_fob_usd_mt if default_lp else 215.0,
        "arrival_month": 11,
        "bdi_source": "actual",
        "positioning_factor": 1.0,
    }

    if request.method == "POST" and not request.POST.get("reset_defaults"):
        form = VoyageCalculatorForm(request.POST)
    else:
        form = VoyageCalculatorForm(initial=initial)

    calc_result = None
    comparison_rows = []
    selected_route = None
    eff_cargo = None
    compat_note = ""
    weather_label = ""
    dem_days = assumption.normal_demurrage_days
    bdi_used = bdi_actual
    bdi_label = "Latest Actual"
    is_valid = form.is_valid() if form.is_bound else True

    if is_valid:
        cd = form.cleaned_data if form.is_bound else {
            "load_port": default_lp,
            "discharge_port": default_dp,
            "vessel_class": default_vc,
            "cargo_tonnes": 135000,
            "fob_usd_mt": default_lp.default_fob_usd_mt if default_lp else 215.0,
            "arrival_month": 11,
            "bdi_source": "actual",
            "custom_bdi": None,
            "tce_override_usd_day": None,
            "vlsfo_override_usd_mt": None,
            "positioning_factor": 1.0,
            "port_cost_override_usd": None,
        }
        lp: Port = cd["load_port"]
        dp: Port = cd["discharge_port"]
        vc: VesselClass = cd["vessel_class"]
        bdi_src = cd["bdi_source"]

        if bdi_src == "fc_1m" and fc_1m.get("available"):
            bdi_used = float(fc_1m["p50"])
            bdi_label = "1M Forecast (P50)"
        elif bdi_src == "fc_3m" and fc_3m.get("available"):
            bdi_used = float(fc_3m["p50"])
            bdi_label = "3M Forecast (P50)"
        elif bdi_src == "custom" and cd.get("custom_bdi"):
            bdi_used = float(cd["custom_bdi"])
            bdi_label = "Manual Input"
        else:
            bdi_used = bdi_actual
            bdi_label = "Latest Actual"

        selected_route = Route.objects.filter(load_port=lp, discharge_port=dp).first()
        ok, compat_note, eff_cargo, lightering = validate_port_vessel_compatibility(
            discharge_port_code=dp.code,
            discharge_draft_m=dp.draft_m,
            discharge_max_rank=dp.max_vessel_class.rank_order,
            discharge_max_cargo=dp.max_cargo_tonnes,
            vessel_code=vc.code,
            vessel_rank=vc.rank_order,
            vessel_draft_m=vc.draft_required_m,
            vessel_default_cargo=vc.default_cargo_tonnes,
            requested_cargo_tonnes=cd.get("cargo_tonnes"),
        )
        pos_factor = float(cd.get("positioning_factor") or 1.0)
        arrival_m = int(cd.get("arrival_month") or 11)
        dem_days, weather_label = demurrage_days_for_month(
            arrival_m,
            assumption.normal_demurrage_days,
            assumption.monsoon_demurrage_days,
            assumption.cyclone_demurrage_days,
        )

        if ok and selected_route:
            calc_result = calculate_voyage_economics(
                VoyageInputs(
                    bdi=bdi_used,
                    brent_usd_bbl=brent_val,
                    usd_inr=usd_inr_val,
                    distance_nm=selected_route.distance_nm,
                    cargo_tonnes=eff_cargo,
                    fob_usd_mt=float(cd["fob_usd_mt"]),
                    speed_kn=vc.speed_kn,
                    consumption_sea_t_day=vc.consumption_sea_t_day,
                    consumption_port_t_day=vc.consumption_port_t_day,
                    tce_ratio_to_bdi=vc.tce_ratio_to_bdi,
                    port_cost_usd=float(cd.get("port_cost_override_usd") or vc.default_port_cost_usd),
                    canal_cost_usd=selected_route.canal_cost_usd,
                    port_days=lp.base_port_days + dp.base_port_days,
                    port_handling_usd_mt=dp.port_handling_usd_mt,
                    vlsfo_brent_ratio=assumption.vlsfo_brent_ratio,
                    insurance_pct=assumption.insurance_pct,
                    expected_demurrage_days=dem_days,
                    demurrage_rate_usd_day=_dem_rate(assumption, vc.code),
                    positioning_factor=pos_factor,
                    lightering_usd_mt=lightering,
                    tce_override_usd_day=cd.get("tce_override_usd_day"),
                    vlsfo_override_usd_mt=cd.get("vlsfo_override_usd_mt"),
                )
            )
            comparison_rows = _compute_port_comparison(
                load_port=lp,
                preferred_vessel=vc,
                assumption=assumption,
                bdi_val=bdi_used,
                brent_val=brent_val,
                usd_inr_val=usd_inr_val,
                fob_val=float(cd["fob_usd_mt"]),
                arrival_month=arrival_m,
                positioning_factor=pos_factor,
                tce_override=cd.get("tce_override_usd_day"),
                vlsfo_override=cd.get("vlsfo_override_usd_mt"),
                port_cost_override=cd.get("port_cost_override_usd"),
            )

    # Port draft map & load FOB map for client-side dynamic draft blocking/tooltips
    port_caps = {
        str(p.id): {
            "name": p.name,
            "draft_m": p.draft_m,
            "max_rank": p.max_vessel_class.rank_order,
            "max_vessel_name": p.max_vessel_class.name,
            "max_cargo": p.max_cargo_tonnes,
        }
        for p in Port.objects.filter(side=Port.SIDE_DISCHARGE).select_related("max_vessel_class")
    }
    vessel_caps = {
        str(v.id): {
            "name": v.name,
            "rank": v.rank_order,
            "draft_m": v.draft_required_m,
            "default_cargo": v.default_cargo_tonnes,
        }
        for v in VesselClass.objects.all()
    }
    load_fobs = {
        str(p.id): p.default_fob_usd_mt or 215.0
        for p in Port.objects.filter(side=Port.SIDE_LOAD)
    }

    ctx = {
        "nav_active": "voyage",
        "form": form,
        "assumption": assumption,
        "calc_result": calc_result,
        "comparison_rows": comparison_rows,
        "selected_route": selected_route,
        "eff_cargo": eff_cargo,
        "compat_note": compat_note,
        "weather_label": weather_label,
        "dem_days": dem_days,
        "bdi_used": bdi_used,
        "bdi_label": bdi_label,
        "brent_val": brent_val,
        "usd_inr_val": usd_inr_val,
        "port_caps": port_caps,
        "vessel_caps": vessel_caps,
        "load_fobs": load_fobs,
    }

    if request.headers.get("HX-Request") == "true":
        return render(request, "voyage/_voyage_htmx_bundle.html", ctx)
    return render(request, "voyage/index.html", ctx)

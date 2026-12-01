"""Core navigation, preference cookies, and JSON data endpoints."""
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.views.decorators.http import require_GET, require_POST

from apps.forecasting.services import run_live_forecast
from apps.market.models import MonthlyObservation


@require_POST
def toggle_theme(request: HttpRequest) -> HttpResponse:
    current = request.COOKIES.get("freightdesk_theme", "light")
    nxt = "dark" if current != "dark" else "light"
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER") or "/"
    resp = redirect(next_url)
    resp.set_cookie("freightdesk_theme", nxt, max_age=365 * 24 * 3600, samesite="Lax")
    return resp


@require_POST
def set_preferences(request: HttpRequest) -> HttpResponse:
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER") or "/"
    resp = redirect(next_url)
    horizon = request.POST.get("horizon")
    if horizon in ("1", "3"):
        resp.set_cookie("freightdesk_horizon", horizon, max_age=90 * 24 * 3600, samesite="Lax")
    currency = request.POST.get("currency", "").upper()
    if currency in ("USD", "INR"):
        resp.set_cookie("freightdesk_currency", currency, max_age=90 * 24 * 3600, samesite="Lax")
    return resp


@require_GET
def api_forecast_json(request: HttpRequest) -> JsonResponse:
    try:
        horizon = int(request.GET.get("horizon", 1))
    except ValueError:
        horizon = 1
    horizon = 3 if horizon == 3 else 1
    fc = run_live_forecast(horizon=horizon)
    fc_serializable = dict(fc)
    if fc_serializable.get("reference_month"):
        fc_serializable["reference_month"] = str(fc_serializable["reference_month"])
    return JsonResponse(fc_serializable)


@require_GET
def api_history_json(request: HttpRequest) -> JsonResponse:
    rows = list(
        MonthlyObservation.objects.order_by("month").values(
            "month",
            "bdi",
            "log_bdi",
            "brent_usd_bbl",
            "usd_inr",
            "coal_aus_usd_mt",
            "iron_ore_usd_mt",
            "monsoon",
            "is_live_inference",
        )
    )
    for r in rows:
        r["month"] = r["month"].isoformat()
    return JsonResponse({"count": len(rows), "observations": rows})

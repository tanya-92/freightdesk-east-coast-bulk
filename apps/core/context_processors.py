"""Global template context processor for FreightDesk."""
from django.db.utils import OperationalError, ProgrammingError


def desk_globals(request):
    theme = request.COOKIES.get("freightdesk_theme", "light")
    if theme not in ("light", "dark"):
        theme = "light"

    try:
        horizon = int(request.GET.get("horizon") or request.COOKIES.get("freightdesk_horizon") or 1)
    except (TypeError, ValueError):
        horizon = 1
    if horizon not in (1, 3):
        horizon = 1

    currency = (request.GET.get("currency") or request.COOKIES.get("freightdesk_currency") or "USD").upper()
    if currency not in ("USD", "INR"):
        currency = "USD"

    data_as_of = None
    latest_bdi = None
    latest_usd_inr = None
    latest_brent = None
    model_trained_at = None
    missing_live_drivers = []

    try:
        from apps.market.models import MonthlyObservation
        from apps.forecasting.models import TrainedModel

        latest_obs = MonthlyObservation.objects.order_by("-month").first()
        if latest_obs:
            data_as_of = latest_obs.month
            latest_bdi = latest_obs.bdi
            latest_usd_inr = latest_obs.usd_inr
            latest_brent = latest_obs.brent_usd_bbl
            driver_labels = [
                ("coal_aus_usd_mt", "Australian coal"),
                ("iron_ore_usd_mt", "Iron ore"),
                ("wheat_usd_mt", "Wheat"),
                ("maize_usd_mt", "Maize"),
                ("natgas_eu_usd_mmbtu", "EU natural gas"),
            ]
            for field, label in driver_labels:
                if getattr(latest_obs, field) is None:
                    missing_live_drivers.append(label)

        latest_model = (
            TrainedModel.objects.filter(is_active=True, model_type="ensemble")
            .order_by("-trained_at")
            .first()
        )
        if not latest_model:
            latest_model = TrainedModel.objects.filter(is_active=True).order_by("-trained_at").first()
        if latest_model:
            model_trained_at = latest_model.trained_at
    except (OperationalError, ProgrammingError):
        pass

    return {
        "ui_theme": theme,
        "ui_horizon": horizon,
        "ui_currency": currency,
        "data_as_of": data_as_of,
        "latest_bdi": latest_bdi,
        "latest_usd_inr": latest_usd_inr,
        "latest_brent": latest_brent,
        "model_trained_at": model_trained_at,
        "missing_live_drivers": missing_live_drivers,
    }

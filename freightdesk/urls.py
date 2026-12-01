"""Root URL configuration for FreightDesk."""
from django.contrib import admin
from django.urls import path

from apps.core import views as core_views
from apps.forecasting import views as forecasting_views
from apps.market import views as market_views
from apps.strategy import views as strategy_views
from apps.voyage import views as voyage_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("theme/", core_views.toggle_theme, name="toggle_theme"),
    path("preferences/", core_views.set_preferences, name="set_preferences"),
    path("api/forecast.json", core_views.api_forecast_json, name="api_forecast_json"),
    path("api/history.json", core_views.api_history_json, name="api_history_json"),
    path("", strategy_views.desk_view, name="desk"),
    path("voyage/", voyage_views.voyage_view, name="voyage"),
    path("strategy/", strategy_views.strategy_view, name="strategy"),
    path("procurement/", strategy_views.procurement_view, name="procurement"),
    path("procurement/cell/<slug:cargo_slug>/<str:month_iso>/", strategy_views.procurement_cell_view, name="procurement_cell"),
    path("scenarios/", strategy_views.scenarios_view, name="scenarios"),
    path("scenarios/compare/", strategy_views.scenario_compare_view, name="scenario_compare"),
    path("model/", forecasting_views.model_validation_view, name="model"),
    path("data/", market_views.data_view, name="data"),
    path("data/export.csv", market_views.data_export_csv, name="data_export_csv"),
    path("data/retrain/", market_views.trigger_retrain_view, name="data_retrain"),
]

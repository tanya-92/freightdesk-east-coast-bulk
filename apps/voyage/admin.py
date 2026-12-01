from django.contrib import admin
from .models import Assumption, Port, Route, VesselClass


@admin.register(VesselClass)
class VesselClassAdmin(admin.ModelAdmin):
    list_display = ("name", "dwt", "default_cargo_tonnes", "speed_kn", "tce_ratio_to_bdi", "draft_required_m")
    ordering = ("rank_order",)


@admin.register(Port)
class PortAdmin(admin.ModelAdmin):
    list_display = ("name", "country", "side", "draft_m", "max_vessel_class", "max_cargo_tonnes", "port_handling_usd_mt")
    list_filter = ("side", "country")
    search_fields = ("name", "code")


@admin.register(Route)
class RouteAdmin(admin.ModelAdmin):
    list_display = ("load_port", "discharge_port", "cargo_type", "distance_nm", "canal_cost_usd", "is_active")
    list_filter = ("cargo_type", "is_active")


@admin.register(Assumption)
class AssumptionAdmin(admin.ModelAdmin):
    list_display = ("key", "vlsfo_brent_ratio", "insurance_pct", "monsoon_demurrage_days", "cyclone_demurrage_days", "updated_at")

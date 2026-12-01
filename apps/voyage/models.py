from django.db import models


class VesselClass(models.Model):
    """Dry-bulk vessel class specifications and TCE calibration."""

    code = models.SlugField(max_length=24, unique=True)
    name = models.CharField(max_length=64)
    dwt = models.IntegerField()
    default_cargo_tonnes = models.IntegerField()
    speed_kn = models.FloatField()
    consumption_sea_t_day = models.FloatField()
    consumption_port_t_day = models.FloatField(default=3.0)
    tce_ratio_to_bdi = models.FloatField(
        help_text="Calibrated multiplier mapping BDI index points to daily TCE (USD/day)."
    )
    default_port_cost_usd = models.FloatField(default=180000.0)
    draft_required_m = models.FloatField()
    rank_order = models.IntegerField(default=1)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["rank_order"]

    def __str__(self) -> str:
        return f"{self.name} ({self.dwt:,} DWT)"


class Port(models.Model):
    """Load or East Coast India discharge port with draft constraints."""

    SIDE_LOAD = "load"
    SIDE_DISCHARGE = "discharge"
    SIDE_CHOICES = [
        (SIDE_LOAD, "Load Port"),
        (SIDE_DISCHARGE, "Discharge Port (East Coast India)"),
    ]

    code = models.SlugField(max_length=32, unique=True)
    name = models.CharField(max_length=64)
    country = models.CharField(max_length=64)
    side = models.CharField(max_length=16, choices=SIDE_CHOICES, db_index=True)
    draft_m = models.FloatField()
    max_vessel_class = models.ForeignKey(
        VesselClass,
        on_delete=models.PROTECT,
        related_name="ports_capped",
    )
    max_cargo_tonnes = models.IntegerField(null=True, blank=True)
    default_cargo_type = models.CharField(max_length=32, blank=True)
    default_fob_usd_mt = models.FloatField(null=True, blank=True)
    port_handling_usd_mt = models.FloatField(default=6.5)
    base_port_days = models.FloatField(default=5.0)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["side", "name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.country})"


class Route(models.Model):
    """Maritime trade lane linking overseas load port to East Coast India discharge port."""

    CARGO_COKING_COAL = "coking_coal"
    CARGO_THERMAL_COAL = "thermal_coal"
    CARGO_LIMESTONE = "limestone"
    CARGO_CHOICES = [
        (CARGO_COKING_COAL, "Coking Coal"),
        (CARGO_THERMAL_COAL, "Thermal Coal"),
        (CARGO_LIMESTONE, "Limestone"),
    ]

    load_port = models.ForeignKey(Port, on_delete=models.CASCADE, related_name="outbound_routes")
    discharge_port = models.ForeignKey(Port, on_delete=models.CASCADE, related_name="inbound_routes")
    cargo_type = models.CharField(max_length=32, choices=CARGO_CHOICES)
    distance_nm = models.IntegerField()
    canal_cost_usd = models.FloatField(default=0.0)
    is_active = models.BooleanField(default=True)

    class Meta:
        unique_together = [("load_port", "discharge_port", "cargo_type")]
        ordering = ["load_port__name", "discharge_port__name"]

    def __str__(self) -> str:
        return f"{self.load_port.name} -> {self.discharge_port.name} ({self.get_cargo_type_display()})"


class Assumption(models.Model):
    """Editable domain assumptions for bunker conversion, insurance, and East Coast weather risk."""

    key = models.CharField(max_length=32, unique=True, default="default")
    vlsfo_brent_ratio = models.FloatField(default=7.25)
    insurance_pct = models.FloatField(default=0.15)
    normal_demurrage_days = models.FloatField(default=1.5)
    monsoon_demurrage_days = models.FloatField(default=3.5)
    cyclone_demurrage_days = models.FloatField(default=4.5)
    demurrage_rate_cape_usd = models.FloatField(default=24000.0)
    demurrage_rate_panamax_usd = models.FloatField(default=15500.0)
    demurrage_rate_supramax_usd = models.FloatField(default=13500.0)
    demurrage_rate_handy_usd = models.FloatField(default=11000.0)
    calibration_note = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Domain Assumptions ({self.key})"

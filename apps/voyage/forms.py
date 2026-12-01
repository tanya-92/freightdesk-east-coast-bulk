"""Validated Django Forms for Voyage & Landed Cost Calculator."""
from __future__ import annotations

from django import forms
from apps.voyage.models import Port, VesselClass


class VoyageCalculatorForm(forms.Form):
    BDI_SOURCE_CHOICES = [
        ("actual", "Latest Actual BDI"),
        ("fc_1m", "1M Ensemble Forecast (P50)"),
        ("fc_3m", "3M Ensemble Forecast (P50)"),
        ("custom", "Manual BDI Input"),
    ]
    MONTH_CHOICES = [
        (1, "Jan (Fair Weather)"),
        (2, "Feb (Fair Weather)"),
        (3, "Mar (Fair Weather)"),
        (4, "Apr (Fair Weather)"),
        (5, "May (Pre-Monsoon)"),
        (6, "Jun (SW Monsoon)"),
        (7, "Jul (SW Monsoon)"),
        (8, "Aug (SW Monsoon)"),
        (9, "Sep (SW Monsoon)"),
        (10, "Oct (Cyclone Window)"),
        (11, "Nov (Cyclone Window)"),
        (12, "Dec (Cyclone Window)"),
    ]

    load_port = forms.ModelChoiceField(
        queryset=Port.objects.filter(side=Port.SIDE_LOAD).order_by("name"),
        empty_label=None,
    )
    discharge_port = forms.ModelChoiceField(
        queryset=Port.objects.filter(side=Port.SIDE_DISCHARGE).select_related("max_vessel_class").order_by("name"),
        empty_label=None,
    )
    vessel_class = forms.ModelChoiceField(
        queryset=VesselClass.objects.order_by("rank_order"),
        empty_label=None,
    )
    cargo_tonnes = forms.FloatField(
        required=False,
        min_value=1000.0,
        max_value=220000.0,
        help_text="Leave blank for vessel default / port draft cap.",
    )
    fob_usd_mt = forms.FloatField(
        min_value=5.0,
        max_value=600.0,
        help_text="Cargo FOB price at load port (USD/mt).",
    )
    arrival_month = forms.TypedChoiceField(
        choices=MONTH_CHOICES,
        coerce=int,
        initial=11,
        label="Discharge Arrival Month",
    )
    bdi_source = forms.ChoiceField(choices=BDI_SOURCE_CHOICES, initial="actual")
    custom_bdi = forms.FloatField(required=False, min_value=200.0, max_value=15000.0)

    # Collapsible Assumptions Overrides
    tce_override_usd_day = forms.FloatField(required=False, min_value=1000.0, max_value=200000.0)
    vlsfo_override_usd_mt = forms.FloatField(required=False, min_value=100.0, max_value=2500.0)
    positioning_factor = forms.FloatField(
        required=False,
        min_value=1.0,
        max_value=2.2,
        initial=1.0,
        help_text="1.0 = one-way laden days; 1.75-1.90 = round-trip ballast equivalent.",
    )
    port_cost_override_usd = forms.FloatField(required=False, min_value=10000.0, max_value=1500000.0)

    def clean(self):
        cleaned = super().clean()
        dp: Port | None = cleaned.get("discharge_port")
        vc: VesselClass | None = cleaned.get("vessel_class")
        bdi_src = cleaned.get("bdi_source")
        custom_bdi = cleaned.get("custom_bdi")

        if dp and vc and vc.rank_order > dp.max_vessel_class.rank_order:
            self.add_error(
                "vessel_class",
                f"{vc.name} exceeds {dp.name}'s maximum permitted vessel class "
                f"({dp.max_vessel_class.name}; berth draft {dp.draft_m:.1f}m vs vessel {vc.draft_required_m:.1f}m).",
            )

        if bdi_src == "custom" and (custom_bdi is None or custom_bdi <= 0):
            self.add_error("custom_bdi", "Enter a custom BDI index value when Manual BDI Input is selected.")

        return cleaned

"""Validated Django forms for Charter Strategy and Scenario Simulation."""
from __future__ import annotations

from django import forms
from apps.voyage.models import Route, VesselClass


class StrategyForm(forms.Form):
    route = forms.ModelChoiceField(
        queryset=Route.objects.filter(is_active=True).select_related("load_port", "discharge_port"),
        empty_label=None,
    )
    vessel_class = forms.ModelChoiceField(
        queryset=VesselClass.objects.order_by("rank_order"),
        empty_label=None,
    )
    cargo_tonnes = forms.FloatField(min_value=5000.0, max_value=200000.0)
    fob_usd_mt = forms.FloatField(min_value=5.0, max_value=600.0)
    fixed_period_tce_usd_day = forms.FloatField(min_value=2000.0, max_value=150000.0)
    supplier_cfr_quote_usd_mt = forms.FloatField(min_value=10.0, max_value=700.0)
    shipments_per_month = forms.FloatField(min_value=0.5, max_value=8.0, initial=1.0)

    def clean(self):
        cleaned = super().clean()
        r: Route | None = cleaned.get("route")
        vc: VesselClass | None = cleaned.get("vessel_class")
        if r and vc and vc.rank_order > r.discharge_port.max_vessel_class.rank_order:
            self.add_error(
                "vessel_class",
                f"{vc.name} exceeds {r.discharge_port.name}'s draft cap ({r.discharge_port.draft_m:.1f}m).",
            )
        return cleaned


class ScenarioShockForm(forms.Form):
    MONSOON_CHOICES = [
        ("auto", "Calendar Default"),
        ("on", "Force Monsoon On"),
        ("off", "Force Monsoon Off"),
    ]
    brent_pct = forms.FloatField(min_value=-60.0, max_value=120.0, initial=0.0, label="Brent Crude Shock (%)")
    usd_inr_pct = forms.FloatField(min_value=-25.0, max_value=35.0, initial=0.0, label="USD/INR FX Shock (%)")
    coal_pct = forms.FloatField(min_value=-60.0, max_value=120.0, initial=0.0, label="Australian Coal Shock (%)")
    iron_ore_pct = forms.FloatField(min_value=-60.0, max_value=120.0, initial=0.0, label="Iron Ore Price Shock (%)")
    wheat_pct = forms.FloatField(min_value=-50.0, max_value=80.0, initial=0.0, label="Wheat Price Shock (%)")
    natgas_pct = forms.FloatField(min_value=-60.0, max_value=150.0, initial=0.0, label="EU Natural Gas Shock (%)")
    monsoon = forms.ChoiceField(choices=MONSOON_CHOICES, initial="auto", label="Monsoon Window")

    save_name = forms.CharField(required=False, max_length=120, label="Scenario Name")
    save_notes = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}), label="Notes")

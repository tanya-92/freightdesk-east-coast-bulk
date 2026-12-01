"""Validated form for adding or updating a monthly market observation."""
from __future__ import annotations

from datetime import date
from django import forms


class MonthlyObservationForm(forms.Form):
    month = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}),
        help_text="Use the 1st of the month (e.g. 2026-10-01).",
    )
    bdi = forms.FloatField(min_value=100.0, max_value=20000.0, label="Baltic Dry Index (pts)")
    brent_usd_bbl = forms.FloatField(min_value=5.0, max_value=300.0, label="Brent Crude ($/bbl)")
    usd_inr = forms.FloatField(min_value=30.0, max_value=150.0, label="USD / INR Exchange Rate")
    coal_aus_usd_mt = forms.FloatField(required=False, min_value=10.0, max_value=800.0, label="Australian Coal ($/mt)")
    iron_ore_usd_mt = forms.FloatField(required=False, min_value=5.0, max_value=500.0, label="Iron Ore ($/mt)")
    wheat_usd_mt = forms.FloatField(required=False, min_value=40.0, max_value=900.0, label="Wheat ($/mt)")
    maize_usd_mt = forms.FloatField(required=False, min_value=40.0, max_value=700.0, label="Maize ($/mt)")
    natgas_eu_usd_mmbtu = forms.FloatField(required=False, min_value=0.5, max_value=150.0, label="EU NatGas ($/mmbtu)")

    def clean_month(self) -> date:
        d = self.cleaned_data["month"]
        return date(d.year, d.month, 1)

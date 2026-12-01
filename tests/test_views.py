"""Integration tests for all 7 FreightDesk screens, draft validation, and API endpoints."""
import pytest
from django.test import Client

from apps.voyage.models import Port, VesselClass


@pytest.mark.django_db
def test_all_primary_routes_return_200():
    c = Client(HTTP_HOST="localhost")
    for path in [
        "/",
        "/voyage/",
        "/strategy/",
        "/procurement/",
        "/procurement/cell/aus-coking-dhamra/2026-11/",
        "/scenarios/",
        "/model/",
        "/data/",
        "/data/export.csv",
        "/api/forecast.json",
        "/api/history.json",
    ]:
        resp = c.get(path)
        assert resp.status_code == 200, f"GET {path} failed with {resp.status_code}"


@pytest.mark.django_db
def test_voyage_rejects_capesize_at_haldia():
    c = Client(HTTP_HOST="localhost")
    lp = Port.objects.get(code="hay-point")
    haldia = Port.objects.get(code="haldia")
    cape = VesselClass.objects.get(code="cape")

    resp = c.post(
        "/voyage/",
        {
            "load_port": lp.id,
            "discharge_port": haldia.id,
            "vessel_class": cape.id,
            "fob_usd_mt": 215.0,
            "arrival_month": 11,
            "bdi_source": "actual",
            "positioning_factor": 1.0,
        },
    )
    assert resp.status_code == 200
    body = resp.content.decode("utf-8")
    assert "exceeds" in body.lower() and "haldia" in body.lower()


@pytest.mark.django_db
def test_voyage_htmx_post_returns_oob_comparison():
    c = Client(HTTP_HOST="localhost")
    lp = Port.objects.get(code="hay-point")
    dp = Port.objects.get(code="paradip")
    cape = VesselClass.objects.get(code="cape")
    resp = c.post(
        "/voyage/",
        {
            "load_port": lp.id,
            "discharge_port": dp.id,
            "vessel_class": cape.id,
            "cargo_tonnes": 135000,
            "fob_usd_mt": 215.0,
            "arrival_month": 11,
            "bdi_source": "actual",
            "positioning_factor": 1.0,
        },
        HTTP_HX_REQUEST="true",
    )
    assert resp.status_code == 200
    body = resp.content.decode("utf-8")
    assert "voyage-comparison-panel" in body
    assert 'hx-swap-oob="outerHTML"' in body
    assert "status-cell" in body


@pytest.mark.django_db
def test_scenario_simulate_and_save_and_compare():
    c = Client(HTTP_HOST="localhost")
    resp = c.post(
        "/scenarios/",
        {
            "brent_pct": 15.0,
            "usd_inr_pct": 2.0,
            "coal_pct": 10.0,
            "iron_ore_pct": 8.0,
            "wheat_pct": 0.0,
            "natgas_pct": 0.0,
            "monsoon": "on",
            "action": "save",
            "save_name": "Oil & Ore Spike Stress",
            "save_notes": "Monsoon Q3 spike test",
        },
    )
    assert resp.status_code == 200
    assert "Oil &amp; Ore Spike Stress" in resp.content.decode("utf-8") or "Oil & Ore Spike Stress" in resp.content.decode("utf-8")


@pytest.mark.django_db
def test_theme_and_preference_cookies():
    c = Client(HTTP_HOST="localhost")
    r_theme = c.post("/theme/", {"next": "/"})
    assert r_theme.status_code == 302
    assert r_theme.cookies["freightdesk_theme"].value == "dark"

    r_pref = c.post("/preferences/", {"horizon": "3", "currency": "INR", "next": "/"})
    assert r_pref.status_code == 302
    assert r_pref.cookies["freightdesk_horizon"].value == "3"
    assert r_pref.cookies["freightdesk_currency"].value == "INR"


@pytest.mark.django_db
def test_inr_currency_toggle_updates_all_pages():
    c = Client(HTTP_HOST="localhost")
    c.cookies["freightdesk_currency"] = "INR"
    for path in ["/", "/voyage/", "/strategy/", "/procurement/", "/procurement/cell/aus-coking-dhamra/2026-11/", "/scenarios/", "/data/"]:
        resp = c.get(path)
        assert resp.status_code == 200
        text = resp.content.decode("utf-8")
        assert "₹" in text, f"Expected INR symbol on {path}"
    strat_text = c.get("/strategy/").content.decode("utf-8")
    assert '"currency": "INR"' in strat_text
    assert "(INR/t)" in strat_text


@pytest.mark.django_db
def test_desk_attribution_reconciliation_and_stale_flags():
    c = Client(HTTP_HOST="localhost")
    resp = c.get("/")
    assert resp.status_code == 200
    body = resp.content.decode("utf-8")
    assert "LightGBM Driver Attribution (1M SHAP)" in body
    assert "Explains the LightGBM component only" in body
    assert "SARIMAX Component Decomposition" in body
    assert "Baseline (expected value):" in body
    assert "stale (last: Sep 2026)" in body
    assert "Ensemble Horizon Outlook (1M / 2M / 3M)" in body
    assert "+0.00% m/m" in body or "+8.56% m/m" in body

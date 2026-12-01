"""
Unit tests for pure voyage freight and landed cost math.

Hand-calculated Hay Point -> Paradip Capesize (partial parcel 135,000 mt) at Oct 2026 actuals:
- BDI = 2,714.0, Brent = $123.93/bbl, USD/INR = 95.52
- Route distance = 4,780 nm, speed = 13.8 kn -> sea_days = 4780 / (13.8 * 24) = 14.432367 days
- Port days = 3.5 (load) + 4.5 (discharge) = 8.0 days -> voyage_days = 22.432367 days
- TCE = 2,714 * 10.2 = $27,682.80/day -> hire_cost = 27,682.80 * 22.432367 = $620,990.73
- VLSFO = 123.93 * 7.25 = $898.4925/mt
- Bunker = (14.432367 * 54 + 8.0 * 5) * 898.4925 = 819.347826 * 898.4925 = $736,177.88
- Port cost = $265,000, Canal = $0
- Total voyage cost = 620,990.73 + 736,177.88 + 265,000 = $1,622,168.61
- Freight USD/mt = 1,622,168.61 / 135,000 = $12.01606 -> $12.02/mt
- FOB = $215.00/mt
- Insurance (0.15% of FOB + Freight) = (215 + 12.01606) * 0.0015 = $0.3405 -> $0.34/mt
- Port handling = $6.80/mt, Lightering = $0.00/mt
- Cyclone demurrage (Oct, 4.5 days * $24,000/day / 135,000 mt) = $0.80/mt
- Landed USD/mt = 215.00 + 12.0161 + 0.3405 + 6.80 + 0.80 = $234.9566 -> $234.96/mt
- Landed INR/mt = 234.9566 * 95.52 = Rs 22,443.05/mt
"""
import pytest

from apps.voyage.calc import (
    VoyageInputs,
    calculate_voyage_economics,
    demurrage_days_for_month,
    validate_port_vessel_compatibility,
)


def test_hay_point_paradip_capesize_hand_calc():
    inp = VoyageInputs(
        bdi=2714.0,
        brent_usd_bbl=123.93,
        usd_inr=95.52,
        distance_nm=4780,
        cargo_tonnes=135000,
        fob_usd_mt=215.0,
        speed_kn=13.8,
        consumption_sea_t_day=54.0,
        consumption_port_t_day=5.0,
        tce_ratio_to_bdi=10.2,
        port_cost_usd=265000.0,
        canal_cost_usd=0.0,
        port_days=8.0,
        port_handling_usd_mt=6.8,
        vlsfo_brent_ratio=7.25,
        insurance_pct=0.15,
        expected_demurrage_days=4.5,
        demurrage_rate_usd_day=24000.0,
    )
    res = calculate_voyage_economics(inp)
    assert res.sea_days == pytest.approx(14.43, abs=0.01)
    assert res.voyage_days == pytest.approx(22.43, abs=0.01)
    assert res.tce_usd_day == pytest.approx(27682.80, abs=0.05)
    assert res.vlsfo_usd_mt == pytest.approx(898.49, abs=0.05)
    assert res.freight_usd_mt == pytest.approx(12.02, abs=0.02)
    assert res.insurance_usd_mt == pytest.approx(0.34, abs=0.01)
    assert res.demurrage_risk_usd_mt == pytest.approx(0.80, abs=0.01)
    assert res.landed_usd_mt == pytest.approx(234.96, abs=0.02)
    assert res.landed_inr_mt == pytest.approx(22443.05, abs=5.0)


def test_haldia_draft_blocks_cape_and_panamax_allows_supramax_with_lightering():
    ok_cape, msg_cape, _, _ = validate_port_vessel_compatibility(
        discharge_port_code="haldia",
        discharge_draft_m=8.2,
        discharge_max_rank=2,
        discharge_max_cargo=42000,
        vessel_code="cape",
        vessel_rank=4,
        vessel_draft_m=17.5,
        vessel_default_cargo=160000,
    )
    assert not ok_cape
    assert "exceeds max permitted vessel class" in msg_cape

    ok_pmx, _, _, _ = validate_port_vessel_compatibility(
        discharge_port_code="haldia",
        discharge_draft_m=8.2,
        discharge_max_rank=2,
        discharge_max_cargo=42000,
        vessel_code="panamax",
        vessel_rank=3,
        vessel_draft_m=12.8,
        vessel_default_cargo=75000,
    )
    assert not ok_pmx

    ok_smx, note_smx, eff_cargo, lightering = validate_port_vessel_compatibility(
        discharge_port_code="haldia",
        discharge_draft_m=8.2,
        discharge_max_rank=2,
        discharge_max_cargo=42000,
        vessel_code="supramax",
        vessel_rank=2,
        vessel_draft_m=11.5,
        vessel_default_cargo=54000,
    )
    assert ok_smx
    assert eff_cargo == 42000.0
    assert lightering == 3.5
    assert "lightering" in note_smx.lower()


def test_monsoon_and_cyclone_demurrage_windows():
    assert demurrage_days_for_month(7, 1.5, 3.5, 4.5)[0] == 3.5
    assert demurrage_days_for_month(11, 1.5, 3.5, 4.5)[0] == 4.5
    assert demurrage_days_for_month(3, 1.5, 3.5, 4.5)[0] == 1.5

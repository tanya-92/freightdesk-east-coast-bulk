"""Pure-Python dry-bulk voyage freight and landed-cost calculator (zero ORM dependencies)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class VoyageInputs:
    bdi: float
    brent_usd_bbl: float
    usd_inr: float
    distance_nm: float
    cargo_tonnes: float
    fob_usd_mt: float
    speed_kn: float
    consumption_sea_t_day: float
    consumption_port_t_day: float
    tce_ratio_to_bdi: float
    port_cost_usd: float
    canal_cost_usd: float
    port_days: float
    port_handling_usd_mt: float
    vlsfo_brent_ratio: float
    insurance_pct: float
    expected_demurrage_days: float
    demurrage_rate_usd_day: float
    positioning_factor: float = 1.0
    lightering_usd_mt: float = 0.0
    tce_override_usd_day: float | None = None
    vlsfo_override_usd_mt: float | None = None


@dataclass(frozen=True)
class VoyageResult:
    tce_usd_day: float
    vlsfo_usd_mt: float
    sea_days: float
    port_days: float
    voyage_days: float
    hire_cost_usd: float
    bunker_cost_usd: float
    port_cost_usd: float
    canal_cost_usd: float
    total_voyage_cost_usd: float
    freight_usd_mt: float
    fob_usd_mt: float
    insurance_usd_mt: float
    port_handling_usd_mt: float
    lightering_usd_mt: float
    demurrage_risk_usd_mt: float
    landed_usd_mt: float
    landed_inr_mt: float
    total_parcel_usd: float
    total_parcel_inr_cr: float


def demurrage_days_for_month(
    month_num: int,
    normal_days: float,
    monsoon_days: float,
    cyclone_days: float,
) -> tuple[float, str]:
    """East Coast India weather-risk window: Jun-Sep SW Monsoon, Oct-Dec Bay of Bengal cyclone."""
    if month_num in (6, 7, 8, 9):
        return float(monsoon_days), "SW Monsoon (Jun-Sep)"
    if month_num in (10, 11, 12):
        return float(cyclone_days), "Bay of Bengal Cyclone Window (Oct-Dec)"
    return float(normal_days), "Fair Weather (Jan-May)"


def validate_port_vessel_compatibility(
    discharge_port_code: str,
    discharge_draft_m: float,
    discharge_max_rank: int,
    discharge_max_cargo: int | None,
    vessel_code: str,
    vessel_rank: int,
    vessel_draft_m: float,
    vessel_default_cargo: int,
    requested_cargo_tonnes: float | None = None,
) -> tuple[bool, str, float, float]:
    """
    Validate East Coast India port draft/class constraints.
    Returns (is_valid, reason_or_note, effective_cargo_tonnes, lightering_usd_mt).
    """
    port_names = {
        "paradip": "Paradip",
        "visakhapatnam": "Visakhapatnam",
        "gangavaram": "Gangavaram",
        "dhamra": "Dhamra",
        "haldia": "Haldia",
    }
    vessel_names = {
        "cape": "Capesize",
        "panamax": "Panamax",
        "supramax": "Supramax",
        "handy": "Handysize",
    }
    port_label = port_names.get(discharge_port_code, discharge_port_code.title())
    vessel_label = vessel_names.get(vessel_code, vessel_code.title())

    if vessel_rank > discharge_max_rank:
        return (
            False,
            f"{vessel_label} exceeds max permitted vessel class for {port_label} "
            f"({discharge_draft_m:.1f}m berth vs {vessel_draft_m:.1f}m req).",
            0.0,
            0.0,
        )

    cargo = float(requested_cargo_tonnes or vessel_default_cargo)
    notes = []
    lightering = 0.0

    if discharge_port_code == "paradip" and vessel_code == "cape":
        if discharge_max_cargo and cargo > discharge_max_cargo:
            cargo = float(discharge_max_cargo)
        notes.append(f"Partial Capesize berth ({discharge_draft_m:.1f}m draft; capped at {int(cargo):,} mt).")
    else:
        if discharge_max_cargo and cargo > discharge_max_cargo:
            cargo = float(discharge_max_cargo)
            notes.append(f"Cargo capped at {discharge_max_cargo:,} mt ({discharge_draft_m:.1f}m draft).")
        if discharge_port_code == "haldia" and vessel_code == "supramax":
            lightering = 3.5
            notes.append("Sagar offshore lightering (+$3.50/mt) for 8.2m river draft.")

    return True, " ".join(notes), cargo, lightering


def calculate_voyage_economics(inp: VoyageInputs) -> VoyageResult:
    """Compute transparent voyage freight and landed cost breakdown in USD/t and INR/t."""
    if inp.cargo_tonnes <= 0:
        raise ValueError("cargo_tonnes must be positive")
    if inp.speed_kn <= 0:
        raise ValueError("speed_kn must be positive")
    if inp.distance_nm <= 0:
        raise ValueError("distance_nm must be positive")

    tce_usd_day = float(
        inp.tce_override_usd_day
        if inp.tce_override_usd_day is not None and inp.tce_override_usd_day > 0
        else inp.bdi * inp.tce_ratio_to_bdi
    )
    vlsfo_usd_mt = float(
        inp.vlsfo_override_usd_mt
        if inp.vlsfo_override_usd_mt is not None and inp.vlsfo_override_usd_mt > 0
        else inp.brent_usd_bbl * inp.vlsfo_brent_ratio
    )

    sea_days = (inp.distance_nm / (inp.speed_kn * 24.0)) * inp.positioning_factor
    port_days = float(inp.port_days)
    voyage_days = sea_days + port_days

    hire_cost_usd = tce_usd_day * voyage_days
    bunker_tonnes = sea_days * inp.consumption_sea_t_day + port_days * inp.consumption_port_t_day
    bunker_cost_usd = bunker_tonnes * vlsfo_usd_mt
    total_voyage_cost_usd = hire_cost_usd + bunker_cost_usd + inp.port_cost_usd + inp.canal_cost_usd

    freight_usd_mt = total_voyage_cost_usd / inp.cargo_tonnes
    insurance_usd_mt = (inp.fob_usd_mt + freight_usd_mt) * (inp.insurance_pct / 100.0)
    demurrage_risk_usd_mt = (inp.expected_demurrage_days * inp.demurrage_rate_usd_day) / inp.cargo_tonnes

    landed_usd_mt = (
        inp.fob_usd_mt
        + freight_usd_mt
        + insurance_usd_mt
        + inp.port_handling_usd_mt
        + inp.lightering_usd_mt
        + demurrage_risk_usd_mt
    )
    landed_inr_mt = landed_usd_mt * inp.usd_inr
    total_parcel_usd = landed_usd_mt * inp.cargo_tonnes
    total_parcel_inr_cr = (landed_inr_mt * inp.cargo_tonnes) / 1e7

    return VoyageResult(
        tce_usd_day=round(tce_usd_day, 2),
        vlsfo_usd_mt=round(vlsfo_usd_mt, 2),
        sea_days=round(sea_days, 2),
        port_days=round(port_days, 2),
        voyage_days=round(voyage_days, 2),
        hire_cost_usd=round(hire_cost_usd, 2),
        bunker_cost_usd=round(bunker_cost_usd, 2),
        port_cost_usd=round(inp.port_cost_usd, 2),
        canal_cost_usd=round(inp.canal_cost_usd, 2),
        total_voyage_cost_usd=round(total_voyage_cost_usd, 2),
        freight_usd_mt=round(freight_usd_mt, 2),
        fob_usd_mt=round(inp.fob_usd_mt, 2),
        insurance_usd_mt=round(insurance_usd_mt, 2),
        port_handling_usd_mt=round(inp.port_handling_usd_mt, 2),
        lightering_usd_mt=round(inp.lightering_usd_mt, 2),
        demurrage_risk_usd_mt=round(demurrage_risk_usd_mt, 2),
        landed_usd_mt=round(landed_usd_mt, 2),
        landed_inr_mt=round(landed_inr_mt, 2),
        total_parcel_usd=round(total_parcel_usd, 2),
        total_parcel_inr_cr=round(total_parcel_inr_cr, 2),
    )

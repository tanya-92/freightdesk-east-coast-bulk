"""Build self-contained static Netlify bundle inside dist/ from Django views & SQLite."""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

# Ensure the project root is on sys.path so 'freightdesk' and 'apps' are importable
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "freightdesk.settings")
django.setup()

from django.core.management import call_command
from django.test import Client

from apps.forecasting.services import run_live_forecast
from apps.market.models import MonthlyObservation
from apps.strategy.views import _build_calendar_context
from apps.voyage.models import Assumption, Port, Route, VesselClass

ROOT = _ROOT
DIST = ROOT / "dist"


def _inject_static_shim(html: str) -> str:
    tag = '<script>window.FREIGHTDESK_STATIC = true;</script>\n  <script src="/static/js/static_site.js" defer></script>\n</head>'
    return html.replace("</head>", tag, 1)


def _write_html(rel_path: str, html: str, inject_shim: bool = True):
    out = DIST / rel_path
    out.parent.mkdir(parents=True, exist_ok=True)
    content = _inject_static_shim(html) if inject_shim else html
    out.write_text(content, encoding="utf-8")


def _write_bytes(rel_path: str, payload: bytes):
    out = DIST / rel_path
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(payload)


def main():
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True, exist_ok=True)

    call_command("collectstatic", "--noinput", verbosity=0)
    shutil.copytree(ROOT / "staticfiles", DIST / "static", dirs_exist_ok=True)

    # Export static domain & model bundle for client-side Voyage/Strategy/Scenario updates
    latest = MonthlyObservation.objects.order_by("-month").first()
    fc_1m = run_live_forecast(horizon=1)
    fc_3m = run_live_forecast(horizon=3)
    ass = Assumption.objects.filter(key="default").first() or Assumption.objects.create(key="default")

    bundle = {
        "latest": {
            "month": latest.month.isoformat(),
            "bdi": float(latest.bdi),
            "brent": float(latest.brent_usd_bbl),
            "usd_inr": float(latest.usd_inr),
        },
        "fc_1m": {"p10": fc_1m["p10"], "p50": fc_1m["p50"], "p90": fc_1m["p90"]},
        "fc_3m": {"p10": fc_3m["p10"], "p50": fc_3m["p50"], "p90": fc_3m["p90"]},
        "assumption": {
            "vlsfo_brent_ratio": ass.vlsfo_brent_ratio,
            "insurance_pct": ass.insurance_pct,
            "normal_dem_days": ass.normal_demurrage_days,
            "monsoon_dem_days": ass.monsoon_demurrage_days,
            "cyclone_dem_days": ass.cyclone_demurrage_days,
            "dem_rates": {
                "cape": ass.demurrage_rate_cape_usd,
                "panamax": ass.demurrage_rate_panamax_usd,
                "supramax": ass.demurrage_rate_supramax_usd,
                "handy": ass.demurrage_rate_handy_usd,
            },
        },
        "ports": {
            str(p.id): {
                "code": p.code,
                "name": p.name,
                "draft_m": p.draft_m,
                "max_cargo": p.max_cargo_tonnes,
                "default_fob": p.default_fob_usd_mt or 215.0,
                "port_handling": p.port_handling_usd_mt,
                "base_port_days": p.base_port_days,
            }
            for p in Port.objects.all()
        },
        "vessels": {
            str(v.id): {
                "code": v.code,
                "name": v.name,
                "default_cargo": v.default_cargo_tonnes,
                "speed_kn": v.speed_kn,
                "sea_cons": v.consumption_sea_t_day,
                "port_cons": v.consumption_port_t_day,
                "tce_ratio": v.tce_ratio_to_bdi,
                "default_port_cost": v.default_port_cost_usd,
            }
            for v in VesselClass.objects.all()
        },
        "routes": {
            f"{r.load_port.code}:{r.discharge_port.code}": {
                "distance_nm": r.distance_nm,
                "load_name": r.load_port.name,
                "discharge_name": r.discharge_port.name,
                "cargo_label": r.get_cargo_type_display(),
            }
            for r in Route.objects.select_related("load_port", "discharge_port").all()
        },
    }
    _write_bytes("static/data/static_bundle.json", json.dumps(bundle).encode("utf-8"))

    cal = _build_calendar_context()

    for currency, prefix in [("USD", ""), ("INR", "inr/")]:
        c = Client(HTTP_HOST="localhost")
        c.cookies["freightdesk_currency"] = currency

        pages = [
            ("/", f"{prefix}index.html", {"horizon": "1"}),
            ("/", f"{prefix}3m/index.html", {"horizon": "3"}),
            ("/voyage/", f"{prefix}voyage/index.html", {}),
            ("/strategy/", f"{prefix}strategy/index.html", {}),
            ("/procurement/", f"{prefix}procurement/index.html", {}),
            ("/scenarios/", f"{prefix}scenarios/index.html", {}),
            ("/model/", f"{prefix}model/index.html", {"schedule": "primary_2013", "horizon": "1"}),
            ("/model/", f"{prefix}model/3m/index.html", {"schedule": "primary_2013", "horizon": "3"}),
            ("/model/", f"{prefix}model/early/index.html", {"schedule": "early_2005", "horizon": "1"}),
            ("/model/", f"{prefix}model/early-3m/index.html", {"schedule": "early_2005", "horizon": "3"}),
            ("/data/", f"{prefix}data/index.html", {}),
        ]
        for url, dest, params in pages:
            resp = c.get(url, params)
            assert resp.status_code == 200, f"{url} ({currency}) -> {resp.status_code}"
            _write_html(dest, resp.content.decode("utf-8"), inject_shim=True)

        # Static HTMX cell drawers for Procurement Grid
        for row in cal["rows"]:
            slug = row["benchmark"]["slug"]
            for cell in row["cells"]:
                m_iso = cell["month_iso"]
                resp = c.get(f"/procurement/cell/{slug}/{m_iso}/")
                assert resp.status_code == 200
                _write_html(f"{prefix}procurement/cell/{slug}/{m_iso}/index.html", resp.content.decode("utf-8"), inject_shim=False)

    # Static CSV & JSON data endpoints
    c = Client(HTTP_HOST="localhost")
    for url, dest in [
        ("/data/export.csv", "data/export.csv"),
        ("/api/forecast.json", "api/forecast.json"),
        ("/api/history.json", "api/history.json"),
    ]:
        r = c.get(url)
        assert r.status_code == 200
        _write_bytes(dest, r.content)

    print(f"Built static Netlify bundle at {DIST} cleanly.")


if __name__ == "__main__":
    main()

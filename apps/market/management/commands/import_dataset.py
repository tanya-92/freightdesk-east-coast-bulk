"""Idempotent CSV dataset importer for MonthlyObservation."""
import csv
import math
from datetime import date
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.market.models import MonthlyObservation


FLOAT_FIELDS = [
    "bdi", "brent_usd_bbl", "usd_inr",
    "coal_aus_usd_mt", "iron_ore_usd_mt", "wheat_usd_mt", "maize_usd_mt", "natgas_eu_usd_mmbtu",
    "log_bdi", "bdi_lag1", "bdi_lag2", "bdi_lag3", "bdi_lag6", "bdi_lag12",
    "bdi_ma3", "bdi_ma6", "bdi_mom1", "bdi_vol6",
    "brent_usd_bbl_lag1", "brent_usd_bbl_chg1",
    "usd_inr_lag1", "usd_inr_chg1",
    "coal_aus_usd_mt_lag1", "coal_aus_usd_mt_chg1",
    "iron_ore_usd_mt_lag1", "iron_ore_usd_mt_chg1",
    "wheat_usd_mt_lag1", "wheat_usd_mt_chg1",
    "maize_usd_mt_lag1", "maize_usd_mt_chg1",
    "natgas_eu_usd_mmbtu_lag1", "natgas_eu_usd_mmbtu_chg1",
    "month_sin", "month_cos",
    "target_bdi_next1", "target_bdi_next3", "target_log_ret_next1",
]
INT_FIELDS = ["is_filled", "month_num", "quarter", "monsoon"]
REQUIRED_COLS = {"month", "bdi", "brent_usd_bbl", "usd_inr"}


def _parse_float(val):
    if val is None or val == "":
        return None
    f = float(val)
    return None if math.isnan(f) else f


def _parse_int(val, default=None):
    if val is None or val == "":
        return default
    return int(float(val))


class Command(BaseCommand):
    help = "Import or update monthly freight & macro observations from CSV."

    def add_arguments(self, parser):
        parser.add_argument(
            "--path",
            default=str(settings.DATA_FILE_PATH),
            help="Path to freight_project_dataset.csv",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        csv_path = Path(options["path"])
        if not csv_path.exists():
            raise CommandError(f"Dataset CSV not found: {csv_path}")

        with csv_path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            if not reader.fieldnames or not REQUIRED_COLS.issubset(set(reader.fieldnames)):
                missing = REQUIRED_COLS - set(reader.fieldnames or [])
                raise CommandError(f"CSV missing required columns: {sorted(missing)}")

            created_count = 0
            updated_count = 0
            live_rows = 0

            for idx, row in enumerate(reader, start=1):
                raw_month = row["month"].strip()
                obs_date = date.fromisoformat(raw_month[:10])
                defaults = {}
                for field in FLOAT_FIELDS:
                    defaults[field] = _parse_float(row.get(field))
                for field in INT_FIELDS:
                    defaults[field] = _parse_int(row.get(field), 0 if field in ("is_filled", "monsoon") else None)

                # Fill log_bdi and calendar fields if missing in custom uploads
                if defaults["log_bdi"] is None and defaults["bdi"] and defaults["bdi"] > 0:
                    defaults["log_bdi"] = math.log(defaults["bdi"])
                if defaults["month_num"] is None:
                    defaults["month_num"] = obs_date.month
                if defaults["quarter"] is None:
                    defaults["quarter"] = (obs_date.month - 1) // 3 + 1
                if defaults["monsoon"] is None:
                    defaults["monsoon"] = 1 if obs_date.month in (6, 7, 8, 9) else 0

                is_live = defaults["target_bdi_next1"] is None or defaults["target_bdi_next3"] is None
                defaults["is_live_inference"] = is_live
                if is_live:
                    live_rows += 1

                _, created = MonthlyObservation.objects.update_or_create(
                    month=obs_date,
                    defaults=defaults,
                )
                if created:
                    created_count += 1
                else:
                    updated_count += 1

        total = MonthlyObservation.objects.count()
        self.stdout.write(
            self.style.SUCCESS(
                f"Imported {csv_path.name}: created={created_count}, updated={updated_count}, "
                f"live_inference_rows={live_rows}, total_in_db={total}"
            )
        )

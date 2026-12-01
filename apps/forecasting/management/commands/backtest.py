"""Run expanding-window walk-forward backtest and persist BacktestResult rows."""
import os
import tempfile

os.environ.setdefault("MPLCONFIGDIR", tempfile.gettempdir())

import pandas as pd
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.forecasting.ml.backtest import run_walk_forward_backtest
from apps.forecasting.models import BacktestResult
from apps.market.models import MonthlyObservation


def _observations_dataframe() -> pd.DataFrame:
    qs = MonthlyObservation.objects.order_by("month").values(
        "month",
        "bdi",
        "brent_usd_bbl",
        "usd_inr",
        "coal_aus_usd_mt",
        "iron_ore_usd_mt",
        "wheat_usd_mt",
        "maize_usd_mt",
        "natgas_eu_usd_mmbtu",
        "is_filled",
        "log_bdi",
        "bdi_lag1",
        "bdi_lag2",
        "bdi_lag3",
        "bdi_lag6",
        "bdi_lag12",
        "bdi_ma3",
        "bdi_ma6",
        "bdi_mom1",
        "bdi_vol6",
        "target_bdi_next1",
        "target_bdi_next3",
    )
    df = pd.DataFrame(list(qs))
    df["month"] = pd.to_datetime(df["month"])
    return df


class Command(BaseCommand):
    help = "Run expanding-window walk-forward validation (1M & 3M) and store results in SQLite."

    def add_arguments(self, parser):
        parser.add_argument(
            "--include-early",
            action="store_true",
            default=True,
            help="Also run early-start walk-forward pass (first train end 2004-12) covering 2001-08 & 2008-09 regimes.",
        )

    def handle(self, *args, **options):
        df = _observations_dataframe()
        if df.empty:
            self.stderr.write(self.style.ERROR("No MonthlyObservation rows found. Run import_dataset first."))
            return

        schedules = [("primary_2013", "2012-12-01")]
        if options.get("include_early", True):
            schedules.append(("early_2005", "2004-12-01"))

        all_rows = []
        for schedule_name, start_str in schedules:
            for horizon in (1, 3):
                self.stdout.write(f"Running {schedule_name} walk-forward backtest for t+{horizon}M...")
                res_df, summary = run_walk_forward_backtest(
                    df_raw=df,
                    horizon=horizon,
                    first_train_end=start_str,
                    refit_every_months=12,
                    schedule_name=schedule_name,
                )
                self._print_summary(schedule_name, horizon, summary)
                all_rows.append((schedule_name, horizon, res_df))

        with transaction.atomic():
            BacktestResult.objects.all().delete()
            objs = []
            for schedule_name, horizon, res_df in all_rows:
                for row in res_df.itertuples(index=False):
                    objs.append(
                        BacktestResult(
                            schedule=schedule_name,
                            horizon=horizon,
                            model_name=row.model_name,
                            month=pd.Timestamp(row.month).date(),
                            regime=row.regime,
                            actual_bdi=float(row.actual_bdi),
                            pred_bdi=float(row.pred_bdi),
                            p10=None if pd.isna(row.p10) else float(row.p10),
                            p90=None if pd.isna(row.p90) else float(row.p90),
                            abs_pct_error=float(row.abs_pct_error),
                            sq_error=float(row.sq_error),
                            direction_correct=bool(row.direction_correct),
                            in_interval=None if pd.isna(row.in_interval) else bool(row.in_interval),
                        )
                    )
            BacktestResult.objects.bulk_create(objs, batch_size=500)

        self.stdout.write(self.style.SUCCESS(f"Saved {BacktestResult.objects.count()} BacktestResult rows."))

    def _print_summary(self, schedule_name: str, horizon: int, summary: dict):
        self.stdout.write(f"\n=== {schedule_name} | Horizon t+{horizon}M (Overall) ===")
        overall = summary["overall"]
        naive_mape = overall["Naive"]["mape"]
        for m, stats in overall.items():
            beats = "YES" if stats["mape"] < naive_mape else ("BASELINE" if m == "Naive" else "NO")
            cov_str = f"{stats['coverage_80']:.1f}%" if stats["coverage_80"] is not None else "—"
            self.stdout.write(
                f"  {m:18s} | n={stats['n']:3d} | MAPE={stats['mape']:6.2f}% | "
                f"RMSE={stats['rmse']:6.1f} | Dir={stats['dir_acc']:5.1f}% | Cov80={cov_str:6s} | BeatsNaive={beats}"
            )
        self.stdout.write(f"--- Per-Regime Ensemble vs Naive ({schedule_name}, t+{horizon}M) ---")
        for regime, reg_models in summary["regimes"].items():
            ens = reg_models.get("Ensemble", {})
            nai = reg_models.get("Naive", {})
            flag = "WIN" if ens.get("mape", 999) < nai.get("mape", 0) else "LAG"
            self.stdout.write(
                f"  {regime:24s} | n={ens.get('n', 0):3d} | Ensemble={ens.get('mape', 0):6.2f}% vs "
                f"Naive={nai.get('mape', 0):6.2f}% [{flag}]"
            )

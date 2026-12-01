"""Views for Market Data inspection, CSV export, manual month upsert, and background retrain."""
from __future__ import annotations

import csv
import math
import threading

import pandas as pd
from django.contrib import messages
from django.core.management import call_command
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.forecasting.ml.features import recompute_backward_features
from apps.forecasting.models import RetrainJob
from apps.market.forms import MonthlyObservationForm
from apps.market.models import MonthlyObservation


def _recompute_all_observations_in_db():
    rows = list(
        MonthlyObservation.objects.order_by("month").values(
            "id", "month", "bdi", "brent_usd_bbl", "usd_inr",
            "coal_aus_usd_mt", "iron_ore_usd_mt", "wheat_usd_mt",
            "maize_usd_mt", "natgas_eu_usd_mmbtu",
            "target_bdi_next1", "target_bdi_next3",
        )
    )
    if not rows:
        return
    df = pd.DataFrame(rows)
    df["month"] = pd.to_datetime(df["month"])
    feat = recompute_backward_features(df, verify_against_csv=False)
    # Also compute forward targets where subsequent months exist
    feat["target_bdi_next1"] = feat["bdi"].shift(-1)
    feat["target_bdi_next3"] = feat["bdi"].shift(-3)
    feat["target_log_ret_next1"] = feat["log_bdi"].shift(-1) - feat["log_bdi"]

    fields_to_sync = [
        "log_bdi", "bdi_lag1", "bdi_lag2", "bdi_lag3", "bdi_lag6", "bdi_lag12",
        "bdi_ma3", "bdi_ma6", "bdi_mom1", "bdi_vol6",
        "brent_usd_bbl_lag1", "brent_usd_bbl_chg1",
        "usd_inr_lag1", "usd_inr_chg1",
        "coal_aus_usd_mt_lag1", "coal_aus_usd_mt_chg1",
        "iron_ore_usd_mt_lag1", "iron_ore_usd_mt_chg1",
        "wheat_usd_mt_lag1", "wheat_usd_mt_chg1",
        "maize_usd_mt_lag1", "maize_usd_mt_chg1",
        "natgas_eu_usd_mmbtu_lag1", "natgas_eu_usd_mmbtu_chg1",
        "month_num", "quarter", "month_sin", "month_cos", "monsoon",
        "target_bdi_next1", "target_bdi_next3", "target_log_ret_next1",
    ]

    with transaction.atomic():
        for idx, rec in feat.iterrows():
            obs_id = int(rec["id"])
            upd = {}
            for col in fields_to_sync:
                val = rec[col]
                if pd.isna(val):
                    upd[col] = None
                elif col in ("month_num", "quarter", "monsoon"):
                    upd[col] = int(val)
                else:
                    upd[col] = float(val)
            upd["is_live_inference"] = upd["target_bdi_next1"] is None or upd["target_bdi_next3"] is None
            MonthlyObservation.objects.filter(id=obs_id).update(**upd)


@require_http_methods(["GET", "POST"])
def data_view(request: HttpRequest) -> HttpResponse:
    latest = MonthlyObservation.objects.order_by("-month").first()
    initial = {}
    if latest:
        initial = {
            "month": latest.month,
            "bdi": latest.bdi,
            "brent_usd_bbl": latest.brent_usd_bbl,
            "usd_inr": latest.usd_inr,
            "coal_aus_usd_mt": latest.coal_aus_usd_mt,
            "iron_ore_usd_mt": latest.iron_ore_usd_mt,
            "wheat_usd_mt": latest.wheat_usd_mt,
            "maize_usd_mt": latest.maize_usd_mt,
            "natgas_eu_usd_mmbtu": latest.natgas_eu_usd_mmbtu,
        }

    form = MonthlyObservationForm(request.POST if request.method == "POST" else None, initial=initial)
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        MonthlyObservation.objects.update_or_create(
            month=cd["month"],
            defaults={
                "bdi": cd["bdi"],
                "brent_usd_bbl": cd["brent_usd_bbl"],
                "usd_inr": cd["usd_inr"],
                "coal_aus_usd_mt": cd["coal_aus_usd_mt"],
                "iron_ore_usd_mt": cd["iron_ore_usd_mt"],
                "wheat_usd_mt": cd["wheat_usd_mt"],
                "maize_usd_mt": cd["maize_usd_mt"],
                "natgas_eu_usd_mmbtu": cd["natgas_eu_usd_mmbtu"],
            },
        )
        _recompute_all_observations_in_db()
        messages.success(request, f"Saved {cd['month']:%Y-%m} observation and recomputed backward features.")
        return redirect("/data/")

    query = request.GET.get("q", "").strip()
    only_gaps = request.GET.get("gaps", "") == "1"
    qs = MonthlyObservation.objects.order_by("-month")
    if query:
        qs = qs.filter(month__startswith=query)
    if only_gaps:
        qs = qs.filter(coal_aus_usd_mt__isnull=True) | qs.filter(target_bdi_next3__isnull=True)
        qs = qs.distinct().order_by("-month")

    observations = list(qs[:60])
    retrain_job = RetrainJob.objects.order_by("-started_at").first()

    return render(
        request,
        "data/index.html",
        {
            "nav_active": "data",
            "form": form,
            "observations": observations,
            "total_rows": MonthlyObservation.objects.count(),
            "query": query,
            "only_gaps": only_gaps,
            "retrain_job": retrain_job,
        },
    )


@require_GET
def data_export_csv(request: HttpRequest) -> HttpResponse:
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="freightdesk_observations.csv"'
    writer = csv.writer(response)
    cols = [
        "month", "bdi", "brent_usd_bbl", "usd_inr", "coal_aus_usd_mt",
        "iron_ore_usd_mt", "wheat_usd_mt", "maize_usd_mt", "natgas_eu_usd_mmbtu",
        "bdi_mom1", "monsoon", "target_bdi_next1", "target_bdi_next3",
    ]
    writer.writerow(cols)
    for r in MonthlyObservation.objects.order_by("month").values_list(*cols):
        writer.writerow(r)
    return response


def _run_retrain_worker(job_id: int):
    job = RetrainJob.objects.get(id=job_id)
    job.status = "running"
    job.save(update_fields=["status"])
    try:
        call_command("train")
        job.status = "completed"
        job.finished_at = timezone.now()
        job.log_text = "Completed 1M & 3M model refit and updated model_card.json."
        job.save(update_fields=["status", "finished_at", "log_text"])
    except Exception as exc:
        job.status = "failed"
        job.finished_at = timezone.now()
        job.error_message = str(exc)
        job.save(update_fields=["status", "finished_at", "error_message"])


@require_POST
def trigger_retrain_view(request: HttpRequest) -> HttpResponse:
    job = RetrainJob.objects.create(status="queued")
    thread = threading.Thread(target=_run_retrain_worker, args=(job.id,), daemon=True)
    thread.start()
    messages.success(request, f"Started retraining job #{job.id}. Refresh in a few seconds for updated timestamp.")
    return redirect("/data/")

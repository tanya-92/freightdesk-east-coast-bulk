from django.db import models


class TrainedModel(models.Model):
    """Registry of persisted ML models trained under walk-forward validation."""

    name = models.CharField(max_length=64)
    model_type = models.CharField(max_length=32, db_index=True)
    horizon = models.IntegerField(choices=[(1, "1M"), (3, "3M")], db_index=True)
    artifact_path = models.CharField(max_length=255, blank=True)
    train_start = models.DateField()
    train_end = models.DateField()
    features_json = models.JSONField(default=list)
    metrics_json = models.JSONField(default=dict)
    conformal_q_low = models.FloatField(default=-0.15)
    conformal_q_high = models.FloatField(default=0.15)
    is_active = models.BooleanField(default=True)
    trained_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-trained_at", "horizon", "name"]

    def __str__(self) -> str:
        return f"{self.name} (t+{self.horizon}, end {self.train_end:%Y-%m})"


class ForecastRun(models.Model):
    """Logged forecast evaluation (live desk or shocked scenario)."""

    reference_month = models.DateField(db_index=True)
    horizon = models.IntegerField(choices=[(1, "1M"), (3, "3M")], db_index=True)
    model_name = models.CharField(max_length=64)
    base_bdi = models.FloatField()
    p10 = models.FloatField()
    p50 = models.FloatField()
    p90 = models.FloatField()
    implied_log_ret = models.FloatField()
    shap_drivers_json = models.JSONField(default=list)
    imputation_notes_json = models.JSONField(default=list)
    is_shocked = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class BacktestResult(models.Model):
    """Walk-forward out-of-sample prediction row persisted for fast reporting."""

    SCHEDULE_PRIMARY = "primary_2013"
    SCHEDULE_EARLY = "early_2005"

    schedule = models.CharField(max_length=24, default=SCHEDULE_PRIMARY, db_index=True)
    horizon = models.IntegerField(choices=[(1, "1M"), (3, "3M")], db_index=True)
    model_name = models.CharField(max_length=64, db_index=True)
    month = models.DateField(db_index=True)
    regime = models.CharField(max_length=32, db_index=True)
    actual_bdi = models.FloatField()
    pred_bdi = models.FloatField()
    p10 = models.FloatField(null=True, blank=True)
    p90 = models.FloatField(null=True, blank=True)
    abs_pct_error = models.FloatField()
    sq_error = models.FloatField()
    direction_correct = models.BooleanField(default=False)
    in_interval = models.BooleanField(null=True, blank=True)

    class Meta:
        unique_together = [("schedule", "horizon", "model_name", "month")]
        ordering = ["horizon", "model_name", "month"]


class RetrainJob(models.Model):
    """Background retraining job status visible on /data/."""

    STATUS_CHOICES = [
        ("queued", "Queued"),
        ("running", "Running"),
        ("completed", "Completed"),
        ("failed", "Failed"),
    ]
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="queued")
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    log_text = models.TextField(blank=True)
    error_message = models.TextField(blank=True)

    class Meta:
        ordering = ["-started_at"]

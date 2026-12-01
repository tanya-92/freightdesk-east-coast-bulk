from django.db import models


class Scenario(models.Model):
    """Saved macro/driver shock scenario for side-by-side comparison."""

    name = models.CharField(max_length=120)
    notes = models.TextField(blank=True)
    reference_month = models.DateField()
    shocks_json = models.JSONField(default=dict)
    result_1m_json = models.JSONField(default=dict)
    result_3m_json = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.name} ({self.reference_month:%Y-%m})"


class RecommendationLog(models.Model):
    """Structured recommendation emitted for Desk, Chartering, and Procurement."""

    reference_month = models.DateField()
    horizon = models.IntegerField(default=1)
    category = models.CharField(max_length=32)
    action = models.CharField(max_length=160)
    expected_saving_usd = models.FloatField(default=0.0)
    expected_saving_inr_cr = models.FloatField(default=0.0)
    confidence = models.CharField(max_length=24, default="Medium")
    reason = models.TextField()
    details_json = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

from django.db import models


class MonthlyObservation(models.Model):
    """Monthly dry-bulk freight and macro/commodity driver observation."""

    month = models.DateField(unique=True, db_index=True)

    # Raw drivers
    bdi = models.FloatField()
    brent_usd_bbl = models.FloatField()
    usd_inr = models.FloatField()
    coal_aus_usd_mt = models.FloatField(null=True, blank=True)
    iron_ore_usd_mt = models.FloatField(null=True, blank=True)
    wheat_usd_mt = models.FloatField(null=True, blank=True)
    maize_usd_mt = models.FloatField(null=True, blank=True)
    natgas_eu_usd_mmbtu = models.FloatField(null=True, blank=True)
    is_filled = models.IntegerField(default=0)

    # Pre-engineered backward-looking columns
    log_bdi = models.FloatField(null=True, blank=True)
    bdi_lag1 = models.FloatField(null=True, blank=True)
    bdi_lag2 = models.FloatField(null=True, blank=True)
    bdi_lag3 = models.FloatField(null=True, blank=True)
    bdi_lag6 = models.FloatField(null=True, blank=True)
    bdi_lag12 = models.FloatField(null=True, blank=True)
    bdi_ma3 = models.FloatField(null=True, blank=True)
    bdi_ma6 = models.FloatField(null=True, blank=True)
    bdi_mom1 = models.FloatField(null=True, blank=True)
    bdi_vol6 = models.FloatField(null=True, blank=True)

    brent_usd_bbl_lag1 = models.FloatField(null=True, blank=True)
    brent_usd_bbl_chg1 = models.FloatField(null=True, blank=True)
    usd_inr_lag1 = models.FloatField(null=True, blank=True)
    usd_inr_chg1 = models.FloatField(null=True, blank=True)
    coal_aus_usd_mt_lag1 = models.FloatField(null=True, blank=True)
    coal_aus_usd_mt_chg1 = models.FloatField(null=True, blank=True)
    iron_ore_usd_mt_lag1 = models.FloatField(null=True, blank=True)
    iron_ore_usd_mt_chg1 = models.FloatField(null=True, blank=True)
    wheat_usd_mt_lag1 = models.FloatField(null=True, blank=True)
    wheat_usd_mt_chg1 = models.FloatField(null=True, blank=True)
    maize_usd_mt_lag1 = models.FloatField(null=True, blank=True)
    maize_usd_mt_chg1 = models.FloatField(null=True, blank=True)
    natgas_eu_usd_mmbtu_lag1 = models.FloatField(null=True, blank=True)
    natgas_eu_usd_mmbtu_chg1 = models.FloatField(null=True, blank=True)

    month_num = models.IntegerField(null=True, blank=True)
    quarter = models.IntegerField(null=True, blank=True)
    month_sin = models.FloatField(null=True, blank=True)
    month_cos = models.FloatField(null=True, blank=True)
    monsoon = models.IntegerField(default=0)

    # Forward targets (NaN for latest 1 or 3 months)
    target_bdi_next1 = models.FloatField(null=True, blank=True)
    target_bdi_next3 = models.FloatField(null=True, blank=True)
    target_log_ret_next1 = models.FloatField(null=True, blank=True)

    is_live_inference = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["month"]

    def __str__(self) -> str:
        return f"{self.month:%Y-%m} (BDI {self.bdi:.0f})"

"""Custom formatting template filters and currency-aware tags for FreightDesk."""
from __future__ import annotations

from datetime import date, datetime
from django import template

register = template.Library()


def _format_indian_number(value: float, decimals: int = 0) -> str:
    sign = "-" if value < 0 else ""
    abs_val = abs(value)
    if decimals > 0:
        formatted = f"{abs_val:.{decimals}f}"
        int_part, dec_part = formatted.split(".")
        dec_str = f".{dec_part}"
    else:
        int_part = str(int(round(abs_val)))
        dec_str = ""

    if len(int_part) <= 3:
        grouped = int_part
    else:
        last3 = int_part[-3:]
        rest = int_part[:-3]
        pairs = []
        while len(rest) > 2:
            pairs.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            pairs.insert(0, rest)
        grouped = ",".join(pairs) + "," + last3

    return f"{sign}{grouped}{dec_str}"


@register.filter(name="inr")
def inr(value, decimals=0):
    if value is None or value == "":
        return "—"
    try:
        num = float(value)
        dec = int(decimals)
    except (TypeError, ValueError):
        return value
    return f"₹{_format_indian_number(num, dec)}"


@register.filter(name="to_inr")
def to_inr(usd_value, fx_rate=95.5):
    if usd_value is None or usd_value == "":
        return "—"
    try:
        num = float(usd_value) * float(fx_rate or 95.5)
    except (TypeError, ValueError):
        return usd_value
    return f"₹{_format_indian_number(num, 0)}"


@register.filter(name="inr_cr")
def inr_cr(value, decimals=2):
    if value is None or value == "":
        return "—"
    try:
        num = float(value)
        dec = int(decimals)
    except (TypeError, ValueError):
        return value
    return f"₹{num:,.{dec}f} Cr"


@register.filter(name="usd")
def usd(value, decimals=2):
    if value is None or value == "":
        return "—"
    try:
        num = float(value)
        dec = int(decimals)
    except (TypeError, ValueError):
        return value
    if num < 0:
        return f"-${abs(num):,.{dec}f}"
    return f"${num:,.{dec}f}"


@register.simple_tag(takes_context=True)
def cur(context, usd_value, decimals=2, suffix=""):
    """Render a USD amount in the active UI currency (USD or INR)."""
    if usd_value is None or usd_value == "":
        return "—"
    try:
        num = float(usd_value)
        dec = int(decimals)
    except (TypeError, ValueError):
        return usd_value
    ui_currency = context.get("ui_currency", "USD")
    fx = float(context.get("latest_usd_inr") or 95.5)
    if ui_currency == "INR":
        inr_val = num * fx
        inr_dec = 0 if abs(inr_val) >= 100 or dec == 0 else dec
        return f"₹{_format_indian_number(inr_val, inr_dec)}{suffix}"
    if num < 0:
        return f"-${abs(num):,.{dec}f}{suffix}"
    return f"${num:,.{dec}f}{suffix}"


@register.simple_tag(takes_context=True)
def cur_signed(context, usd_value, decimals=2, suffix=""):
    """Render a signed USD delta in the active UI currency (USD or INR)."""
    if usd_value is None or usd_value == "":
        return "—"
    try:
        num = float(usd_value)
        dec = int(decimals)
    except (TypeError, ValueError):
        return usd_value
    ui_currency = context.get("ui_currency", "USD")
    fx = float(context.get("latest_usd_inr") or 95.5)
    sign = "+" if num >= 0 else "-"
    if ui_currency == "INR":
        inr_val = abs(num * fx)
        inr_dec = 0 if inr_val >= 100 or dec == 0 else dec
        return f"{sign}₹{_format_indian_number(inr_val, inr_dec)}{suffix}"
    return f"{sign}${abs(num):,.{dec}f}{suffix}"


@register.simple_tag(takes_context=True)
def cur_parcel(context, usd_total):
    """Render large total parcel USD amounts as USD or ₹ Cr depending on active currency."""
    if usd_total is None or usd_total == "":
        return "—"
    try:
        num = float(usd_total)
    except (TypeError, ValueError):
        return usd_total
    ui_currency = context.get("ui_currency", "USD")
    fx = float(context.get("latest_usd_inr") or 95.5)
    if ui_currency == "INR":
        cr = (num * fx) / 1e7
        return f"₹{cr:,.2f} Cr"
    if num < 0:
        return f"-${abs(num):,.0f}"
    return f"${num:,.0f}"


@register.filter(name="pts")
def pts(value, decimals=0):
    if value is None or value == "":
        return "—"
    try:
        num = float(value)
        dec = int(decimals)
    except (TypeError, ValueError):
        return value
    return f"{num:,.{dec}f} pts"


@register.filter(name="pct")
def pct(value, decimals=1):
    if value is None or value == "":
        return "—"
    try:
        num = float(value)
        dec = int(decimals)
    except (TypeError, ValueError):
        return value
    return f"{num:.{dec}f}%"


@register.filter(name="signed")
def signed(value, decimals=1):
    if value is None or value == "":
        return "—"
    try:
        num = float(value)
        dec = int(decimals)
    except (TypeError, ValueError):
        return value
    return f"{num:+.{dec}f}"


@register.filter(name="signed_pct")
def signed_pct(value, decimals=1):
    if value is None or value == "":
        return "—"
    try:
        num = float(value)
        dec = int(decimals)
    except (TypeError, ValueError):
        return value
    return f"{num:+.{dec}f}%"


@register.filter(name="month")
def month_fmt(value):
    if not value:
        return "—"
    if isinstance(value, str):
        try:
            value = date.fromisoformat(value[:10])
        except ValueError:
            return value
    if isinstance(value, (date, datetime)):
        return value.strftime("%b %Y")
    return str(value)


@register.filter(name="cargo_label")
def cargo_label(value):
    return {
        "coking_coal": "Coking Coal",
        "thermal_coal": "Thermal Coal",
        "limestone": "Limestone",
    }.get(str(value), str(value).replace("_", " ").title())


@register.filter(name="comma")
def comma(value):
    if value is None or value == "":
        return "—"
    try:
        return f"{int(round(float(value))):,}"
    except (TypeError, ValueError):
        return value

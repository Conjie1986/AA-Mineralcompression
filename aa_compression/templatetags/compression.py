from django import template

register = template.Library()


@register.filter
def num(value, decimals=0):
    """1234567.8 -> '1,234,568'."""
    try:
        return f"{float(value):,.{int(decimals)}f}"
    except (TypeError, ValueError):
        return "-"


@register.filter
def isk(value):
    """Short ISK: 1.23b / 456.7m / 12.3k."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "-"
    for limit, suffix in ((1e12, "t"), (1e9, "b"), (1e6, "m"), (1e3, "k")):
        if abs(v) >= limit:
            return f"{v / limit:,.2f}{suffix}"
    return f"{v:,.2f}"

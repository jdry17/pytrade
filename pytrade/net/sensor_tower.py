import re


def parse_downloads(value: str) -> int:
    if not value:
        raise ValueError("Empty value")

    s = value.strip().upper()

    # Handle "< 5K" or "<5K"
    if s.startswith("<"):
        s = s.lstrip("<").strip()

    match = re.fullmatch(r"(\d+(?:\.\d+)?)([KM]?)", s)
    if not match:
        raise ValueError(f"Invalid format: {value}")

    number, suffix = match.groups()
    number = float(number)

    multipliers = {
        "": 1,
        "K": 1_000,
        "M": 1_000_000,
    }

    return int(number * multipliers[suffix])


def get_last_month_downloads(sb, store_app_id):
    sb.open(f"https://app.sensortower.com/overview/{store_app_id}")
    text = sb.get_text('span[aria-labelledby="app-overview-unified-kpi-downloads"]')
    return parse_downloads(text)
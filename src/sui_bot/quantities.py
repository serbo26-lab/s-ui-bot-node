"""Exact byte-unit display arithmetic shared by commercial and access views."""

GIB = 1_073_741_824


def decimal_ratio(value: int, divisor: int, places: int) -> str:
    scale: int = 10**places
    rounded = (value * scale + divisor // 2) // divisor
    whole, fraction = divmod(rounded, scale)
    suffix = str(fraction).zfill(places).rstrip("0")
    return str(whole) + ("," + suffix if suffix else "")

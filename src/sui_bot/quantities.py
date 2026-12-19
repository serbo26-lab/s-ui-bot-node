"""Exact byte-unit display arithmetic shared by commercial and access views."""

GIB = 1_073_741_824


def decimal_ratio(value: int, divisor: int, places: int) -> str:
    scale: int = 10**places
    rounded = (value * scale + divisor // 2) // divisor
    whole, fraction = divmod(rounded, scale)
    suffix = str(fraction).zfill(places).rstrip("0")
    return str(whole) + ("," + suffix if suffix else "")


def traffic_gib(value: int) -> str:
    """Keep up to two significant digits for small nonzero byte counters."""
    places = 2
    while value > 0 and places < 9 and value * 10**places < 10 * GIB:
        places += 1
    return decimal_ratio(value, GIB, places)


def quota_ratio(amount: int, unit: int) -> str:
    """Use just enough decimal places to recover the stored byte count, half up."""
    # Ten places cover even non-editor quotas in GiB (10**10 > 2**30).
    for places in range(1, 11):
        scale = 10**places
        rounded = (amount * scale + unit // 2) // unit
        if (rounded * unit + scale // 2) // scale == amount:
            return decimal_ratio(amount, unit, places)
    raise ValueError("Unsupported quota unit")

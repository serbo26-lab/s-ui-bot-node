"""One decoder for persisted catalog metadata and independent period values."""

import aiosqlite

from sui_bot.catalog.models import OfferMetadata, Period, PeriodTerms
from sui_bot.content.codec import decode_text


def metadata(row: aiosqlite.Row) -> OfferMetadata:
    return OfferMetadata(
        title=row["title"], description=decode_text(row["description"], row["entities_json"])
    )


def period(row: aiosqlite.Row) -> Period:
    return Period(
        row["key"],
        PeriodTerms(
            days=row["days"],
            price_minor=row["price_minor"],
            currency=row["currency"],
            scale=row["scale"],
            quota_bytes=row["quota_bytes"],
            auto_reset=bool(row["auto_reset"]),
            reset_days=row["reset_days"],
        ),
        bool(row["enabled"]),
        row["position"],
        row["revision"],
    )

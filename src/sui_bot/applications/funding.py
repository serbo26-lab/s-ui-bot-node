"""A historical receipt is not permission to ignore a later financial conflict."""

import hashlib

import aiosqlite
from pydantic import ValidationError

from sui_bot.applications.outcome_models import ApplicationFundingReview
from sui_bot.integrations.platega.models import CorrelatedTransaction
from sui_bot.payments.models import PaymentReference, matches_reference
from sui_bot.storage.errors import StoredDataError


async def require_current(connection: aiosqlite.Connection, reference: PaymentReference) -> None:
    async with connection.execute(
        "SELECT evidence_json,evidence_hash FROM paid_application_financial_conflicts "
        "WHERE order_id=?",
        (reference.order_id,),
    ) as cursor:
        rows = await cursor.fetchall()
    for row in rows:
        try:
            evidence = CorrelatedTransaction.model_validate_json(row["evidence_json"])
        except ValidationError:
            raise StoredDataError("Stored financial review evidence is invalid") from None
        if hashlib.sha256(row["evidence_json"].encode()).hexdigest() != row[
            "evidence_hash"
        ] or not matches_reference(reference, evidence):
            raise StoredDataError("Stored financial review evidence differs from its reference")
    if rows:
        raise ApplicationFundingReview()

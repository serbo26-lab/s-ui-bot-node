"""Keep the exact reviewed terms out of callback data while retaining restart safety."""

from datetime import datetime

from pydantic import ValidationError

from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.sources import require_current
from sui_bot.orders.checkout.models import PurchaseProposal
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp


class PurchaseReviews:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def save(self, origin: View, proposal: PurchaseProposal, *, now: datetime) -> None:
        if proposal.origin_token != origin.token or proposal.expires_at <= now:
            raise NavigationUnavailable()
        async with self.database.transaction() as connection:
            await require_current(connection, origin, now=now)
            await connection.execute(
                "INSERT INTO purchase_reviews(request_key,origin_token,proposal_json) "
                "VALUES(?,?,?)",
                (proposal.request_key, origin.token, proposal.model_dump_json()),
            )

    async def load(self, review: View, request_key: str, *, now: datetime) -> PurchaseProposal:
        if review.parent_token is None:
            raise NavigationUnavailable()
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT q.proposal_json FROM purchase_reviews q "
                "JOIN navigation_views o ON o.token=q.origin_token "
                "WHERE q.request_key=? AND q.origin_token=? AND o.actor_id=? AND o.chat_id=? "
                "AND o.closed_at IS NULL AND o.expires_at>?",
                (
                    request_key,
                    review.parent_token,
                    review.actor_id,
                    review.chat_id,
                    to_timestamp(now),
                ),
            ) as cursor,
        ):
            row = await cursor.fetchone()
        if row is None:
            raise NavigationUnavailable()
        try:
            proposal = PurchaseProposal.model_validate_json(row["proposal_json"])
        except ValidationError:
            raise NavigationUnavailable() from None
        if proposal.request_key != request_key or proposal.origin_token != review.parent_token:
            raise NavigationUnavailable()
        return proposal

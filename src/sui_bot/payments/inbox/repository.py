"""Acknowledge transport only after committing its event and reconciliation signal."""

from datetime import datetime

from sui_bot.integrations.platega.callbacks import decode_callback
from sui_bot.integrations.platega.settings import Credentials
from sui_bot.payments.inbox import store
from sui_bot.payments.inbox.models import CallbackAcceptance, CallbackEvent, ReconciliationSignal
from sui_bot.storage.database import Database


class CallbackInbox:
    def __init__(self, database: Database, credentials: Credentials) -> None:
        self.database, self.credentials = database, credentials

    async def receive(
        self,
        merchant_header: str | None,
        secret_header: str | None,
        content: bytes | bytearray,
        *,
        now: datetime,
    ) -> CallbackAcceptance:
        notice = decode_callback(self.credentials, merchant_header, secret_header, content)
        async with self.database.transaction() as connection:
            return await store.record(connection, notice, now)

    async def event(self, event_id: int) -> CallbackEvent:
        async with self.database.connect() as connection:
            return await store.event(connection, self.credentials.merchant_id, event_id)

    async def pending(self, *, limit: int = 20) -> tuple[ReconciliationSignal, ...]:
        async with self.database.connect() as connection:
            return await store.pending(connection, self.credentials.merchant_id, limit)

"""Reuse the known-user registry; a numeric recipient does not require enrollment."""

from pydantic import ValidationError

from sui_bot.direct_messages.models import Recipient
from sui_bot.users.models import DirectoryPage, DirectoryPosition
from sui_bot.users.repository import TGID, CustomerRepository


def numeric_recipient(value: str) -> int | None:
    if not value.isascii() or not value.isdecimal():
        return None
    try:
        return TGID.validate_python(int(value))
    except ValidationError:
        raise ValueError("A positive numeric Telegram ID is required") from None


class Recipients:
    def __init__(self, customers: CustomerRepository) -> None:
        self.customers = customers

    async def lookup(self, query: str) -> Recipient | str:
        value = query.strip()
        if not 1 <= len(value) <= 65:
            raise ValueError("Enter an exact Telegram ID or username")
        identifier = numeric_recipient(value)
        if identifier is not None:
            known = await self.customers.get(identifier)
            return Recipient(identifier, known.username if known is not None else None)
        page = await self.choices(value)
        if page.total == 1:
            known = page.customers[0]
            return Recipient(known.telegram_id, known.username)
        # An empty result and an ambiguous query are distinct capture outcomes.
        return value if page.total else ""

    async def choices(self, query: str, after: DirectoryPosition | None = None) -> DirectoryPage:
        if numeric_recipient(query.strip()) is not None:
            raise ValueError("Numeric recipients do not need a username selection")
        return await self.customers.directory(query=query, after=after, limit=10)

    async def choose(self, query: str, telegram_id: int) -> Recipient:
        known = await self.customers.get(telegram_id)
        if (
            known is None
            or known.username is None
            or known.username.casefold() != query.strip().removeprefix("@").casefold()
        ):
            raise ValueError("The selected username result changed; refresh the results")
        return Recipient(known.telegram_id, known.username)

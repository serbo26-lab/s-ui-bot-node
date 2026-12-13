"""Resolve prototype copy from the same SQL source used by the application."""

from sui_bot.content.repository import ContentRepository


class Copy:
    def __init__(self, repository: ContentRepository) -> None:
        self.repository = repository

    async def text(self, key: str) -> str:
        return (await self.repository.get(key)).text

    async def values(self, *keys: str) -> list[str]:
        return [value.text for value in await self.repository.get_many(tuple(keys))]

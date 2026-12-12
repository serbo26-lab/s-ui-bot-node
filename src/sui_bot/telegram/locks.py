"""Per-actor serialization with bounded ownership and cancellation-safe cleanup."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field


@dataclass
class _Entry:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    users: int = 0
    owner: asyncio.Task[object] | None = None


class ActorLocks:
    def __init__(self) -> None:
        self._entries: dict[int, _Entry] = {}

    @asynccontextmanager
    async def hold(self, actor_id: int) -> AsyncIterator[None]:
        entry = self._entries.setdefault(actor_id, _Entry())
        task = asyncio.current_task()
        if task is not None and entry.owner is task:
            yield
            return
        entry.users += 1
        try:
            async with entry.lock:
                entry.owner = task
                try:
                    yield
                finally:
                    entry.owner = None
        finally:
            entry.users -= 1
            if entry.users == 0:
                del self._entries[actor_id]

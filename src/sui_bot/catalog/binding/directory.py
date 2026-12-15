"""Local pages of existing native names; no invented panel pagination or identity."""

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Protocol

from pydantic import TypeAdapter

from sui_bot.catalog.binding.models import GroupReader, GroupUnavailable
from sui_bot.catalog.group_facts import verified_group
from sui_bot.integrations.panel.models import Reference
from sui_bot.integrations.panel.native.groups import NativeGroupFacts

KEY = TypeAdapter(Reference)
PAGE_SIZE = 8


class DirectoryReader(GroupReader, Protocol):
    async def group_names(self) -> tuple[str, ...]: ...


@dataclass(frozen=True)
class GroupPage:
    items: tuple[str, ...]
    next_cursor: str | None


class GroupDirectory:
    def __init__(self, reader: DirectoryReader, panel_key: str) -> None:
        self.reader, self.panel_key = reader, KEY.validate_python(panel_key)

    async def page(self, cursor: str | None = None) -> GroupPage:
        names = tuple(sorted(await self.reader.group_names()))
        if len(set(names)) != len(names) or any(not name for name in names):
            raise GroupUnavailable()
        fingerprint = hashlib.sha256(json.dumps(names, ensure_ascii=False).encode()).hexdigest()
        start = 0
        if cursor is not None:
            match = re.fullmatch(r"([0-9a-f]{64}):([1-9]\d{0,9})", cursor, re.ASCII)
            if match is None or match[1] != fingerprint:
                raise GroupUnavailable()
            start = int(match[2])
            if start >= len(names) or start % PAGE_SIZE:
                raise GroupUnavailable()
        end = start + PAGE_SIZE
        after = f"{fingerprint}:{end}" if end < len(names) else None
        return GroupPage(names[start:end], after)

    async def selected(self, name: str) -> NativeGroupFacts:
        return await verified_group(self.reader, self.panel_key, name)

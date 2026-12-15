"""Validate exact native observations without claiming a server identity or epoch."""

from pydantic import TypeAdapter

from sui_bot.catalog.binding.models import GroupReader, GroupUnavailable
from sui_bot.integrations.panel.models import Reference
from sui_bot.integrations.panel.native.groups import GroupName, NativeGroupFacts

REFERENCE = TypeAdapter(Reference)
NAME = TypeAdapter(GroupName)


async def verified_group(
    reader: GroupReader | None, panel_key: str | None, name: str
) -> NativeGroupFacts:
    if reader is None or panel_key is None:
        raise GroupUnavailable()
    requested = NAME.validate_python(name)
    value = NativeGroupFacts.model_validate(await reader.group_facts(requested))
    if value.name != requested:
        raise GroupUnavailable()
    return value

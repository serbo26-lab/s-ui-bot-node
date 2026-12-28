"""Validate exact native observations without claiming a server identity or epoch."""

from pydantic import TypeAdapter

from sui_bot import local_access
from sui_bot.catalog.binding.models import GroupReader, GroupUnavailable
from sui_bot.integrations.panel.models import Reference
from sui_bot.integrations.panel.native.groups import GroupName, NativeGroupFacts
from sui_bot.storage.database import Database

REFERENCE = TypeAdapter(Reference)
NAME = TypeAdapter(GroupName)


async def verified_group(
    reader: GroupReader | None,
    panel_key: str | None,
    name: str,
    db: Database | None = None,
    scope: str | None = None,
) -> NativeGroupFacts:
    if reader is None or panel_key is None:
        raise GroupUnavailable()
    requested = NAME.validate_python(name)
    value = NativeGroupFacts.model_validate(await reader.group_facts(requested))
    if value.name != requested:
        raise GroupUnavailable()
    if db and scope:
        ids = await local_access.resolve(
            db, reader, panel_key, scope, nodes_ready=bool(value.node_ids) and value.compatible
        )
        return value.model_copy(update={"local_ids": ids})
    return value

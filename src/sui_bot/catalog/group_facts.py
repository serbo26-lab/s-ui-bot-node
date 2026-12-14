"""Shared capability, identity and available-access checks for selected panel groups."""

from pydantic import TypeAdapter

from sui_bot.catalog.binding.models import GroupReader, GroupUnavailable
from sui_bot.identifiers import positive
from sui_bot.integrations.panel.models import AccessProfile, Reference

REFERENCE = TypeAdapter(Reference)


async def verified_group(
    reader: GroupReader | None, panel_id: str | None, profile_id: str
) -> AccessProfile:
    if reader is None or panel_id is None:
        raise GroupUnavailable()
    identifier = REFERENCE.validate_python(profile_id)
    capabilities = await reader.capabilities()
    if capabilities.panel_id != panel_id:
        raise GroupUnavailable()
    capabilities.require_read("access_profiles.get")
    value = await reader.access_profile(identifier)
    if (
        value.id != identifier
        or not value.enabled
        or value.locations.availability != "available"
        or value.ip_limit.mode == "unavailable"
    ):
        raise GroupUnavailable()
    try:
        positive(value.revision)
    except ValueError:
        raise GroupUnavailable() from None
    return value

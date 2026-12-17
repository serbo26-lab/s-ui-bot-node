"""Pure source-link projection preserves every native row outside its exact markers."""

import re
from collections.abc import Mapping, Sequence

from sui_bot.external_sources.models import Catalog, LinkKind, SourceUnavailable

MARKER = re.compile(r"bot_external_source:[1-9]\d*", re.ASCII)


def owned(link: Mapping[str, str]) -> bool:
    return (
        link.get("type") in {LinkKind.EXTERNAL, LinkKind.SUB}
        and MARKER.fullmatch(link.get("remark", "")) is not None
    )


def assigned_links(
    catalog: Catalog, *, offer_key: str | None = None, trial: bool = False
) -> tuple[dict[str, str], ...]:
    """The caller must first establish current managed access and a known tariff."""
    if trial and offer_key is not None:
        raise ValueError("An access cannot select both a commercial and a trial audience")
    result: dict[tuple[LinkKind, str], dict[str, str]] = {}
    for source in catalog.sources:
        value = source.value
        if value is None or not value.enabled:
            continue
        selected = value.assignment.trial if trial else offer_key in value.assignment.offer_keys
        if selected:
            for link in value.links:
                result.setdefault(
                    link.identity,
                    {
                        "type": link.type.value,
                        "uri": link.uri,
                        "remark": f"bot_external_source:{source.id}",
                    },
                )
    return tuple(result.values())


def merge(
    current: Sequence[Mapping[str, str]], desired: Sequence[Mapping[str, str]]
) -> tuple[dict[str, str], ...]:
    for row in (*current, *desired):
        if not isinstance(row, Mapping) or any(
            not isinstance(key, str) or not isinstance(value, str) for key, value in row.items()
        ):
            raise SourceUnavailable()
    if any(not owned(row) or not row.get("uri") for row in desired):
        raise SourceUnavailable()
    preserved = tuple(dict(row) for row in current if not owned(row))
    identities = {(row.get("type"), row.get("uri")) for row in preserved}
    result = list(preserved)
    for row in desired:
        identity = row["type"], row["uri"]
        if identity not in identities:
            result.append(dict(row))
            identities.add(identity)
    return tuple(result)

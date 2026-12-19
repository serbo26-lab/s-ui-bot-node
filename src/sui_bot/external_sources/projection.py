"""Pure source-link projection preserves every native row outside its exact markers."""

import re
from collections.abc import Mapping, Sequence
from datetime import datetime

from sui_bot.external_sources.impact import Candidate
from sui_bot.external_sources.models import Catalog, LinkKind, SourceUnavailable
from sui_bot.external_sources.trust import SourceTrust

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


def effective_links(
    catalog: Catalog,
    target: Candidate,
    trust: SourceTrust,
    *,
    enabled: bool,
    expiry: int,
    now: datetime,
) -> tuple[dict[str, str], ...]:
    if not enabled or (expiry > 0 and expiry <= now.timestamp()):
        return ()
    assigned = assigned_links(catalog, offer_key=target.offer_key, trial=target.trial)
    return tuple(
        row for row in assigned if row["type"] != LinkKind.SUB or trust.allows_native(row["uri"])
    )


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

"""Policy reads and conditional writes use the caller's short SQLite transaction."""

from types import MappingProxyType

import aiosqlite

from sui_bot.features.models import (
    STORED_FEATURES,
    Feature,
    FeatureConflict,
    FeatureSnapshot,
    FeatureUnavailable,
    PolicyRevision,
)
from sui_bot.identifiers import SQLITE_INTEGER_MAX
from sui_bot.information import store as information
from sui_bot.information.models import InformationConflict, InformationUnavailable


async def snapshot(connection: aiosqlite.Connection) -> FeatureSnapshot:
    async with connection.execute("SELECT revision FROM feature_settings WHERE singleton=1") as cur:
        local = await cur.fetchone()
    async with connection.execute("SELECT key,enabled FROM feature_flags") as cur:
        flags = {Feature(row["key"]): bool(row["enabled"]) for row in await cur.fetchall()}
    if local is None or set(flags) != set(STORED_FEATURES):
        raise FeatureUnavailable()
    try:
        shared = await information.settings(connection)
    except InformationUnavailable:
        raise FeatureUnavailable() from None
    flags[Feature.INFORMATION] = shared.visibility.enabled
    return FeatureSnapshot(
        PolicyRevision(local=local["revision"], information=shared.revision),
        MappingProxyType(flags),
    )


async def configure(
    connection: aiosqlite.Connection,
    feature: Feature,
    enabled: bool,
    *,
    expected_revision: PolicyRevision,
) -> FeatureSnapshot:
    selected = Feature(feature)
    if type(enabled) is not bool:
        raise ValueError("Feature visibility must be an explicit boolean")
    current = await snapshot(connection)
    if current.revision != expected_revision or current.revision.local == SQLITE_INTEGER_MAX:
        raise FeatureConflict()
    if current.enabled(selected) == enabled:
        return current
    if selected == Feature.INFORMATION:
        shared = await information.settings(connection)
        try:
            await information.configure(
                connection,
                shared.visibility.model_copy(update={"enabled": enabled}),
                expected_revision=expected_revision.information,
            )
        except InformationConflict:
            raise FeatureConflict() from None
    else:
        await connection.execute(
            "UPDATE feature_flags SET enabled=? WHERE key=?", (enabled, selected.value)
        )
        if selected == Feature.PROXY:
            # The proxy section uses this same switch, not a second visibility flag.
            async with connection.execute(
                "UPDATE telegram_proxy_settings SET revision=revision+1 "
                "WHERE singleton=1 AND revision<?",
                (SQLITE_INTEGER_MAX,),
            ) as cursor:
                if cursor.rowcount != 1:
                    raise FeatureConflict()
    await connection.execute("UPDATE feature_settings SET revision=revision+1 WHERE singleton=1")
    return await snapshot(connection)

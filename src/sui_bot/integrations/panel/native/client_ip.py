"""Project effective client IP policy and complete observations from the native API."""

from dataclasses import dataclass
from typing import Literal

from sui_bot.integrations.panel.native.groups import IPLimit
from sui_bot.integrations.panel.native.models import ClientID, Counter, NativeValue

MAX_QUERY_ID = 2**32 - 1


@dataclass(frozen=True)
class ClientIP:
    enabled: bool
    limit: int | None
    active_count: int | None
    last_exceeded_at: int | None = None
    client_created_at: int | None = None


class ClientIPStatus(NativeValue):
    client_id: ClientID
    client_created_at: Counter | None = None
    last_exceeded_at: Counter | None = None
    limit: IPLimit
    limit_source: Literal["", "client", "group", "default"]
    requested_revision: Counter
    available: bool
    active_count: Counter | None


class ClientIPStatuses(NativeValue):
    enabled: bool
    clients: list[ClientIPStatus]

    def effective(self, status: ClientIPStatus) -> ClientIP | None:
        # A nonexistent client has a placeholder row with the requested ID and
        # zero fields. It is not a known unlimited client.
        known = bool(status.limit_source and status.requested_revision)
        if not known and status.last_exceeded_at is None:
            return None
        count = status.active_count if known and self.enabled and status.available else None
        return ClientIP(
            self.enabled,
            status.limit if known else None,
            count,
            status.last_exceeded_at,
            status.client_created_at,
        )

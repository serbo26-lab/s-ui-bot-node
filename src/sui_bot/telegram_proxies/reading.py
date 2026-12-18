"""Fresh catalog and term observations cannot disclose stale private proxy URLs."""

from datetime import datetime

from sui_bot.identifiers import positive
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.subscriptions.catalog import CatalogChanged
from sui_bot.telegram_proxies.access import ProxyRights
from sui_bot.telegram_proxies.models import (
    Mode,
    ProxyConflict,
    ProxyUnavailable,
    PublicCatalog,
    Rights,
    visible,
)
from sui_bot.telegram_proxies.repository import ProxyCatalog
from sui_bot.trials.models import TrialUnavailable


class CustomerProxies:
    def __init__(self, catalog: ProxyCatalog, rights: ProxyRights) -> None:
        self.catalog, self.rights = catalog, rights

    async def read(self, actor_id: int, *, now: datetime) -> PublicCatalog:
        positive(actor_id)
        to_timestamp(now)
        original = await self.catalog.read()
        if not original.settings.enabled:
            raise ProxyUnavailable()
        rights = Rights()
        if any(row.value.enabled and row.value.mode != Mode.PUBLIC for row in original.entries):
            try:
                rights = await self.rights.read(actor_id, now=now)
            except PanelError, CatalogChanged, TrialUnavailable, ProxyUnavailable:
                rights = Rights(available=False)
        if await self.catalog.read() != original:
            raise ProxyConflict()
        return visible(original, rights)

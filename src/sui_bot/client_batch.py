"""Read verified client identities for a scoped administrator action."""

from sui_bot.catalog.binding.transfers import aliases
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.integrations.panel.native.models import NativeClientSummary
from sui_bot.storage.database import Database
from sui_bot.subscriptions.reading import observe_clients, recognize_paid
from sui_bot.trials.reading import TrialReads, owned


class Clients:
    def __init__(self, db: Database, panel: NativePanelClient) -> None:
        self.db, self.panel, self.key = db, panel, panel.settings.key

    async def candidates(self, scope: str) -> list[NativeClientSummary]:
        people = await observe_clients(self.panel)
        if scope == "trial":
            grants = {
                g.client_id: g
                for g in await TrialReads(self.db, self.panel, self.key).current_grants()
            }
            return [
                c
                for c in people
                if (g := grants.get(c.id)) and owned(c, g) and c.group == g.target.group
            ]
        key = scope.removeprefix("plan:")
        async with self.db.connect() as conn:
            plans = await aliases(conn, key)
            groups = await conn.execute_fetchall(
                "SELECT group_name FROM catalog_native_group_bindings "
                "WHERE offer_key=? AND panel_key=?",
                (key, self.key),
            )
        return [
            p.client
            for p in recognize_paid(people, plans)
            if any(p.client.group == r[0] for r in groups)
        ]

"""Apply verified purchases even when payment confirmation precedes a restart."""

import logging

from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.jobs.periodic import PeriodicWorker
from sui_bot.orders.application.models import ApplicationUnavailable
from sui_bot.orders.application.service import PaidPurchase
from sui_bot.orders.application.store import PENDING_APPLICATION

LOGGER = logging.getLogger(__name__)
BATCH_SIZE = 8


class PaidPurchaseWorker(PeriodicWorker):
    def __init__(self, application: PaidPurchase) -> None:
        self.application = application
        self.after = ""
        super().__init__(self.apply_pending, name="paid-purchase", interval=30, logger=LOGGER)

    async def apply_pending(self) -> None:
        async with (
            self.application.database.connect() as connection,
            connection.execute(
                "SELECT p.order_id,o.customer_ref FROM service_authorizations p "
                "JOIN commercial_orders o ON o.id=p.order_id "
                "LEFT JOIN commercial_access_applications a ON a.order_id=p.order_id "
                "WHERE p.order_id>? AND o.kind='purchase' "
                "AND json_extract(o.snapshot_json,'$.schema_version')=2 "
                "AND json_extract(o.snapshot_json,'$.target.panel_key')=? "
                f"AND {PENDING_APPLICATION} "
                "ORDER BY p.order_id LIMIT ?",
                (self.after, self.application.panel_key, BATCH_SIZE),
            ) as cursor,
        ):
            rows = tuple(await cursor.fetchall())
        for row in rows:
            self.after = row["order_id"]
            try:
                await self.application.run(row["order_id"], row["customer_ref"])
            except (ApplicationUnavailable, GroupUnavailable, PanelError) as error:
                LOGGER.warning("Paid purchase retained pending work (%s)", type(error).__name__)
        if len(rows) < BATCH_SIZE:
            self.after = ""

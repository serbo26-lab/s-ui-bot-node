"""Result counts derive from frozen recipients and the shared Telegram receipts."""

from dataclasses import dataclass

from sui_bot.storage.database import Database


@dataclass(frozen=True)
class BroadcastResult:
    total: int
    sent: int
    failed: int
    uncertain: int
    skipped: int
    pending: int


class BroadcastResults:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def read(self, form_id: str) -> BroadcastResult:
        async with (
            self.database.connect() as connection,
            connection.execute(
                "WITH outcomes AS (SELECT r.telegram_id,(SELECT s.phase "
                "FROM telegram_delivery_steps s WHERE s.job_id=r.delivery_job "
                "AND s.phase<>'done' ORDER BY s.ordinal LIMIT 1) AS phase,"
                "(SELECT s.outcome_code FROM telegram_delivery_steps s "
                "WHERE s.job_id=r.delivery_job "
                "AND s.phase<>'done' ORDER BY s.ordinal LIMIT 1) AS code "
                "FROM broadcast_recipients r WHERE r.form_id=?) "
                "SELECT COUNT(*) AS total,COALESCE(SUM(phase IS NULL),0) AS sent,"
                "COALESCE(SUM(phase='failed' AND COALESCE(code,'')<>'access_revoked'),0) AS failed,"
                "COALESCE(SUM(phase='ambiguous'),0) AS uncertain,"
                "COALESCE(SUM(phase='failed' AND code='access_revoked'),0) AS skipped,"
                "COALESCE(SUM(phase IN ('ready','inflight')),0) AS pending FROM outcomes",
                (form_id,),
            ) as cursor,
        ):
            row = await cursor.fetchone()
        assert row is not None
        return BroadcastResult(**dict(row))

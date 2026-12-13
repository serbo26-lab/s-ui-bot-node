"""Owner-scoped directory with status/public-activity ordering and complete paging."""

import aiosqlite

from sui_bot.identifiers import positive
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.support.directory_models import TicketFilter, TicketPage, TicketPosition, TicketSummary
from sui_bot.support.display import UNSEEN_SQL, unseen_parameters
from sui_bot.support.models import Actor, TicketUnavailable
from sui_bot.support.queries import ticket_from_row
from sui_bot.support.search import Parameter, fold, predicate

PROJECTION = (
    """WITH directory AS (
    SELECT t.*,
        CASE t.status WHEN 'open' THEN 0 WHEN 'answered' THEN 1 ELSE 2 END AS status_rank,
        CASE WHEN c.telegram_id IS NULL THEN t.username ELSE c.username END AS current_username,
        """
    + UNSEEN_SQL
    + """ AS unseen_messages
    FROM support_tickets t LEFT JOIN customers c ON c.telegram_id=t.user_id)
    SELECT * FROM directory WHERE """
)


async def page(
    connection: aiosqlite.Connection,
    actor: Actor,
    *,
    selected: TicketFilter,
    query: str | None,
    after: TicketPosition | None,
    limit: int,
    owner_id: int | None = None,
) -> TicketPage:
    if not isinstance(selected, TicketFilter):
        raise ValueError("An explicit support filter is required")
    if type(limit) is not int or not 1 <= limit <= 10:
        raise ValueError("A support directory page must contain between 1 and 10 tickets")
    clauses = []
    parameters: list[Parameter] = list(unseen_parameters(actor))
    if owner_id is not None:
        positive(owner_id)
        if not actor.administrator and owner_id != actor.user_id:
            raise TicketUnavailable()
        clauses.append("user_id=?")
        parameters.append(owner_id)
    if not actor.administrator:
        clauses.append("user_id=?")
        parameters.append(actor.user_id)
    if selected != TicketFilter.ALL:
        clauses.append("status=?")
        parameters.append(selected.value)
    search, search_parameters = predicate(query)
    clauses.append(search)
    parameters.extend(search_parameters)
    if after is not None:
        clauses.append(
            "(status_rank>? OR (status_rank=? AND updated_at<?) "
            "OR (status_rank=? AND updated_at=? AND id<?))"
        )
        timestamp = to_timestamp(after.updated_at)
        parameters.extend(
            (
                after.status_rank,
                after.status_rank,
                timestamp,
                after.status_rank,
                timestamp,
                after.ticket_id,
            )
        )
    parameters.append(limit + 1)
    await connection.create_function("support_fold", 1, fold, deterministic=True)
    async with connection.execute(
        PROJECTION
        + " AND ".join(clauses)
        + " ORDER BY status_rank,updated_at DESC,id DESC LIMIT ?",
        parameters,
    ) as cursor:
        rows = list(await cursor.fetchall())
    summaries = tuple(
        TicketSummary(ticket_from_row(row), row["current_username"], row["unseen_messages"])
        for row in rows[:limit]
    )
    next_position = None
    if len(rows) > limit:
        last, last_row = summaries[-1].ticket, rows[limit - 1]
        next_position = TicketPosition(last_row["status_rank"], last.updated_at, last.id)
    return TicketPage(summaries, next_position)

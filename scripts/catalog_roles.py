"""Determine the active UI role before the synthetic dispatcher consumes an update."""

from contextvars import ContextVar
from functools import wraps

from sui_bot.navigation.callbacks import parse_callback
from sui_bot.navigation.models import NavigationUnavailable
from tests.support.telegram_app import OWNER, Harness

AUDIENCE = ContextVar("catalog_audience", default=None)


async def callback_role(database, query):
    try:
        token, _ = parse_callback(query.data or "")
    except NavigationUnavailable:
        return False
    async with database.connect() as conn:
        rows = await conn.execute_fetchall(
            "SELECT requires_admin FROM navigation_views WHERE token=? AND actor_id=?",
            (token, query.from_user.id),
        )
    return bool(rows and rows[0][0])


async def message_role(database, message):
    text = message.text or ""
    if text.startswith("/"):
        return text.split()[0].split("@")[0] == "/admin"
    async with database.connect() as conn:
        rows = await conn.execute_fetchall(
            "SELECT i.feature, COALESCE(f.requires_admin,v.requires_admin) FROM input_contexts i "
            "LEFT JOIN support_forms f ON i.feature='support.input' AND f.id=i.reference "
            "AND f.actor_id=i.actor_id "
            "LEFT JOIN navigation_views v ON i.feature='support.search' AND v.token=i.reference "
            "AND v.actor_id=i.actor_id WHERE i.actor_id=? AND i.awaiting=1",
            (message.from_user.id,),
        )
    if not rows:
        return False
    feature, admin = rows[0]
    # Support replies and searches share their feature names across both roles.
    return bool(admin) if feature in {"support.input", "support.search"} else True


async def audience(harness, payload):
    query = payload.get("callback_query")
    event = query or payload.get("message")
    if not event or not event.from_user:
        return None
    actor = event.from_user.id
    if not harness.settings.is_administrator(actor):
        return actor, False
    if query:
        return actor, await callback_role(harness.database, query)
    return actor, await message_role(harness.database, event)


def operator(method):
    active = AUDIENCE.get()
    recipient = getattr(method, "chat_id", None)
    if active and (recipient is None or recipient == active[0]):
        return active[1]
    # Detached deliveries are classified by their synthetic destination.
    return recipient == OWNER.id


def install_audience():
    original = Harness.feed

    @wraps(original)
    async def capture(self, **payload):
        token = AUDIENCE.set(await audience(self, payload))
        try:
            return await original(self, **payload)
        finally:
            AUDIENCE.reset(token)

    Harness.feed = capture

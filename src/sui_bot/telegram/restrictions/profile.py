"""One read-only projection augments the existing administrative profile."""

from pydantic import JsonValue

from sui_bot.content.models import RichText
from sui_bot.restrictions.repository import Restrictions
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.links import user_reference
from sui_bot.telegram.screens import ScreenButton


async def details(
    copy: SqlCopy,
    restrictions: Restrictions | None,
    telegram_id: int,
    known: bool,
    body: RichText,
    unknown: str,
) -> tuple[RichText, dict[str, dict[str, JsonValue]], ScreenButton | None]:
    if restrictions is None:
        return body, {}, None
    state = await restrictions.read(telegram_id)
    key = "restriction.blocked" if state.blocked else "restriction.open"
    if state.protected:
        key = "restriction.protected"
    rendered = await copy.fill(
        "restriction.profile",
        profile=body,
        status=await copy.text(key),
        reason=state.last.reason if state.blocked and state.last else unknown,
        actor=user_reference(state.last.actor_id) if state.last else unknown,
        changed=await copy.format_time(state.last.created_at, "admin.profile.date_format")
        if state.last
        else unknown,
    )
    if state.protected or not known:
        return rendered, {}, None
    action: dict[str, dict[str, JsonValue]] = {
        "restriction": {"blocked": not state.blocked, "revision": state.revision}
    }
    button = ScreenButton(
        await copy.text("restriction.unblock" if state.blocked else "restriction.block"),
        "restriction",
    )
    return rendered, action, button

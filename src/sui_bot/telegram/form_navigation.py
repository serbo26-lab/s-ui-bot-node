"""Administrative forms share bound origins and contextual exit handling."""

from collections.abc import Awaitable, Callable
from contextlib import suppress
from datetime import UTC, datetime

from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.screens import ScreenPublisher


def update_id(action: ResolvedAction) -> int:
    if action.source_update_id is None:
        raise NavigationUnavailable()
    return action.source_update_id


async def administrative_origin(
    publisher: ScreenPublisher, actor_id: int, token: str, administrator: Callable[[int], bool]
) -> tuple[View, int]:
    if not administrator(actor_id):
        raise NavigationUnavailable()
    origin = await publisher.navigation.origin(
        token, actor_id, actor_id, now=datetime.now(UTC), administrator=True
    )
    if not origin.requires_admin or origin.message_id is None:
        raise NavigationUnavailable()
    return origin, origin.message_id


async def leave_form(
    publisher: ScreenPublisher,
    action: ResolvedAction,
    data: str,
    message_id: int,
    cancel: Callable[[], Awaitable[None]],
    restore: Callable[[View, int], Awaitable[None]],
    errors: tuple[type[Exception], ...],
) -> None:
    with suppress(*errors):
        await cancel()
    actor_id = action.view.actor_id
    if action.name == "close":
        await publisher.close(data, actor_id, message_id, now=datetime.now(UTC), administrator=True)
    else:
        origin = await publisher.navigation.parent(
            data, actor_id, actor_id, message_id, now=datetime.now(UTC), administrator=True
        )
        await restore(origin, message_id)

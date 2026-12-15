"""Restore the actual shared-profile source without coupling its renderer to a feature."""

from sui_bot.navigation.models import View
from sui_bot.telegram.support.controller import SupportController
from sui_bot.telegram.users.controller import UserController
from sui_bot.telegram.users.params import DIRECTORY


async def restore_profile_source(
    users: UserController,
    support: SupportController,
    origin: View,
    message_id: int,
    replacing: str,
) -> None:
    if origin.state.route == DIRECTORY:
        await users.restore(origin, message_id)
    else:
        await support.restore(origin, message_id, replacing=replacing)

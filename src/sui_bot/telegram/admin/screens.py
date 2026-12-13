"""Administrative screens share role checks and bound message publication."""

from collections.abc import Callable
from datetime import UTC, datetime

from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.telegram.screens import Screen, ScreenPublisher


class AdminScreens:
    def __init__(self, publisher: ScreenPublisher, administrator: Callable[[int], bool]) -> None:
        self.publisher, self.administrator = publisher, administrator

    def require(self, view: View) -> None:
        if not view.requires_admin or not self.administrator(view.actor_id):
            raise NavigationUnavailable()

    async def show(
        self, actor_id: int, screen: Screen, *, parent: str | None, message_id: int
    ) -> View:
        if not self.administrator(actor_id):
            raise NavigationUnavailable()
        return await self.publisher.show(
            actor_id,
            screen,
            now=datetime.now(UTC),
            parent_token=parent,
            message_id=message_id,
            requires_admin=True,
            administrator=True,
        )

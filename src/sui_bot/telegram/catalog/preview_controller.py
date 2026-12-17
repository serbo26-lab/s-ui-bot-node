"""Open the read-only preview and return to the exact administrative source."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sui_bot.catalog.models import CatalogConflict, CatalogUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.catalog.params import OfferParams
from sui_bot.telegram.catalog.preview import PreviewParams, PreviewViews
from sui_bot.telegram.screens import ScreenPublisher


class PreviewController(AdminScreens):
    def __init__(
        self,
        views: PreviewViews,
        publisher: ScreenPublisher,
        administrator: Callable[[int], bool],
        restore_offer: Callable[[View, int], Awaitable[None]],
    ) -> None:
        super().__init__(publisher, administrator)
        self.views, self.restore_offer = views, restore_offer

    async def open(self, action: ResolvedAction, message_id: int) -> str | None:
        source = action.view
        self.require(source)
        selected = OfferParams.model_validate(source.state.params)
        return await self.present(
            source.actor_id, PreviewParams(key=selected.key), source.token, message_id
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        source, name = action.view, action.name
        self.require(source)
        now = datetime.now(UTC)
        if name == "close":
            await self.publisher.close(
                data, source.actor_id, message_id, now=now, administrator=True
            )
            return None
        if name == "back":
            origin = await self.publisher.navigation.parent(
                data, source.actor_id, source.chat_id, message_id, now=now, administrator=True
            )
            await self.restore_offer(origin, message_id)
            return None
        if source.parent_token is None or name not in {
            "refresh",
            "period_previous",
            "period_next",
            "text_previous",
            "text_next",
        }:
            raise NavigationUnavailable()
        params = PreviewParams.model_validate({**source.state.params, **action.params})
        return await self.present(source.actor_id, params, source.parent_token, message_id)

    async def present(
        self, actor: int, params: PreviewParams, parent: str, message_id: int
    ) -> str | None:
        try:
            screen = await self.views.build(params)
        except CatalogUnavailable:
            return await self.views.copy.text("catalog.unavailable")
        except CatalogConflict:
            return await self.views.copy.text("catalog.edit.conflict")
        await self.show(actor, screen, parent=parent, message_id=message_id)
        return None

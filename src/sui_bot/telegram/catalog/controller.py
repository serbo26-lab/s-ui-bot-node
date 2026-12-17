"""Administrative catalog browsing restores the real source and current draft state."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sui_bot.catalog.editing.models import EditField, EditForm, EditUnavailable
from sui_bot.catalog.models import CatalogConflict, CatalogUnavailable
from sui_bot.catalog.ordering import CatalogOrdering, Direction
from sui_bot.interaction.models import InputUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.admin.home import HOME, home_screen
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.catalog.params import (
    DIRECTORY,
    OFFER,
    SALES,
    DirectoryParams,
    MoveParams,
    OfferParams,
)
from sui_bot.telegram.catalog.views import CatalogViews
from sui_bot.telegram.form_navigation import administrative_origin
from sui_bot.telegram.screens import ScreenPublisher


class CatalogController(AdminScreens):
    def __init__(
        self,
        views: CatalogViews,
        publisher: ScreenPublisher,
        administrator: Callable[[int], bool],
        begin_edit: Callable[[ResolvedAction], Awaitable[None]],
        open_periods: Callable[[ResolvedAction, int], Awaitable[None]],
        open_groups: Callable[[ResolvedAction, int], Awaitable[None]],
        *,
        open_trial: Callable[[ResolvedAction, int], Awaitable[None]] | None = None,
        open_sources: Callable[[ResolvedAction, int], Awaitable[None]] | None = None,
        open_referrals: Callable[[ResolvedAction, int], Awaitable[None]] | None = None,
        open_visibility: Callable[[ResolvedAction, int], Awaitable[str | None]] | None = None,
        open_removal: Callable[[ResolvedAction, int], Awaitable[str | None]] | None = None,
        open_preview: Callable[[ResolvedAction, int], Awaitable[str | None]] | None = None,
    ) -> None:
        super().__init__(publisher, administrator)
        self.views, self.begin_edit = views, begin_edit
        self.ordering = CatalogOrdering(views.queries.database)
        self.open_periods = open_periods
        self.open_groups = open_groups
        self.open_trial = open_trial
        self.open_sources = open_sources
        self.open_referrals = open_referrals
        self.open_window: Callable[[ResolvedAction, int], Awaitable[None]] | None = None
        self.open_removal = open_removal
        self.offer_actions = {
            "publish": open_visibility,
            "hide": open_visibility,
            "remove": open_removal,
            "preview": open_preview,
        }

    async def from_admin(self, action: ResolvedAction, _data: str, message_id: int) -> str | None:
        self.require(action.view)
        await self.show(
            action.view.actor_id,
            await self.views.sales(back=True),
            parent=action.view.token,
            message_id=message_id,
        )
        return None

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.require(action.view)
        offer_action = (
            self.offer_actions.get(action.name) if action.view.state.route == OFFER else None
        )
        try:
            if action.name in {"back", "close"}:
                await self._leave(action, data, message_id)
            elif action.name in {"new", "title", "description"}:
                await self.begin_edit(action)
            elif action.name == "periods":
                await self.open_periods(action, message_id)
            elif action.name in {"groups", "transfer"}:
                await self.open_groups(action, message_id)
            elif action.view.state.route == OFFER and action.name in Direction:
                params = OfferParams.model_validate(action.view.state.params)
                await self.move(action, params.key, params.revision)
                await self.restore(action.view, message_id)
            elif offer_action is not None:
                return await offer_action(action, message_id)
            elif (
                action.view.state.route == SALES
                and action.name == "referrals"
                and self.open_referrals
            ):
                await self.open_referrals(action, message_id)
            elif action.view.state.route == SALES and action.name == "window" and self.open_window:
                await self.open_window(action, message_id)
            elif action.view.state.route == SALES and action.name == "trial" and self.open_trial:
                await self.open_trial(action, message_id)
            elif (
                action.view.state.route == SALES and action.name == "sources" and self.open_sources
            ):
                await self.open_sources(action, message_id)
            else:
                await self._browse(action, message_id)
        except CatalogConflict:
            return await self.views.copy.text("catalog.edit.conflict")
        except CatalogUnavailable, EditUnavailable, InputUnavailable:
            return await self.views.copy.text("catalog.unavailable")
        return None

    async def _leave(self, action: ResolvedAction, data: str, message_id: int) -> None:
        actor_id, now = action.view.actor_id, datetime.now(UTC)
        if action.name == "close":
            await self.publisher.close(data, actor_id, message_id, now=now, administrator=True)
            return
        origin = await self.publisher.navigation.parent(
            data, actor_id, actor_id, message_id, now=now, administrator=True
        )
        await self.restore(origin, message_id)

    async def move(
        self, action: ResolvedAction, key: str, revision: int, *, period_key: str | None = None
    ) -> None:
        self.require(action.view)
        await self.ordering.move(
            action.view,
            key,
            revision,
            Direction(action.name),
            MoveParams.model_validate(action.params).neighbor,
            now=datetime.now(UTC),
            period_key=period_key,
        )

    async def _browse(self, action: ResolvedAction, message_id: int) -> None:
        view, name = action.view, action.name
        parent: str | None
        if view.state.route == SALES and name == "catalog":
            frame = await self.views.directory(DirectoryParams(), back=True)
            parent = view.token
        elif view.state.route == DIRECTORY:
            if name.startswith("offer_"):
                frame = await self.views.offer(OfferParams.model_validate(action.params), back=True)
                parent = view.token
            elif name in {"next", "refresh"}:
                params = DirectoryParams.model_validate({**view.state.params, **action.params})
                parent = view.token if name == "next" else view.parent_token
                frame = await self.views.directory(params, back=parent is not None)
            else:
                raise NavigationUnavailable()
        elif view.state.route == OFFER and name in {"text_previous", "text_next", "refresh"}:
            selected = OfferParams.model_validate({**view.state.params, **action.params})
            parent = view.parent_token
            frame = await self.views.offer(selected, back=parent is not None)
        else:
            raise NavigationUnavailable()
        await self.show(view.actor_id, frame, parent=parent, message_id=message_id)

    async def restore(self, origin: View, message_id: int) -> None:
        self.require(origin)
        back = origin.parent_token is not None
        if origin.state.route == HOME:
            frame = await home_screen(self.views.copy.content)
        elif origin.state.route == SALES:
            frame = await self.views.sales(back=back)
        elif origin.state.route == DIRECTORY:
            frame = await self.views.directory(
                DirectoryParams.model_validate(origin.state.params), back=back
            )
        elif origin.state.route == OFFER:
            frame = await self.views.offer(
                OfferParams.model_validate(origin.state.params), back=back
            )
        else:
            raise NavigationUnavailable()
        await self.show(origin.actor_id, frame, parent=origin.parent_token, message_id=message_id)

    async def saved(self, form: EditForm, key: str, message_id: int) -> None:
        origin, _ = await administrative_origin(
            self.publisher, form.actor_id, form.origin_token, self.administrator
        )
        if form.selected == EditField.NEW:
            header = await self.views.queries.header(key)
            frame = await self.views.offer(
                OfferParams(key=key, revision=header.revision), back=True
            )
            await self.show(form.actor_id, frame, parent=origin.token, message_id=message_id)
        else:
            await self.restore(origin, message_id)

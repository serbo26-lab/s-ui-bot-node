"""Draft-period navigation restores the exact catalog/list/card source."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sui_bot.catalog.models import CatalogConflict, CatalogUnavailable
from sui_bot.catalog.ordering import Direction
from sui_bot.catalog.periods.models import PeriodEditUnavailable, PeriodForm
from sui_bot.interaction.models import InputUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.catalog.controller import CatalogController
from sui_bot.telegram.catalog.params import (
    OFFER,
    PERIOD,
    PERIODS,
    OfferParams,
    PeriodListParams,
    PeriodParams,
)
from sui_bot.telegram.catalog.period_views import PeriodViews
from sui_bot.telegram.form_navigation import administrative_origin


class PeriodController:
    def __init__(
        self,
        views: PeriodViews,
        catalog: CatalogController,
        begin_edit: Callable[[ResolvedAction], Awaitable[None]],
    ) -> None:
        self.views, self.catalog, self.begin_edit = views, catalog, begin_edit
        self.publisher, self.administrator = catalog.publisher, catalog.administrator

    async def from_offer(self, action: ResolvedAction, message_id: int) -> None:
        self.catalog.require(action.view)
        if action.view.state.route != OFFER or action.name != "periods":
            raise NavigationUnavailable()
        key = OfferParams.model_validate(action.view.state.params).key
        await self.catalog.show(
            action.view.actor_id,
            await self.views.directory(PeriodListParams(key=key), back=True),
            parent=action.view.token,
            message_id=message_id,
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.catalog.require(action.view)
        try:
            if action.name == "close":
                await self.publisher.close(
                    data,
                    action.view.actor_id,
                    message_id,
                    now=datetime.now(UTC),
                    administrator=True,
                )
            elif action.name == "back":
                origin = await self.publisher.navigation.parent(
                    data,
                    action.view.actor_id,
                    action.view.actor_id,
                    message_id,
                    now=datetime.now(UTC),
                    administrator=True,
                )
                await self.restore(origin, message_id)
            elif action.name in {"new", "edit"}:
                await self.begin_edit(action)
            elif action.view.state.route == PERIOD and action.name in Direction:
                params = PeriodParams.model_validate(action.view.state.params)
                await self.catalog.move(
                    action, params.key, params.revision, period_key=params.period_key
                )
                await self.restore(action.view, message_id)
            elif (
                action.view.state.route == PERIOD
                and action.name == "remove"
                and self.catalog.open_removal
            ):
                return await self.catalog.open_removal(action, message_id)
            else:
                await self._browse(action, message_id)
        except CatalogConflict:
            return await self.views.copy.text("catalog.period.conflict")
        except CatalogUnavailable, PeriodEditUnavailable, InputUnavailable:
            return await self.views.copy.text("catalog.unavailable")
        return None

    async def _browse(self, action: ResolvedAction, message_id: int) -> None:
        view, name = action.view, action.name
        parent = view.parent_token
        if view.state.route == PERIODS and name.startswith("period_"):
            frame = await self.views.details(PeriodParams.model_validate(action.params), back=True)
            parent = view.token
        elif view.state.route == PERIODS and name in {"next", "refresh"}:
            params = PeriodListParams.model_validate({**view.state.params, **action.params})
            parent = view.token if name == "next" else view.parent_token
            frame = await self.views.directory(params, back=parent is not None)
        elif view.state.route == PERIOD and name == "refresh":
            frame = await self.views.details(
                PeriodParams.model_validate(view.state.params), back=parent is not None
            )
        else:
            raise NavigationUnavailable()
        await self.catalog.show(view.actor_id, frame, parent=parent, message_id=message_id)

    async def restore(self, origin: View, message_id: int) -> None:
        self.catalog.require(origin)
        if origin.state.route == PERIODS:
            frame = await self.views.directory(
                PeriodListParams.model_validate(origin.state.params),
                back=origin.parent_token is not None,
            )
        elif origin.state.route == PERIOD:
            frame = await self.views.details(
                PeriodParams.model_validate(origin.state.params),
                back=origin.parent_token is not None,
            )
        else:
            await self.catalog.restore(origin, message_id)
            return
        await self.catalog.show(
            origin.actor_id, frame, parent=origin.parent_token, message_id=message_id
        )

    async def saved(self, form: PeriodForm, key: str, message_id: int) -> None:
        origin, _ = await administrative_origin(
            self.publisher, form.actor_id, form.origin_token, self.administrator
        )
        if form.creating:
            frame = await self.views.details(
                PeriodParams(key=form.offer_key, period_key=key, revision=form.base_revision),
                back=True,
            )
            await self.catalog.show(
                form.actor_id, frame, parent=origin.token, message_id=message_id
            )
        else:
            await self.restore(origin, message_id)

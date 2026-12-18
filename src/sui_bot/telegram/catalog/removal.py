"""Review physical removal and return to the list that opened the record."""

from datetime import UTC, datetime

from sui_bot.catalog.models import CatalogConflict, CatalogUnavailable, LastAvailablePeriod
from sui_bot.catalog.periods.values import PeriodValues
from sui_bot.catalog.removal import (
    CatalogRecordInUse,
    CatalogRemoval,
    CatalogUsageUnavailable,
    RemovalTarget,
)
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View, ViewState
from sui_bot.telegram.catalog.controller import CatalogController
from sui_bot.telegram.catalog.params import (
    DIRECTORY,
    OFFER,
    PERIOD,
    PERIODS,
    REMOVE,
    OfferParams,
    PeriodParams,
)
from sui_bot.telegram.catalog.period_controller import PeriodController
from sui_bot.telegram.catalog.period_values import period_fields
from sui_bot.telegram.form_navigation import administrative_origin
from sui_bot.telegram.screens import Screen, ScreenButton


def target_for(view: View) -> RemovalTarget:
    if view.state.route == OFFER:
        offer = OfferParams.model_validate(view.state.params)
        return RemovalTarget(offer_key=offer.key, revision=offer.revision)
    if view.state.route == PERIOD:
        period = PeriodParams.model_validate(view.state.params)
        return RemovalTarget(
            offer_key=period.key, revision=period.revision, period_key=period.period_key
        )
    raise NavigationUnavailable()


REMOVAL_ERRORS: dict[type[Exception], str] = {
    CatalogConflict: "catalog.remove.changed",
    CatalogUnavailable: "catalog.unavailable",
    CatalogRecordInUse: "catalog.remove.in_use",
    CatalogUsageUnavailable: "catalog.remove.unknown",
    PanelError: "catalog.remove.unknown",
    LastAvailablePeriod: "catalog.period.last_available",
}


class RemovalController:
    def __init__(
        self, service: CatalogRemoval, catalog: CatalogController, periods: PeriodController
    ) -> None:
        self.service, self.catalog, self.periods = service, catalog, periods
        self.publisher, self.copy = catalog.publisher, catalog.views.copy

    async def from_card(self, action: ResolvedAction, message_id: int) -> str | None:
        view = action.view
        self.catalog.require(view)
        if action.name != "remove":
            raise NavigationUnavailable()
        target = target_for(view)
        try:
            await self.service.review(view, target, now=datetime.now(UTC))
            await self.catalog.show(
                view.actor_id,
                await self.review_screen(target),
                parent=view.token,
                message_id=message_id,
            )
        except tuple(REMOVAL_ERRORS) as error:
            return await self.copy.text(REMOVAL_ERRORS[type(error)])
        return None

    async def review_screen(self, target: RemovalTarget) -> Screen:
        offer = await self.catalog.views.queries.offer_header(target.offer_key)
        if offer.revision != target.revision:
            raise CatalogConflict()
        if target.period_key is None:
            body = await self.copy.fill(
                "catalog.remove.offer", title=offer.metadata.title, count=str(offer.period_count)
            )
        else:
            details = await self.periods.views.queries.offer_details(
                target.offer_key, target.period_key
            )
            if details.offer_revision != target.revision:
                raise CatalogConflict()
            body = await self.copy.fill(
                "catalog.remove.period",
                title=details.title,
                **await period_fields(self.copy, PeriodValues.from_period(details.period)),
            )
        rows: list[tuple[ScreenButton, ...]] = [
            (await self.catalog.views.button("catalog.remove.save", "save"),),
        ]
        await self.catalog.views.tail(rows, back=True, back_key="catalog.remove.cancel")
        return Screen(
            await self.copy.content.get("catalog.remove.title"),
            body,
            ViewState(route=REMOVE, params=target.model_dump(mode="json"), actions={"save": {}}),
            tuple(rows),
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        view = action.view
        self.catalog.require(view)
        if view.state.route != REMOVE:
            raise NavigationUnavailable()
        if action.name == "close":
            await self.publisher.close(
                data, view.actor_id, message_id, now=datetime.now(UTC), administrator=True
            )
            return None
        if action.name not in {"save", "back"}:
            raise NavigationUnavailable()
        source = await self.parent(view)
        target = RemovalTarget.model_validate(view.state.params)
        if target_for(source) != target:
            raise NavigationUnavailable()
        try:
            if action.name == "save":
                source = await self.parent(source)
                expected = DIRECTORY if target.period_key is None else PERIODS
                if source.state.route != expected:
                    raise NavigationUnavailable()
                await self.service.confirm(view, target, now=datetime.now(UTC))
            await self.periods.restore(source, message_id)
        except tuple(REMOVAL_ERRORS) as error:
            return await self.copy.text(REMOVAL_ERRORS[type(error)])
        return None

    async def parent(self, view: View) -> View:
        if view.parent_token is None:
            raise NavigationUnavailable()
        source, message_id = await administrative_origin(
            self.publisher, view.actor_id, view.parent_token, self.catalog.administrator
        )
        if message_id != view.message_id:
            raise NavigationUnavailable()
        return source

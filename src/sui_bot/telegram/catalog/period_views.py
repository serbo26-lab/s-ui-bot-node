"""Period lists and cards reuse catalog navigation controls without loading full offers."""

from pydantic import JsonValue

from sui_bot.catalog.periods.queries import PeriodQueries
from sui_bot.catalog.periods.values import PeriodValues
from sui_bot.navigation.models import ViewState
from sui_bot.telegram.catalog.params import PERIOD, PERIODS, Cursor, PeriodListParams, PeriodParams
from sui_bot.telegram.catalog.period_values import period_fields
from sui_bot.telegram.catalog.views import CatalogViews
from sui_bot.telegram.screens import Screen, ScreenButton


class PeriodViews:
    def __init__(self, queries: PeriodQueries, catalog: CatalogViews) -> None:
        self.queries, self.catalog, self.copy = queries, catalog, catalog.copy

    async def directory(self, params: PeriodListParams, *, back: bool) -> Screen:
        page = await self.queries.offer_page(
            params.key, after=params.after.value() if params.after else None
        )
        actions: dict[str, dict[str, JsonValue]] = {
            "new": {"revision": page.offer_revision},
            "refresh": {},
        }
        rows: list[tuple[ScreenButton, ...]] = [
            (await self.catalog.button("catalog.period.new", "new"),),
        ]
        for index, item in enumerate(page.items):
            action = "period_" + str(index)
            actions[action] = {
                "key": page.offer_key,
                "period_key": item.key,
                "revision": page.offer_revision,
            }
            fields = await period_fields(self.copy, PeriodValues.from_period(item))
            label = await self.copy.fill(
                "catalog.period.row",
                days=fields["days"],
                price=fields["price"],
                availability=fields["availability"],
            )
            rows.append((ScreenButton(label.text, action),))
        if page.next_position:
            cursor = Cursor(position=page.next_position.position, key=page.next_position.key)
            actions["next"] = {"after": cursor.model_dump(), "page": params.page + 1}
            rows.append((await self.catalog.button("catalog.next", "next"),))
        rows.append((await self.catalog.button("catalog.refresh", "refresh"),))
        await self.catalog.tail(rows, back=back)
        return Screen(
            await self.copy.content.get("catalog.period.directory_title"),
            await self.copy.fill(
                "catalog.overview.periods",
                status=await self.copy.text("catalog.state." + page.state),
                title=page.title,
                count=str(page.total),
                page=str(params.page),
            ),
            ViewState(route=PERIODS, params=params.model_dump(), actions=actions),
            tuple(rows),
        )

    async def details(self, params: PeriodParams, *, back: bool) -> Screen:
        details = await self.queries.offer_details(params.key, params.period_key)
        values = PeriodValues.from_period(details.period)
        actions: dict[str, dict[str, JsonValue]] = {"edit": {}, "remove": {}, "refresh": {}}
        rows: list[tuple[ScreenButton, ...]] = [
            (await self.catalog.button("catalog.period.edit", "edit"),),
        ]
        await self.catalog.order_buttons(details.neighbors, actions, rows)
        rows.append((await self.catalog.button("catalog.remove.button", "remove"),))
        rows.append((await self.catalog.button("catalog.refresh", "refresh"),))
        await self.catalog.tail(rows, back=back)
        return Screen(
            await self.copy.content.get("catalog.period.title"),
            await self.copy.fill(
                "catalog.overview.period",
                title=details.title,
                status=await self.copy.text("catalog.state." + details.state),
                **await period_fields(self.copy, values),
            ),
            ViewState(
                route=PERIOD,
                params=PeriodParams(
                    key=params.key, period_key=params.period_key, revision=details.offer_revision
                ).model_dump(),
                actions=actions,
            ),
            tuple(rows),
        )

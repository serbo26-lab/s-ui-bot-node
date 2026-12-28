"""Bounded draft lists and formatted cards contain SQL copy and actual local facts."""

from pydantic import JsonValue

from sui_bot.catalog.models import SaleState
from sui_bot.catalog.ordering import Direction, Neighbors
from sui_bot.catalog.queries import CatalogQueries
from sui_bot.content.models import RichText
from sui_bot.content.splitting import split
from sui_bot.navigation.models import ViewState
from sui_bot.telegram import controls
from sui_bot.telegram.catalog.params import (
    DIRECTORY,
    OFFER,
    SALES,
    Cursor,
    DirectoryParams,
    OfferParams,
)
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.screens import Screen, ScreenButton


class CatalogViews:
    def __init__(self, queries: CatalogQueries, copy: SqlCopy) -> None:
        self.queries, self.copy = queries, copy

    async def button(self, key: str, action: str) -> ScreenButton:
        return await controls.button(self.copy, key, action)

    async def group_name(self, value: str | None) -> str:
        return value if value is not None else await self.copy.text("catalog.overview.no_group")

    async def sales(self, *, back: bool) -> Screen:
        rows: list[tuple[ScreenButton, ...]] = [
            (await self.button("catalog.menu", "catalog"),),
            (await self.button("admin.sources", "sources"),),
            (await self.button("trial.admin.title", "trial"),),
            (await self.button("refs.title", "referrals"),),
            (await self.button("window.title", "window"),),
        ]
        await self.tail(rows, back=back)
        return Screen(
            await self.copy.content.get("admin.sales"),
            await self.copy.content.get("sales.management"),
            ViewState(
                route=SALES,
                actions={"catalog": {}, "trial": {}, "sources": {}, "referrals": {}, "window": {}},
            ),
            tuple(rows),
        )

    async def directory(self, params: DirectoryParams, *, back: bool) -> Screen:
        page = await self.queries.offers(after=params.after.value() if params.after else None)
        actions: dict[str, dict[str, JsonValue]] = {"new": {}, "refresh": {}}
        rows: list[tuple[ScreenButton, ...]] = [(await self.button("catalog.new", "new"),)]
        for index, item in enumerate(page.items):
            action = "offer_" + str(index)
            actions[action] = {"key": item.key, "revision": item.revision}
            label = await self.copy.fill(
                "catalog.overview.row",
                title=item.title,
                periods=str(item.period_count),
                available=str(item.available_periods),
                group=await self.group_name(item.group_name),
                status=await self.copy.text("catalog.state." + item.state),
            )
            rows.append((ScreenButton(label.text, action),))
        if page.next_position:
            next_cursor = Cursor(position=page.next_position.position, key=page.next_position.key)
            actions["next"] = {"after": next_cursor.model_dump(), "page": params.page + 1}
            rows.append((await self.button("catalog.next", "next"),))
        rows.append((await self.button("catalog.refresh", "refresh"),))
        await self.tail(rows, back=back)
        return Screen(
            await self.copy.content.get("catalog.overview.title"),
            await self.copy.fill(
                "catalog.overview.directory", count=str(page.total), page=str(params.page)
            ),
            ViewState(route=DIRECTORY, params=params.model_dump(), actions=actions),
            tuple(rows),
        )

    async def offer(self, params: OfferParams, *, back: bool) -> Screen:
        offer = await self.queries.offer_header(params.key)
        parts = split(offer.metadata.description, 3000) or (
            await self.copy.content.get("catalog.description.empty"),
        )
        page = min(params.text_page, len(parts) - 1)
        actions: dict[str, dict[str, JsonValue]] = {
            "title": {},
            "description": {},
            "periods": {},
            "refresh": {},
        }
        rows: list[tuple[ScreenButton, ...]] = [
            (
                await self.button("catalog.edit.title", "title"),
                await self.button("catalog.edit.description", "description"),
            )
        ]
        if offer.state == SaleState.DRAFT:
            actions["groups"] = {}
            rows.append((await self.button("catalog.group.menu", "groups"),))
        else:
            actions["transfer"] = {}
            rows.append((await self.button("transfer.open", "transfer"),))
        actions["locals"] = {}
        actions["warp"] = {}
        rows.append((await self.button("local.title", "locals"),))
        rows.append((await self.button("warp.title", "warp"),))
        actions["remark"] = {}
        rows.append((await self.button("remark.title", "remark"),))
        rows.append((await self.button("catalog.period.menu", "periods"),))
        actions["preview"] = {}
        rows.append((await self.button("catalog.preview.open", "preview"),))
        visibility = "hide" if offer.state == SaleState.PUBLISHED else "publish"
        actions[visibility] = {}
        rows.append((await self.button("catalog.visibility." + visibility, visibility),))
        await self.order_buttons(offer.neighbors, actions, rows)
        actions["remove"] = {}
        rows.append((await self.button("catalog.remove.button", "remove"),))
        await self.text_pages(page, len(parts), actions, rows)
        rows.append((await self.button("catalog.refresh", "refresh"),))
        await self.tail(rows, back=back)
        return Screen(
            RichText(offer.metadata.title),
            await self.copy.fill(
                "catalog.overview.offer",
                status=await self.copy.text("catalog.state." + offer.state),
                periods=str(offer.period_count),
                available=str(offer.available_periods),
                group=await self.group_name(offer.group_name),
                description=parts[page],
                page=str(page + 1),
                pages=str(len(parts)),
            ),
            ViewState(
                route=OFFER,
                params=OfferParams(
                    key=offer.key, revision=offer.revision, text_page=page
                ).model_dump(),
                actions=actions,
            ),
            tuple(rows),
        )

    async def order_buttons(
        self,
        adjacent: Neighbors,
        actions: dict[str, dict[str, JsonValue]],
        rows: list[tuple[ScreenButton, ...]],
    ) -> None:
        buttons = []
        for direction, key in ((Direction.UP, adjacent.previous), (Direction.DOWN, adjacent.next)):
            if key is not None:
                actions[direction.value] = {"neighbor": key}
                buttons.append(await self.button("catalog.order." + direction, direction.value))
        if buttons:
            rows.append(tuple(buttons))

    async def text_pages(
        self,
        page: int,
        count: int,
        actions: dict[str, dict[str, JsonValue]],
        rows: list[tuple[ScreenButton, ...]],
    ) -> None:
        await controls.text_pages(self.copy, page, count, actions, rows, prefix="catalog")

    async def tail(
        self, rows: list[tuple[ScreenButton, ...]], *, back: bool, back_key: str = "button.back"
    ) -> None:
        await controls.tail(self.copy, rows, back=back, back_key=back_key)

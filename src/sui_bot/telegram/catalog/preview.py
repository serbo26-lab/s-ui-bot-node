"""Render current period terms and offer eligible periods for checkout."""

from pydantic import Field, JsonValue

from sui_bot.catalog.models import CatalogKey, Period
from sui_bot.catalog.periods.values import PeriodValues
from sui_bot.catalog.preview import OfferPreview, OfferPreviews
from sui_bot.content.models import RichText, utf16_length
from sui_bot.content.splitting import fragment, split
from sui_bot.navigation.models import ViewState
from sui_bot.telegram import controls
from sui_bot.telegram.catalog.period_values import period_fields
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_params import Params
from sui_bot.telegram.screens import Screen, ScreenButton

PREVIEW = "admin.catalog.preview"
SALE_CARD = "customer.catalog.offer"


class PreviewParams(Params):
    key: CatalogKey
    text_page: int = Field(default=0, strict=True, ge=0)
    period_page: int = Field(default=0, strict=True, ge=0)


class PreviewViews:
    def __init__(self, source: OfferPreviews, copy: SqlCopy) -> None:
        self.source, self.copy = source, copy

    async def build(
        self, params: PreviewParams, *, sale_only: bool = False, purchasing: bool = False
    ) -> Screen:
        item = await self.source.read(params.key, params.period_page, sale_only=sale_only)
        page = item.page
        parts = split(page.metadata.description, 1700) or (RichText(""),)
        text_page = min(params.text_page, len(parts) - 1)
        rows: list[tuple[ScreenButton, ...]] = []
        actions: dict[str, dict[str, JsonValue]] = {}
        purchasing = sale_only and purchasing and item.group is not None and item.group.ready
        if purchasing:
            await self.period_buttons(page.periods, actions, rows)
        for action, target in (
            ("period_previous", page.index - 1),
            ("period_next", page.index + 1),
        ):
            if 0 <= target < page.pages:
                actions[action] = {"period_page": target}
                rows.append(
                    (await controls.button(self.copy, "catalog.preview." + action, action),)
                )
        await controls.text_pages(self.copy, text_page, len(parts), actions, rows, prefix="catalog")
        if not sale_only or item.group is None or not item.group.ready:
            actions["refresh"] = {}
            rows.append((await controls.button(self.copy, "catalog.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=True)
        return Screen(
            RichText(page.metadata.title),
            await self.body(item, parts[text_page], sale_only=sale_only, purchasing=purchasing),
            ViewState(
                route=SALE_CARD if sale_only else PREVIEW,
                params=PreviewParams(
                    key=params.key, period_page=page.index, text_page=text_page
                ).model_dump(),
                actions=actions,
            ),
            tuple(rows),
        )

    async def period_buttons(
        self,
        periods: tuple[Period, ...],
        actions: dict[str, dict[str, JsonValue]],
        rows: list[tuple[ScreenButton, ...]],
    ) -> None:
        for index, period in enumerate(periods):
            action = f"purchase_{index}"
            actions[action] = {"period_key": period.key}
            fields = await period_fields(self.copy, PeriodValues.from_period(period))
            label = await self.copy.fill("checkout.period_button", **fields)
            rows.append((ScreenButton(label.text, action),))

    async def body(
        self, item: OfferPreview, description: RichText, *, sale_only: bool, purchasing: bool
    ) -> RichText:
        groups = item.group
        unknown = await self.copy.text("catalog.preview.unknown")
        locations = unknown if groups is None else str(groups.locations_count)
        limit = unknown
        if groups is not None:
            limit = (
                str(groups.ip_limit.limit)
                if groups.ip_limit.limit is not None
                else await self.copy.text("access.ip.unlimited")
            )
        period_lines = []
        for period in item.page.periods:
            fields = await period_fields(self.copy, PeriodValues.from_period(period))
            period_lines.append((await self.copy.fill("catalog.preview.period", **fields)).text)
        body = await self.copy.fill(
            "catalog.preview.body",
            description=description,
            locations=locations,
            ip_limit=limit,
            periods="\n".join(period_lines) or await self.copy.text("catalog.preview.no_periods"),
            notice=await self.copy.content.get(notice_key(sale_only, purchasing)),
        )
        if not description.text and body.text.startswith("\n\n"):
            return fragment(body, 2, utf16_length(body.text))
        return body


def notice_key(sale_only: bool, purchasing: bool) -> str:
    if not sale_only:
        return "catalog.preview.notice"
    return "checkout.choose_period" if purchasing else "catalog.public.no_checkout"

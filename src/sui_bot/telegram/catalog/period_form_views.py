"""Explicit period review and numeric prompts contain only SQL-backed copy."""

from pydantic import JsonValue

from sui_bot.catalog.periods.models import PeriodEditUnavailable, PeriodForm
from sui_bot.catalog.periods.queries import PeriodQueries
from sui_bot.catalog.periods.values import PeriodValues
from sui_bot.navigation.models import ViewState
from sui_bot.telegram.catalog.params import PERIOD_FORM, InputFormParams
from sui_bot.telegram.catalog.period_values import period_fields
from sui_bot.telegram.catalog.views import CatalogViews
from sui_bot.telegram.screens import Screen, ScreenButton


def complete(values: PeriodValues) -> bool:
    try:
        values.terms()
    except ValueError:
        return False
    return True


class PeriodFormViews:
    def __init__(self, catalog: CatalogViews, queries: PeriodQueries) -> None:
        self.catalog, self.copy, self.queries = catalog, catalog.copy, queries

    async def build(self, form: PeriodForm, params: InputFormParams) -> Screen:
        if form.revision != params.revision or form.phase != "editing":
            raise PeriodEditUnavailable()
        actions: dict[str, dict[str, JsonValue]] = {}
        rows: list[tuple[ScreenButton, ...]] = []
        if form.selected is not None:
            body = await self.copy.content.get("catalog.period.prompt." + form.selected.value)
            actions["review"] = {}
            if form.selected.value == "quota":
                actions["unlimited"] = {}
                rows.append((await self.catalog.button("catalog.period.unlimited", "unlimited"),))
            rows.append((await self.catalog.button("catalog.period.review", "review"),))
        else:
            fields = await period_fields(self.copy, form.values)
            body = await self.copy.fill(
                "catalog.period.review_body",
                **fields,
                duration=await self.copy.fill("access.days", days=fields["days"])
                if form.values.days
                else fields["days"],
                amount=await self.copy.fill("catalog.period.amount", price=fields["price"])
                if form.values.price_minor
                else fields["price"],
            )
            await self._review_buttons(form.values, actions, rows)
        await self.catalog.tail(rows, back=True, back_key="catalog.form.cancel")
        body = await self.copy.fill(
            "catalog.period.form_context", title=await self.queries.title(form.offer_key), body=body
        )
        return Screen(
            await self.copy.content.get("catalog.period.form_title"),
            body,
            ViewState(route=PERIOD_FORM, params=params.model_dump(), actions=actions),
            tuple(rows),
        )

    async def _review_buttons(
        self,
        values: PeriodValues,
        actions: dict[str, dict[str, JsonValue]],
        rows: list[tuple[ScreenButton, ...]],
    ) -> None:
        actions.update({"days": {}, "price": {}, "quota": {}})
        rows.append(
            (
                await self.catalog.button("catalog.period.field.days", "days"),
                await self.catalog.button("catalog.period.field.price", "price"),
            )
        )
        rows.append((await self.catalog.button("catalog.period.field.quota", "quota"),))
        if values.quota_mode == "limited":
            toggle = "reset_off" if values.auto_reset else "reset_on"
            actions[toggle] = {}
            rows.append((await self.catalog.button("catalog.period.action." + toggle, toggle),))
            if values.auto_reset:
                actions["reset_days"] = {}
                rows.append(
                    (await self.catalog.button("catalog.period.field.reset_days", "reset_days"),)
                )
        availability = "disable" if values.enabled else "enable"
        actions[availability] = {}
        rows.append(
            (await self.catalog.button("catalog.period.action." + availability, availability),)
        )
        if complete(values):
            actions["save"] = {}
            rows.append((await self.catalog.button("catalog.period.save", "save"),))

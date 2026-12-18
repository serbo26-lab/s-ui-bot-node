"""Source listing, assignment and confirmation use the existing screen contract."""

from datetime import UTC, datetime

from pydantic import JsonValue

from sui_bot.external_sources.edit_models import EDITABLE_PHASES, EditUnavailable, Form
from sui_bot.external_sources.impact import AudienceReads, estimate
from sui_bot.external_sources.models import (
    SourceCapacity,
    SourceConflict,
    SourceUnavailable,
    require_capacity,
)
from sui_bot.external_sources.repository import SourceCatalog
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.navigation.models import ViewState
from sui_bot.subscriptions.catalog import CatalogChanged
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.external_sources.params import (
    DETAIL,
    DIRECTORY,
    FORM,
    PAGE_SIZE,
    DetailParams,
    PageParams,
)
from sui_bot.telegram.external_sources.text import SourceText
from sui_bot.telegram.form_params import InputFormParams
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.trials.models import TrialUnavailable

REFRESH = "texts.refresh"

PREFIX = "source."


class SourceViews:
    def __init__(
        self, catalog: SourceCatalog, copy: SqlCopy, audience: AudienceReads, *, apply: bool = False
    ) -> None:
        self.catalog, self.copy, self.audience = catalog, copy, audience
        self.text = SourceText(copy)
        self.apply = apply

    async def directory(self, params: PageParams, *, back: bool) -> Screen:
        current = await self.catalog.read()
        pages = max(1, (len(current.sources) + PAGE_SIZE - 1) // PAGE_SIZE)
        page = min(params.page, pages - 1)
        actions: dict[str, dict[str, JsonValue]] = {
            "refresh": {},
            "add": {"revision": current.revision},
        }
        rows: list[tuple[ScreenButton, ...]] = []
        for index, source in enumerate(current.sources[page * PAGE_SIZE : (page + 1) * PAGE_SIZE]):
            if source.value is None:
                continue
            action = "entry_" + str(index)
            actions[action] = {"identifier": source.id}
            label = await self.copy.fill(
                "source.row",
                name=source.value.name[:30],
                status=await self.copy.text("source.status." + str(int(source.value.enabled))),
            )
            rows.append((ScreenButton(label.text, action),))
        await controls.pages(self.copy, page, pages, actions, rows, prefix=PREFIX)
        rows.append((await controls.button(self.copy, "source.add", "add"),))
        rows.append((await controls.button(self.copy, REFRESH, "refresh"),))
        await controls.tail(self.copy, rows, back=back)
        return Screen(
            await self.copy.content.get("admin.sources"),
            await self.copy.fill(
                "source.directory_with_mode",
                directory=await self.copy.fill(
                    "source.catalog_directory",
                    count=str(len(current.sources)),
                    page=str(page + 1),
                    pages=str(pages),
                ),
                mode=await self.copy.text(
                    "source.delivery.enabled" if self.apply else "source.delivery.catalog_only"
                ),
            ),
            ViewState(route=DIRECTORY, params={"page": page}, actions=actions),
            tuple(rows),
        )

    async def detail(self, identifier: int, *, back: bool) -> Screen:
        current = await self.catalog.read()
        source = next((row for row in current.sources if row.id == identifier), None)
        if source is None or source.value is None:
            raise SourceUnavailable()
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}, "check": {}}
        rows: list[tuple[ScreenButton, ...]] = []
        for action in ("assignment", "enabled", "name", "input", "remove"):
            actions[action] = {}
            rows.append((await controls.button(self.copy, PREFIX + action, action),))
        rows.append((await controls.button(self.copy, "source.check", "check"),))
        rows.append((await controls.button(self.copy, REFRESH, "refresh"),))
        await controls.tail(self.copy, rows, back=back)
        return Screen(
            await self.copy.content.get("source.detail.title"),
            await self.copy.fill(
                "source.detail",
                **await self.text.details(source.value),
                checked=await self.text.checked(source),
            ),
            ViewState(
                route=DETAIL,
                params=DetailParams(identifier=identifier, revision=current.revision).model_dump(),
                actions=actions,
            ),
            tuple(rows),
        )

    async def preview(self, form: Form) -> tuple[str, bool]:
        current = await self.catalog.read()
        if current.revision != form.request.revision:
            raise SourceConflict()
        before = next((row.value for row in current.sources if row.id == form.request.target), None)
        after = None if form.request.action == "remove" else form.draft.definition()
        values = tuple(
            row.value
            for row in current.sources
            if row.id != form.request.target and row.value is not None
        ) + ((after,) if after is not None else ())
        try:
            require_capacity(values)
        except SourceCapacity:
            return await self.copy.text("source.capacity"), False
        if form.request.action == "name" or not any(
            value is not None
            and value.enabled
            and (value.assignment.trial or value.assignment.offer_keys)
            for value in (before, after)
        ):
            count = 0
        else:
            try:
                count = estimate(await self.audience.read(now=datetime.now(UTC)), before, after)
            except PanelError, SourceUnavailable, CatalogChanged, TrialUnavailable:
                return await self.copy.text("source.impact.unavailable"), False
        return (await self.copy.fill("source.impact", count=str(count))).text, True

    async def choices(
        self,
        form: Form,
        page: int,
        actions: dict[str, dict[str, JsonValue]],
        rows: list[tuple[ScreenButton, ...]],
    ) -> None:
        if form.phase == "delivery":
            for delivery in ("links", "sub"):
                actions[delivery] = {}
                rows.append(
                    (await controls.button(self.copy, "source.delivery." + delivery, delivery),)
                )
            return
        selected = form.draft.definition().assignment
        options = dict(await self.text.options())
        # Imported references can be deselected even if the tariff no longer exists.
        options.update({key: key for key in selected.offer_keys if key not in options})
        ordered = tuple(options.items())
        pages = max(1, (len(ordered) + PAGE_SIZE - 1) // PAGE_SIZE)
        page = min(page, pages - 1)
        actions["trial"] = {"page": page}
        label = await self.copy.fill(
            "source.choice",
            selected=await self.copy.text(
                "source.selected" if selected.trial else "source.unselected"
            ),
            title=await self.copy.text("source.assign.trial"),
        )
        rows.append((ScreenButton(label.text, "trial"),))
        for index, (key, title) in enumerate(ordered[page * PAGE_SIZE : (page + 1) * PAGE_SIZE]):
            action = "offer_" + str(index)
            actions[action] = {"key": key, "page": page}
            label = await self.copy.fill(
                "source.choice",
                selected=await self.copy.text(
                    "source.selected" if key in selected.offer_keys else "source.unselected"
                ),
                title=title[:30],
            )
            rows.append((ScreenButton(label.text, action),))
        await controls.pages(self.copy, page, pages, actions, rows, prefix=PREFIX)
        actions["review"] = {"page": page}
        rows.append((await controls.button(self.copy, "source.review", "review"),))

    async def form(self, form: Form, *, page: int = 0) -> Screen:
        if form.phase not in EDITABLE_PHASES:
            raise EditUnavailable()
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {"page": page}}
        rows: list[tuple[ScreenButton, ...]] = []
        if form.phase != "preview":
            body = await self.text.prompt(form)
            if form.phase in {"delivery", "assignment"}:
                await self.choices(form, page, actions, rows)
        else:
            impact, available = await self.preview(form)
            body = await self.copy.fill(
                "source.preview",
                **await self.text.details(form.draft.definition()),
                impact=impact,
                operation=await self.copy.text("source.operation." + form.request.action),
            )
            if available:
                actions["save"] = {}
                rows.append((await controls.button(self.copy, "source.save", "save"),))
            if form.request.action not in {"enabled", "remove"}:
                actions["edit"] = {}
                rows.append((await controls.button(self.copy, "texts.edit_again", "edit"),))
        await controls.tail(self.copy, rows, back=True, back_key="texts.cancel")
        return Screen(
            await self.copy.content.get("source.form.title"),
            body,
            ViewState(
                route=FORM,
                params=InputFormParams(form_id=form.id, revision=form.revision).model_dump(),
                actions=actions,
            ),
            tuple(rows),
        )

    async def waiting(self, form: Form, key: str) -> Screen:
        rows: list[tuple[ScreenButton, ...]] = [
            (await controls.button(self.copy, REFRESH, "refresh"),)
        ]
        await controls.tail(self.copy, rows, back=True, back_key="texts.cancel")
        return Screen(
            await self.copy.content.get("source.form.title"),
            await self.copy.content.get(key),
            ViewState(
                route=FORM,
                params=InputFormParams(form_id=form.id, revision=form.revision).model_dump(),
                actions={"refresh": {}},
            ),
            tuple(rows),
        )

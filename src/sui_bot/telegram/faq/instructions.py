"""One revisioned selector for shortcuts and explicitly named FAQ routes."""

from collections.abc import Callable
from datetime import UTC, datetime

from pydantic import Field, JsonValue

from sui_bot.content.models import RichText
from sui_bot.faq import instructions
from sui_bot.faq.models import FaqConflict, FaqInvalid, FaqUnavailable
from sui_bot.faq.routes import FaqRoutes
from sui_bot.identifiers import Positive
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, ViewState
from sui_bot.telegram import controls
from sui_bot.telegram.admin.home import home_screen
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_params import Params
from sui_bot.telegram.screens import Screen, ScreenButton, ScreenPublisher

ROUTE = "admin.faq.shortcuts"


class Selection(Params):
    revision: Positive
    ids: tuple[int, ...]
    route: str | None = None
    directory: bool = False
    preview: bool = False
    page: int = Field(default=0, ge=0, strict=True)

    def changed(self, pages: instructions.Pages) -> bool:
        if self.directory:
            return False
        if self.route:
            return next(iter(self.ids), None) != pages.bindings[self.route]
        return self.ids != pages.selected

    def toggle(self, key: int) -> Selection:
        picked = tuple(i for i in self.ids if i != key)
        if key not in self.ids:
            picked = (key,) if self.route else (*picked, key)
        return self.model_copy(update={"ids": picked})


class Instructions(AdminScreens):
    def __init__(
        self, copy: SqlCopy, publisher: ScreenPublisher, administrator: Callable[[int], bool]
    ) -> None:
        super().__init__(publisher, administrator)
        self.copy = copy
        self.db = copy.content.database

    async def open(self, action: ResolvedAction, _data: str, message_id: int) -> None:
        self.require(action.view)
        pages = await instructions.snapshot(self.db)
        state = Selection(revision=pages.revision, ids=pages.selected)
        await self.show(
            action.view.actor_id,
            await self.frame(pages, state),
            parent=action.view.token,
            message_id=message_id,
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        view = action.view
        self.require(view)
        if action.name == "close":
            await self.publisher.close(
                data, view.actor_id, message_id, now=datetime.now(UTC), administrator=True
            )
            return None
        if action.name == "back":
            parent = await self.publisher.navigation.parent(
                data,
                view.actor_id,
                view.actor_id,
                message_id,
                now=datetime.now(UTC),
                administrator=True,
            )
            frame = await home_screen(self.copy.content, interface=True)
            await self.show(view.actor_id, frame, parent=parent.parent_token, message_id=message_id)
            return None
        try:
            frame = await self.step(action)
        except FaqConflict, FaqInvalid, FaqUnavailable:
            return await self.copy.text("faq.manage.conflict")
        await self.show(view.actor_id, frame, parent=view.parent_token, message_id=message_id)
        return None

    async def save(self, state: Selection) -> None:
        if state.route:
            await FaqRoutes(self.db).bind(
                state.route,
                state.ids[0] if state.ids else None,
                expected_revision=state.revision,
            )
        else:
            await instructions.replace(self.db, state.ids, state.revision)

    @staticmethod
    def select_route(action: ResolvedAction, pages: instructions.Pages) -> Selection:
        route = action.params.get("route")
        if not isinstance(route, str) or route not in pages.bindings:
            raise NavigationUnavailable()
        current = pages.bindings[route]
        return Selection(
            revision=pages.revision, ids=() if current is None else (current,), route=route
        )

    async def step(self, action: ResolvedAction) -> Screen:
        pages = await instructions.snapshot(self.db)
        state = Selection.model_validate(action.view.state.params)
        if action.name == "refresh":
            state = Selection(revision=pages.revision, ids=pages.selected)
        elif pages.revision != state.revision:
            raise FaqConflict()
        elif action.name == "save" and (state.preview or state.changed(pages)):
            await self.save(state)
            pages = await instructions.snapshot(self.db)
            state = Selection(
                revision=pages.revision, ids=pages.selected, directory=bool(state.route)
            )
        elif action.name.startswith("choose_"):
            entry = action.params.get("id")
            if type(entry) is not int:
                raise NavigationUnavailable()
            state = state.toggle(entry)
        elif action.name.startswith("route_"):
            state = self.select_route(action, pages)
        elif action.name in {"previous", "next", "edit", "preview", "clear", "bindings"}:
            state = Selection.model_validate({**state.model_dump(), **action.params})
        else:
            raise NavigationUnavailable()
        return await self.frame(pages, state)

    async def label(self, pages: instructions.Pages, entry: int | None) -> str:
        if entry is None:
            return await self.copy.text("guide.empty")
        if entry == 0:
            return await self.copy.text("guide.root")
        title = pages.titles.get(entry, "")
        if entry not in pages.visible:
            return (await self.copy.fill("guide.off", title=title)).text
        return title

    async def choices(
        self, pages: instructions.Pages, state: Selection
    ) -> list[tuple[str, dict[str, JsonValue]]]:
        result: list[tuple[str, dict[str, JsonValue]]] = []
        if state.directory:
            for route, entry in pages.bindings.items():
                label = await self.copy.fill(
                    "guide.bound", route=route, title=await self.label(pages, entry)
                )
                result.append((label.text, {"route": route}))
            return result
        entries = state.ids if state.preview else tuple(pages.titles)
        if state.route and not state.preview:
            entries = (0, *entries)
        for key in entries:
            title = await self.label(pages, key)
            if key in state.ids:
                number = str(state.ids.index(key) + 1)
                title = (
                    await self.copy.fill(
                        "guide.title",
                        order=await self.copy.fill("guide.order", number=number),
                        title=title,
                    )
                ).text
            result.append((title, {"id": key}))
        return result

    async def description(self, state: Selection, dirty: bool) -> RichText:
        if state.directory:
            return await self.copy.content.get("guide.routes")
        if state.route:
            return await self.copy.fill("guide.route", route=state.route)
        if dirty:
            return await self.copy.content.get("guide.pending" if state.ids else "guide.removing")
        return await self.copy.content.get("guide.help")

    async def frame(self, pages: instructions.Pages, state: Selection) -> Screen:
        actions: dict[str, dict[str, JsonValue]] = {}
        rows: list[tuple[ScreenButton, ...]] = []
        title = await self.copy.content.get("admin.instructions")
        dirty = state.changed(pages)
        body = await self.description(state, dirty)
        items = await self.choices(pages, state)
        page = min(state.page, max(0, (len(items) - 1) // 8))
        if state.preview:
            title = await self.copy.content.get("faq.edit.preview_title")
            if not items:
                body = await self.copy.content.get("guide.blank")
        for i, (label, params) in enumerate(items[8 * page : 8 * page + 8]):
            key = ("route_" if state.directory else "choose_") + str(i)
            if state.preview:
                key = "edit"
                params = {"preview": False, "page": 0}
            actions[key] = params
            rows.append((ScreenButton(label, key),))
        await controls.pages(
            self.copy, page, (len(items) + 7) // 8, actions, rows, prefix="reminders."
        )
        await self.selection_controls(state, dirty, actions, rows)
        return Screen(
            title,
            body,
            ViewState(route=ROUTE, params=state.model_dump(mode="json"), actions=actions),
            tuple(rows),
        )

    async def selection_controls(
        self,
        state: Selection,
        dirty: bool,
        actions: dict[str, dict[str, JsonValue]],
        rows: list[tuple[ScreenButton, ...]],
    ) -> None:
        if state.preview or dirty:
            actions["save"] = {}
            rows.append((await controls.button(self.copy, "faq.edit.save", "save"),))
        if state.preview:
            actions["edit"] = {"preview": False, "page": 0}
            rows.append((await controls.button(self.copy, "guide.edit", "edit"),))
        elif not state.directory:
            actions.update(clear={"ids": [], "page": 0}, preview={"preview": True, "page": 0})
            rows.append(
                (
                    await controls.button(self.copy, "guide.clear", "clear"),
                    await controls.button(self.copy, "guide.check", "preview"),
                )
            )
            if not state.route and not dirty:
                actions["bindings"] = {"directory": True, "page": 0}
                rows.append((await controls.button(self.copy, "guide.routes", "bindings"),))
        actions["refresh"] = {}
        refresh_key = "guide.discard" if dirty else "guide.retry"
        rows.append((await controls.button(self.copy, refresh_key, "refresh"),))
        await controls.tail(self.copy, rows, back=True, back_key="faq.edit.cancel")

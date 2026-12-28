"""Administrator selection of panel listeners and WARP profiles."""

from datetime import UTC, datetime
from hashlib import sha256

from sui_bot import local_access
from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.local_batch import LocalBatch
from sui_bot.navigation.models import ResolvedAction, View, ViewState
from sui_bot.telegram import controls
from sui_bot.telegram.catalog.controller import CatalogController
from sui_bot.telegram.form_navigation import administrative_origin
from sui_bot.telegram.form_params import Params
from sui_bot.telegram.remark_editor import scope
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.trials.settings_controller import TrialSettingsController
from sui_bot.trials.models import TrialUnavailable

ROUTE = "admin.local_access"
SIZE = 7
LOCAL_PREFIX = "local."


class Draft(Params):
    revision: int
    ids: list[int]
    inventory: str
    page: int = 0
    signature: str = ""


class Editor:
    def __init__(
        self,
        browser: CatalogController,
        trials: TrialSettingsController,
        panel: NativePanelClient | None,
        *,
        warp: bool = False,
    ) -> None:
        self.browser, self.trials = browser, trials
        self.warp = warp
        self.route = "admin.warp_profiles" if warp else ROUTE
        self.prefix = "warp." if warp else LOCAL_PREFIX
        self.copy = browser.views.copy
        self.db = self.copy.content.database
        self.batch = (
            LocalBatch(self.db, panel, warp=warp)
            if panel and getattr(panel.settings, "conditional_client_writes", False)
            else None
        )

    async def open(self, action: ResolvedAction, message_id: int) -> str | None:
        return await self.render(action.view, message_id, None)

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        view = action.view
        self.browser.require(view)
        publisher = self.browser.publisher
        if action.name == "close":
            await publisher.close(
                data, view.actor_id, message_id, now=datetime.now(UTC), administrator=True
            )
            return None
        origin, _ = await administrative_origin(
            publisher, view.actor_id, view.parent_token or "", self.browser.administrator
        )
        if action.name == "back":
            controller = self.trials if scope(origin) == "trial" else self.browser
            await controller.restore(origin, message_id)
            return None
        return await self.render(origin, message_id, action)

    async def render(self, origin: View, message: int, action: ResolvedAction | None) -> str | None:
        self.browser.require(origin)
        if not self.batch:
            return await self.copy.text(self.prefix + "unsupported")
        try:
            return await self.dispatch(origin, message, action, self.batch)
        except PanelError, GroupUnavailable, TrialUnavailable:
            return await self.copy.text(self.prefix + "unavailable")

    async def available(self, batch: LocalBatch) -> dict[int, tuple[str, str]] | None:
        if self.warp:
            return {i: ("warp", tag) for i, tag in (await batch.panel.warp_profiles()).items()}
        inventory = await batch.panel.listeners()
        if not inventory.types:
            return None
        return {i: (v.type, v.tag) for i, v in inventory.available().items()}

    async def dispatch(
        self, origin: View, message: int, action: ResolvedAction | None, batch: LocalBatch
    ) -> str | None:
        key = scope(origin)
        available = await self.available(batch)
        if available is None:
            return await self.copy.text(self.prefix + "unsupported")
        digest = sha256(repr((batch.key, sorted(available.items()))).encode()).hexdigest()
        async with self.db.connect() as conn:
            current = await batch.store.read(conn, batch.key, key)
        if self.warp and not available and not current.revision:
            return await self.copy.text("warp.empty")
        draft = Draft(revision=current.revision, ids=sorted(current.items), inventory=digest)
        name = action.name if action else ""
        if action and name != "cancel":
            draft = Draft.model_validate(action.view.state.params)
            if draft.inventory != digest or draft.revision != current.revision:
                return await self.copy.text("local.stale")
        if name in {"review", "confirm"}:
            await self.review(origin, message, batch, draft, name, available)
            return None
        if action:
            draft = toggle(draft, name, sorted(available))
        if name == "save":
            error = await self.save(batch, key, draft, available)
            if error is not None:
                return error
            await self.render(origin, message, None)
            return await self.copy.text("local.saved")
        await self.listing(origin, message, draft, available, current)
        return None

    async def save(
        self, batch: LocalBatch, key: str, draft: Draft, available: dict[int, tuple[str, str]]
    ) -> str | None:
        if (
            not self.warp
            and not draft.ids
            and not (await batch.panel.group_facts(await batch.group(key))).ready
        ):
            return await self.copy.text("local.no_nodes")
        if not set(draft.ids).issubset(available):
            raise GroupUnavailable()
        async with self.db.transaction() as conn:
            await batch.store.save(
                conn, batch.key, key, draft.revision, {i: available[i] for i in draft.ids}
            )

        return None

    async def review(
        self,
        origin: View,
        message: int,
        batch: LocalBatch,
        draft: Draft,
        name: str,
        available: dict[int, tuple[str, str]],
    ) -> None:
        key = scope(origin)
        plan = await batch.review(key)
        count = len(plan.cards)
        self.browser.require(origin)
        if name == "confirm":
            done = await batch.apply(key, plan, draft.signature, draft.revision)
            body = await self.copy.fill("local.done", done=str(done), failed=str(count - done))
            actions = ["return_list"]
        else:
            body = await self.copy.fill(
                self.prefix + "summary",
                count=str(count),
                skipped=str(plan.skipped),
                ids=await self.ids(plan.ids, available),
            )
            actions = ["confirm", "return_list"] if count else ["return_list"]
        rows: list[tuple[ScreenButton, ...]] = [
            (await controls.button(self.copy, LOCAL_PREFIX + k, k),) for k in actions
        ]
        await controls.tail(self.copy, rows, back=True)
        state = ViewState(
            route=self.route,
            params=draft.model_dump() | {"signature": plan.signature},
            actions={k: {} for k in actions},
        )
        frame = Screen(await self.copy.content.get(self.prefix + "title"), body, state, tuple(rows))
        await self.browser.show(origin.actor_id, frame, parent=origin.token, message_id=message)

    async def ids(self, ids: list[int], available: dict[int, tuple[str, str]]) -> str:
        if self.warp and ids:
            return ", ".join(
                f"{available[i][1][:36]} [{i}]" if i in available else str(i) for i in ids
            )
        return ", ".join(map(str, ids)) or await self.copy.text("local.none")

    async def listing(
        self,
        origin: View,
        message: int,
        draft: Draft,
        available: dict[int, tuple[str, str]],
        current: local_access.Selection,
    ) -> None:
        rows: list[tuple[ScreenButton, ...]] = []
        keys = sorted(available)
        start = draft.page * SIZE
        names = []
        for i in keys[start : start + SIZE]:
            kind, tag = available[i]
            text = await self.copy.fill(
                self.prefix + "toggle",
                mark="✅" if i in draft.ids else "○",
                tag=tag[:36],
                **({} if self.warp else {"kind": kind}),
                id=str(i),
            )
            name = "pick_" + str(i)
            names.append(name)
            rows.append((ScreenButton(text.text, name),))
        selected = {i: available.get(i) for i in draft.ids}
        actions = menu(draft, len(keys), current, selected != current.items)
        for k in actions:
            rows.append((await controls.button(self.copy, LOCAL_PREFIX + k, k),))
        await controls.tail(self.copy, rows, back=True)
        body = await self.copy.fill(
            self.prefix + "body",
            ids=await self.ids(draft.ids, available),
            page=str(draft.page + 1),
            pages=str(max(1, (len(keys) + SIZE - 1) // SIZE)),
        )
        state = ViewState(
            route=self.route, params=draft.model_dump(), actions={k: {} for k in names + actions}
        )
        frame = Screen(await self.copy.content.get(self.prefix + "title"), body, state, tuple(rows))
        await self.browser.show(origin.actor_id, frame, parent=origin.token, message_id=message)


def menu(draft: Draft, count: int, current: local_access.Selection, dirty: bool) -> list[str]:
    names = []
    if draft.page:
        names.append("previous")
    if (draft.page + 1) * SIZE < count:
        names.append("next")
    if draft.ids:
        names.append("clear")
    if dirty or not current.revision:
        names.extend(["save", "cancel"])
    else:
        names.append("review")
    return names


def toggle(draft: Draft, name: str, available: list[int]) -> Draft:
    ids = set(draft.ids)
    if name.startswith("pick_"):
        key = int(name.removeprefix("pick_"))
        if key not in available:
            raise GroupUnavailable()
        ids.symmetric_difference_update({key})
    elif name == "clear":
        ids.clear()
    step = {"next": 1, "previous": -1}.get(name, 0)
    return draft.model_copy(update={"ids": sorted(ids), "page": draft.page + step})

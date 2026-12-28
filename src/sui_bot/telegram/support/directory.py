"""Compact ticket lists with current identities and complete source-position paging."""

from pydantic import JsonValue

from sui_bot.content.models import RichText
from sui_bot.navigation.models import ViewState
from sui_bot.support.directory_models import TicketFilter, TicketSummary
from sui_bot.support.models import Actor
from sui_bot.support.repository import SupportRepository
from sui_bot.telegram.content import document_text, document_text_body
from sui_bot.telegram.links import user_reference
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.support.copy import SupportCopy
from sui_bot.telegram.support.params import Cursor, DirectoryParams, route


class DirectoryViews:
    def __init__(self, support: SupportRepository, copy: SupportCopy) -> None:
        self.support, self.copy = support, copy

    async def build(self, actor: Actor, params: DirectoryParams, *, back: bool) -> Screen:
        page = await self.support.directory(
            actor,
            selected=params.selected,
            query=params.query,
            after=params.after.position() if params.after is not None else None,
            owner_id=params.owner_id,
        )
        actions: dict[str, dict[str, JsonValue]] = {}
        rows: list[tuple[ScreenButton, ...]] = []
        if params.home and not actor.administrator:
            return await self._home(params, page.tickets)
        previews = []
        for index, summary in enumerate(page.tickets):
            action = f"ticket_{index}"
            actions[action] = {"ticket_id": summary.ticket.id}
            caption, preview = await self._row(summary, actor.administrator)
            rows.append((ScreenButton(caption, action),))
            if preview is not None:
                previews.append(preview)
        rows.extend(await self._filters(params.selected, actions, actor.administrator))
        actions["refresh"] = {}
        actions["search"] = {}
        rows.append(
            (
                ScreenButton(await self.copy.text("support.search.button"), "search"),
                ScreenButton(await self.copy.text("support.refresh"), "refresh"),
            )
        )
        if params.query is not None:
            actions["clear_search"] = {}
            rows.append(
                (ScreenButton(await self.copy.text("support.search.clear"), "clear_search"),)
            )
        if page.next_position is not None:
            cursor = Cursor.from_position(page.next_position)
            actions["next"] = {"after": cursor.model_dump(mode="json")}
            rows.append((ScreenButton(await self.copy.text("support.next"), "next"),))
        if back:
            rows.append((ScreenButton(await self.copy.text("button.back"), "back"),))
        rows.append((ScreenButton(await self.copy.text("button.close"), "close"),))
        body = await self._heading(actor, params)
        if previews:
            body = document_text(body, RichText("\n".join(previews)))
        if not page.tickets:
            body = await self.copy.fill("support.directory.empty", context=body)
        return Screen(
            await self.copy.content.get("support.directory.title"),
            body,
            ViewState(
                route=route(actor.administrator),
                params=params.model_dump(mode="json"),
                actions=actions,
            ),
            tuple(rows),
        )

    async def _heading(self, actor: Actor, params: DirectoryParams) -> RichText:
        label = await self.filter_label(params.selected, actor.administrator)
        if not actor.administrator and not params.query:
            body = await self.copy.fill("ux.history.title", selected=label)
        else:
            body = await self.copy.fill(
                "support.directory.body",
                filter=label,
                query=params.query or await self.copy.text("support.search.none"),
            )
        if params.owner_id is not None:
            body = await self.copy.fill(
                "support.directory.owner", context=body, tgid=user_reference(params.owner_id)
            )
        return body

    async def filter_label(self, selected: TicketFilter, administrator: bool) -> str:
        if not administrator and selected == TicketFilter.ANSWERED:
            return await self.copy.text("ux.history.answered")
        return await self.copy.text("support.filter." + selected.value)

    async def _filters(
        self, active: TicketFilter, actions: dict[str, dict[str, JsonValue]], administrator: bool
    ) -> list[tuple[ScreenButton, ...]]:
        filters = []
        for selected in TicketFilter:
            action = "filter_" + selected.value
            actions[action] = {"selected": selected.value}
            label = await self.filter_label(selected, administrator)
            if selected == active:
                label = (await self.copy.fill("support.filter.selected", label=label)).text
            filters.append(ScreenButton(label, action))
        return [tuple(filters[:2]), tuple(filters[2:])]

    async def _home(self, params: DirectoryParams, tickets: tuple[TicketSummary, ...]) -> Screen:
        current = tickets[0].ticket if tickets else None
        actions: dict[str, dict[str, JsonValue]] = {"filter_all": {"home": False}}
        if current is None or current.status == "closed":
            body = await self.copy.content.get("support.home.welcome")
            primary = ScreenButton(
                await self.copy.text("support.input.create_button"), "create", style="primary"
            )
            actions["create"] = {}
        else:
            body = await self.copy.fill(
                "support.home.active",
                ticket=str(current.id),
                updated=await self.copy.stamp(current.updated_at),
                status=await self.copy.text("support.customer." + current.status),
                subject=current.subject or await self.copy.text("support.subject.missing"),
            )
            answered = current.status == "answered"
            body = document_text_body(
                body,
                await self.copy.content.get(
                    "ux.support.continue" if answered else "ux.support.wait"
                ),
            )
            primary = ScreenButton(
                await self.copy.text("ux.support.answer" if answered else "support.home.continue"),
                "ticket_0",
                style="primary",
            )
            actions["ticket_0"] = {"ticket_id": current.id}
        return Screen(
            await self.copy.content.get("support.home.title"),
            body,
            ViewState(route=route(False), params=params.model_dump(mode="json"), actions=actions),
            (
                (primary,),
                (ScreenButton(await self.copy.text("support.home.history"), "filter_all"),),
                (ScreenButton(await self.copy.text("button.close"), "close"),),
            ),
        )

    async def _row(self, summary: TicketSummary, administrator: bool) -> tuple[str, str | None]:
        current = summary.ticket
        identity = (
            "@" + summary.current_username if summary.current_username else str(current.user_id)
        )
        subject = current.subject or await self.copy.text("support.subject.missing")
        compact = " ".join(subject.split())
        width = 29 if administrator else 32
        if len(compact) > width:
            compact = compact[: width - 1].rstrip() + "…"
        date = await self.copy.format_time(current.updated_at, "support.directory.time")
        if not administrator:
            preview = await self.copy.fill(
                "support.directory.preview", ticket=str(current.id), date=date, subject=compact
            )
            return (
                await self.copy.fill(
                    "support.customer.row",
                    status=await self.copy.text("support.status.icon." + current.status),
                    ticket=str(current.id),
                    date=date,
                    subject=compact,
                    state=await self.copy.text("ux.history." + current.status),
                )
            ).text, preview.text
        return (
            await self.copy.fill(
                "support.directory.unread" if summary.unseen_messages else "support.directory.row",
                ticket=str(current.id),
                status=await self.copy.text("support.status.icon." + current.status),
                identity=identity if len(identity) <= 17 else identity[:16] + "…",
                subject=compact,
                unseen=str(summary.unseen_messages),
                date=date,
            )
        ).text, None

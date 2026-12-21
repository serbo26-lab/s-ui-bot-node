"""Complete native history plus an ordinary-media plan, never file placeholders."""

from dataclasses import dataclass, field
from typing import Any

from aiogram.methods import SendMessage
from aiogram.methods.base import TelegramMethod
from aiogram.types import (
    InputRichBlockBlockQuotation,
    InputRichBlockParagraph,
    InputRichBlockUnion,
    InputRichMessage,
    MessageEntity,
)

from sui_bot.content.media import Attachment
from sui_bot.content.models import RichText, utf16_length
from sui_bot.content.splitting import split
from sui_bot.navigation.models import ViewState
from sui_bot.support.media import MediaUnavailable, stored_media
from sui_bot.support.models import Actor, Displayed, Status, TicketHistory, TicketMessage
from sui_bot.support.repository import SupportRepository
from sui_bot.support.sources import subject_hash
from sui_bot.telegram.content import document_text
from sui_bot.telegram.links import user_reference
from sui_bot.telegram.media import attachment_methods, rich_attachment
from sui_bot.telegram.native_text import blocks
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.support.copy import SupportCopy
from sui_bot.telegram.support.params import HistoryParams, route

PAGE_TEXT_BUDGET = 24_000
PAGE_METHOD_BUDGET = 112


def text_methods(recipient_id: int, value: RichText) -> list[TelegramMethod[Any]]:
    return [
        SendMessage(
            chat_id=recipient_id,
            text=chunk.text,
            entities=[MessageEntity.model_validate(entity.to_dict()) for entity in chunk.entities],
            parse_mode=None,
        )
        for chunk in split(value)
    ]


@dataclass(frozen=True)
class Entry:
    source: TicketMessage = field(repr=False)
    heading: RichText = field(repr=False)
    body: RichText = field(repr=False)
    attachments: tuple[Attachment, ...] = field(repr=False)
    accessible: bool = True

    def native(self) -> list[InputRichBlockUnion] | None:
        heading = blocks(self.heading)
        if heading is None:
            return None
        if self.attachments:
            for attachment in self.attachments:
                media = rich_attachment(attachment)
                if media is None:
                    return None
                heading.extend(media)
            return heading
        body = blocks(self.body)
        if body is None:
            return None
        if body and all(isinstance(part, InputRichBlockParagraph) for part in (*heading, *body)):
            return [InputRichBlockBlockQuotation(blocks=[*heading, *body])]
        return [*heading, *body]

    def ordinary(self, recipient_id: int) -> list[TelegramMethod[Any]]:
        if not self.attachments:
            return text_methods(recipient_id, document_text(self.heading, self.body))
        result = text_methods(recipient_id, self.heading)
        for attachment in self.attachments:
            result.extend(attachment_methods(recipient_id, attachment))
        return result


@dataclass(frozen=True)
class HistoryScreen:
    controls: Screen
    entries: tuple[Entry, ...] = field(repr=False)
    displayed: tuple[Displayed, ...]
    subject_hash: str | None = field(repr=False)

    def native(self) -> InputRichMessage | None:
        rendered = blocks(document_text(self.controls.title, self.controls.body))
        if rendered is None:
            return None
        for entry in self.entries:
            native = entry.native()
            if native is None:
                return None
            rendered.extend(native)
        return InputRichMessage(blocks=rendered, skip_entity_detection=True)

    def ordinary(self, recipient_id: int) -> list[TelegramMethod[Any]]:
        result = text_methods(recipient_id, document_text(self.controls.title, self.controls.body))
        for entry in self.entries:
            result.extend(entry.ordinary(recipient_id))
        return result


class HistoryViews:
    def __init__(
        self, support: SupportRepository, copy: SupportCopy, *, profile_available: bool = False
    ) -> None:
        self.support, self.copy = support, copy
        self.profile_available = profile_available

    async def build(self, actor: Actor, params: HistoryParams, *, back: bool) -> HistoryScreen:
        snapshot = await self.support.snapshot(actor, params.ticket_id, before=params.before)
        selected = list(snapshot.messages)
        size = sum(utf16_length(item.body.text) for item in selected)
        while len(selected) > 1 and size > PAGE_TEXT_BUDGET:
            size -= utf16_length(selected.pop(0).body.text)
        prepared: list[Entry] = []
        for item in selected:
            prepared.append(await self._entry(item, actor.administrator))
        sizes = [len(item.ordinary(actor.user_id)) for item in prepared]
        while len(prepared) > 1 and sum(sizes) > PAGE_METHOD_BUDGET:
            prepared.pop(0)
            selected.pop(0)
            sizes.pop(0)
        entries = tuple(prepared)
        current = snapshot.ticket
        summary = await self._summary(actor, snapshot, entries)
        actions, rows = await self._ticket_controls(current.status, actor.administrator)
        await self._refresh_action(snapshot, actions, rows)
        await self._paging(params, snapshot, entries, actions, rows, back=back)
        await self._footer(params, actions, rows, back=back and not snapshot.has_newer)
        title = await self.copy.fill("support.history.title", ticket=str(current.id))
        # A saved cursor from an earlier release has no reliable page number.
        if (params.before is None and "older" in actions) or params.page > 1:
            title = await self.copy.fill("ux.thread.page", title=title, page=str(params.page))
        controls = Screen(
            title,
            summary,
            ViewState(
                route=route(actor.administrator, history=True),
                params=params.model_copy(
                    update={"revision": current.revision, "presentation": "native"}
                ).model_dump(mode="json"),
                actions=actions,
            ),
            tuple(rows),
        )
        return HistoryScreen(
            controls,
            entries,
            tuple(
                Displayed(item.source.id, item.source.content_revision)
                for item in entries
                if item.accessible and not item.source.is_note
            ),
            subject_hash(current.subject),
        )

    async def _refresh_action(
        self,
        snapshot: TicketHistory,
        actions: dict[str, dict[str, Any]],
        rows: list[tuple[ScreenButton, ...]],
    ) -> None:
        if snapshot.has_newer or snapshot.ticket.status == "closed":
            return
        actions["refresh"] = {}
        refresh = ScreenButton(await self.copy.text("support.refresh"), "refresh")
        if "note" in actions:
            rows.append((refresh,))
        else:
            rows[0] = (*rows[0], refresh)

    async def _paging(
        self,
        params: HistoryParams,
        snapshot: TicketHistory,
        entries: tuple[Entry, ...],
        actions: dict[str, dict[str, Any]],
        rows: list[tuple[ScreenButton, ...]],
        *,
        back: bool,
    ) -> None:
        navigation = []
        if entries and (snapshot.has_older or len(entries) < len(snapshot.messages)):
            actions["older"] = {"before": entries[0].source.id}
            navigation.append(ScreenButton(await self.copy.text("support.history.older"), "older"))
        if snapshot.has_newer:
            if back and params.page > 2:
                navigation.append(ScreenButton(await self.copy.text("ux.thread.newer"), "back"))
            actions["latest"] = {}
            rows.insert(
                0, (ScreenButton(await self.copy.text("support.history.latest"), "latest"),)
            )
        if navigation:
            rows.insert(0, tuple(navigation))

    async def _footer(
        self,
        params: HistoryParams,
        actions: dict[str, dict[str, Any]],
        rows: list[tuple[ScreenButton, ...]],
        *,
        back: bool,
    ) -> None:
        footer = []
        if params.directory_token is not None:
            actions["directory"] = {}
            footer.append(
                ScreenButton(await self.copy.text("support.history.directory"), "directory")
            )
        if back:
            label = "support.history.previous" if footer else "button.back"
            footer.append(ScreenButton(await self.copy.text(label), "back"))
        if len(footer) == 2:
            rows.append(tuple(footer))
            footer = []
        rows.append((*footer, ScreenButton(await self.copy.text("button.close"), "close")))

    async def _summary(
        self, actor: Actor, snapshot: TicketHistory, entries: tuple[Entry, ...]
    ) -> RichText:
        current = snapshot.ticket
        subject = current.subject or await self.copy.text("support.subject.missing")
        if actor.administrator:
            summary = await self.copy.fill(
                "support.history.summary",
                subject=subject,
                status=await self.copy.text("support.history.status." + current.status),
                tgid=user_reference(current.user_id),
                username="@" + snapshot.current_username
                if snapshot.current_username
                else await self.copy.text("support.username.missing"),
                created=await self.copy.stamp(current.created_at),
                updated=await self.copy.stamp(current.updated_at),
            )
        else:
            status = "support.customer." + current.status
            if snapshot.has_newer:
                status = "support.history.newer"
            elif current.status == "answered" and entries and not entries[-1].accessible:
                status = "support.history.media_unavailable"
            summary = await self.copy.fill(
                "support.customer.summary",
                created=await self.copy.stamp(current.created_at),
                updated=await self.copy.stamp(current.updated_at),
                subject=subject,
                status=await self.copy.text(status),
            )
        return summary

    async def _ticket_controls(
        self,
        status: Status,
        administrator: bool,
    ) -> tuple[dict[str, dict[str, Any]], list[tuple[ScreenButton, ...]]]:
        actions: dict[str, dict[str, Any]] = {}
        rows: list[tuple[ScreenButton, ...]] = []
        if status != "closed":
            actions["reply"] = {}
            rows.append(
                (
                    ScreenButton(
                        await self.copy.text("support.input.reply_button"), "reply", style="primary"
                    ),
                )
            )
        if administrator:
            actions["note"] = {}
            note = ScreenButton(await self.copy.text("support.input.note_button"), "note")
            if rows:
                rows[0] = (*rows[0], note)
            else:
                rows.append((note,))
        lifecycle = "reopen_ticket" if status == "closed" else "close_ticket"
        actions[lifecycle] = {}
        rows.append(
            (
                ScreenButton(
                    await self.copy.text("support.lifecycle.button." + lifecycle), lifecycle
                ),
            )
        )
        if administrator and self.profile_available:
            actions["profile"] = {}
            rows.append((ScreenButton(await self.copy.text("admin.profile.title"), "profile"),))
        return actions, rows

    async def _entry(self, item: TicketMessage, administrator: bool) -> Entry:
        heading = await self.copy.fill(
            "support.history.system_entry"
            if item.sender_role == "system" or not administrator
            else "support.history.entry",
            author=await self.copy.text(
                "support.author.you"
                if not administrator and item.sender_role == "user"
                else "support.author." + item.sender_role
            ),
            sender=user_reference(item.sender_user_id)
            if administrator and item.sender_user_id
            else "",
            date=await self.copy.stamp(item.created_at),
        )
        body = item.body
        if item.sender_role == "system":
            if body.text == "support.event.auto_closed":
                body = await self.copy.content.get(body.text)
            return Entry(item, heading, body, ())
        try:
            media = stored_media(
                item.content_type, body, item.file_id, item.file_name, item.mime_type
            )
        except MediaUnavailable:
            unavailable = await self.copy.content.get("support.history.media_unavailable")
            return Entry(item, heading, document_text(body, unavailable), (), accessible=False)
        return Entry(item, heading, body, tuple(media))

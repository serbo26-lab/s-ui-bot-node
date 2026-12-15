"""Search, recipient, formatted preview and durable delivery result share one card."""

from pydantic import JsonValue

from sui_bot.content.models import RichText
from sui_bot.content.splitting import split
from sui_bot.direct_messages.models import DirectMessageUnavailable, Form
from sui_bot.direct_messages.recipients import Recipients
from sui_bot.navigation.models import ViewState
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.delivery.repository import DeliveryRepository
from sui_bot.telegram.direct_messages.params import FORM, PREFIX, FormParams, Position
from sui_bot.telegram.links import user_reference
from sui_bot.telegram.screens import Screen, ScreenButton


class DirectMessageViews:
    def __init__(
        self, copy: SqlCopy, recipients: Recipients, deliveries: DeliveryRepository
    ) -> None:
        self.copy, self.recipients, self.deliveries = copy, recipients, deliveries

    async def recipient(self, form: Form) -> RichText:
        if form.recipient is None:
            raise DirectMessageUnavailable()
        username = (
            "@" + form.recipient.username
            if form.recipient.username is not None
            else await self.copy.text(PREFIX + ".no_username")
        )
        return await self.copy.fill(
            PREFIX + ".recipient",
            tgid=user_reference(form.recipient.telegram_id),
            username=username,
        )

    async def build(self, form: Form, params: FormParams) -> Screen:
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}}
        rows: list[tuple[ScreenButton, ...]] = []
        params = params.model_copy(update={"revision": form.revision})
        if form.phase == "recipient":
            body = await self.copy.content.get(PREFIX + ".query.prompt")
        elif form.phase == "choose":
            body = await self._choices(form, params, actions, rows)
        elif form.phase == "body":
            body = await self.copy.fill(
                PREFIX + ".text.prompt", recipient=await self.recipient(form)
            )
        elif form.phase == "preview":
            body, params = await self._preview(form, params, actions, rows)
        elif form.phase == "saved" and form.delivery_job is not None:
            job = await self.deliveries.get(form.delivery_job)
            body = await self.copy.fill(
                PREFIX + ".result",
                recipient=await self.recipient(form),
                outcome=await self.copy.content.get(PREFIX + ".result." + job.phase),
            )
        else:
            raise DirectMessageUnavailable()
        rows.append((await controls.button(self.copy, PREFIX + ".refresh", "refresh"),))
        await controls.tail(
            self.copy,
            rows,
            back=True,
            back_key="button.back" if form.phase == "saved" else PREFIX + ".cancel",
        )
        return Screen(
            await self.copy.content.get(PREFIX + ".title"),
            body,
            ViewState(route=FORM, params=params.model_dump(mode="json"), actions=actions),
            tuple(rows),
        )

    async def _choices(
        self,
        form: Form,
        params: FormParams,
        actions: dict[str, dict[str, JsonValue]],
        rows: list[tuple[ScreenButton, ...]],
    ) -> RichText:
        if form.query is None:
            raise DirectMessageUnavailable()
        page = await self.recipients.choices(
            form.query, params.after.directory() if params.after else None
        )
        for index, known in enumerate(page.customers):
            action = "choose_" + str(index)
            actions[action] = {"telegram_id": known.telegram_id}
            label = await self.copy.fill(
                PREFIX + ".match",
                tgid=str(known.telegram_id),
                username="@" + (known.username or ""),
            )
            rows.append((ScreenButton(label.text, action),))
        if page.next_position is not None:
            target = page.next_position
            actions["matches_next"] = {
                "after": Position(
                    seen=target.last_seen_at, telegram_id=target.telegram_id
                ).model_dump(mode="json")
            }
            rows.append(
                (await controls.button(self.copy, PREFIX + ".matches_next", "matches_next"),)
            )
        if params.after is not None:
            actions["matches_first"] = {"after": None}
            rows.append(
                (await controls.button(self.copy, PREFIX + ".matches_first", "matches_first"),)
            )
        return await self.copy.fill(PREFIX + ".matches", count=str(page.total))

    async def _preview(
        self,
        form: Form,
        params: FormParams,
        actions: dict[str, dict[str, JsonValue]],
        rows: list[tuple[ScreenButton, ...]],
    ) -> tuple[RichText, FormParams]:
        parts = split(form.body, 2600)
        page = min(params.text_page, len(parts) - 1)
        body = await self.copy.fill(
            PREFIX + ".preview",
            recipient=await self.recipient(form),
            text=parts[page],
            page=str(page + 1),
            pages=str(len(parts)),
        )
        actions.update({"confirm": {}, "edit": {}})
        rows.append((await controls.button(self.copy, PREFIX + ".confirm", "confirm"),))
        rows.append((await controls.button(self.copy, PREFIX + ".edit", "edit"),))
        await controls.text_pages(self.copy, page, len(parts), actions, rows, prefix=PREFIX)
        return body, params.model_copy(update={"text_page": page})

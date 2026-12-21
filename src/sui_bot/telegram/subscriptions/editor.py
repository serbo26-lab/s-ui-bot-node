"""A menu action or a newer prompt supersedes unfinished note input."""

from datetime import UTC, datetime

from aiogram.types import Message, Update

from sui_bot.interaction.models import InputContext, InputUnavailable
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, ViewState
from sui_bot.telegram.content import send_text
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.subscriptions.controller import SubscriptionController
from sui_bot.telegram.subscriptions.notes import NOTE
from sui_bot.telegram.subscriptions.params import SubscriptionParams


class NoteEditor:
    def __init__(self, cards: SubscriptionController, inputs: InputCoordinator) -> None:
        self.cards, self.inputs = cards, inputs
        self.copy = cards.views.copy
        self.notes = cards.views.notes
        inputs.register(NOTE)

    async def owned(self, actor: int, client: int) -> bool:
        card = await self.cards.views.lookup(actor, client)
        return card is not None and card.access.client.id == client

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        actor = action.view.actor_id
        update = action.source_update_id
        client = action.view.state.params.get("client_id")
        if type(client) is not int or update is None or action.view.requires_admin:
            raise NavigationUnavailable()
        if action.name == "cancel_note":
            await self.cards.show(actor, SubscriptionParams(client_id=client), message_id)
            return None
        if not await self.owned(actor, client):
            return await self.copy.text("access.unavailable")
        if action.name == "delete_note":
            context = await self.inputs.current(actor, now=datetime.now(UTC))
            if (
                not context
                or context.id != action.view.state.params.get("context")
                or context.reference != f"{self.notes.scope}:{client}:{message_id}"
            ):
                raise NavigationUnavailable()
            await self.notes.save(self.inputs, context, update, client, "")
            await self.cards.show(actor, SubscriptionParams(client_id=client), message_id)
        elif action.name == "note":
            await self.prompt(actor, client, message_id, update)
        else:
            raise NavigationUnavailable()
        return None

    async def prompt(self, actor: int, client: int, message: int, update: int) -> None:
        current = await self.notes.read(actor, client)
        context = await self.notes.begin(self.inputs, actor, client, message, update)
        actions = ["cancel_note"]
        if current:
            actions.insert(0, "delete_note")
        rows = tuple(
            [(ScreenButton(await self.copy.text("access.note." + key), key),) for key in actions]
        )
        screen = Screen(
            await self.copy.content.get("access.note.button"),
            await self.copy.fill("access.note.prompt", note=current),
            ViewState(
                route=NOTE,
                params={"client_id": client, "context": context.id},
                actions={k: {} for k in actions},
            ),
            rows,
        )
        try:
            await self.cards.publisher.show(
                actor, screen, now=datetime.now(UTC), message_id=message
            )
        except Exception:
            async with self.notes.database.transaction() as conn:
                await conn.execute("DELETE FROM input_contexts WHERE id=?", (context.id,))
            raise

    async def capture(
        self, message: Message, input_context: InputContext, event_update: Update
    ) -> None:
        actor = input_context.actor_id
        async with self.cards.locks.hold(actor):
            scope, client, message_id = input_context.reference.split(":")
            if scope != self.notes.scope or not self.cards.allowed(actor):
                return
            text = (message.text or "").strip()
            if not 1 <= len(text) <= 100 or not text.isprintable():
                await send_text(
                    self.cards.publisher.bot,
                    actor,
                    await self.copy.content.get("access.note.invalid"),
                )
                return
            if not await self.owned(actor, int(client)):
                await send_text(
                    self.cards.publisher.bot,
                    actor,
                    await self.copy.content.get("access.unavailable"),
                )
                return
            try:
                await self.notes.save(
                    self.inputs, input_context, event_update.update_id, int(client), text
                )
            except InputUnavailable:
                return
            await self.cards.show(actor, SubscriptionParams(client_id=int(client)), int(message_id))

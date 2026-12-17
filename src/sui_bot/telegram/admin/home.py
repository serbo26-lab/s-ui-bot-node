"""One administrative home screen and explicit feature delegation."""

from collections.abc import Callable
from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.types import Message

from sui_bot.content.repository import ContentRepository
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, ViewState
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.navigation import ActionHandler
from sui_bot.telegram.screens import Screen, ScreenButton, ScreenPublisher

HOME = "admin.home"
ENTRIES = (
    "monitoring",
    "payments",
    "support",
    "sales",
    "broadcast",
    "direct_message",
    "interface",
    "users",
    "proxies",
)


INTERFACE = ("menu", "welcome", "instructions", "faq", "information", "reminders", "texts")


async def home_screen(content: ContentRepository, *, interface: bool = False) -> Screen:
    entries = INTERFACE if interface else ENTRIES
    rows = []
    for name in entries:
        rows.append((ScreenButton((await content.get("admin." + name)).text, name),))
    if interface:
        rows.append((ScreenButton((await content.get("button.back")).text, "back"),))
    rows.append((ScreenButton((await content.get("button.close")).text, "close"),))
    return Screen(
        await content.get("admin.interface" if interface else "menu.admin"),
        await content.get("admin.home.description"),
        ViewState(
            route=HOME,
            params={"interface": True} if interface else {},
            actions={name: {} for name in entries},
        ),
        tuple(rows),
    )


class AdminHome:
    def __init__(
        self,
        publisher: ScreenPublisher,
        content: ContentRepository,
        administrator: Callable[[int], bool],
        entries: dict[str, ActionHandler],
        locks: ActorLocks,
    ) -> None:
        if set(entries) != (set(ENTRIES) - {"interface"}) | set(INTERFACE):
            raise ValueError("All administrative entry points must have a handler")
        self.publisher, self.content, self.administrator = publisher, content, administrator
        self.entries = dict(entries)
        self.locks = locks

    async def open_message(self, message: Message) -> None:
        actor = private_actor(message)
        if actor is not None and self.administrator(actor.id):
            async with self.locks.hold(actor.id):
                await self.publisher.show(
                    actor.id,
                    await home_screen(self.content),
                    now=datetime.now(UTC),
                    requires_admin=True,
                    administrator=True,
                )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        if not self.administrator(action.view.actor_id):
            raise NavigationUnavailable()
        if action.name == "close":
            await self.publisher.close(
                data, action.view.actor_id, message_id, now=datetime.now(UTC), administrator=True
            )
            return None
        interface = bool(action.view.state.params.get("interface"))
        if action.name == ("back" if interface else "interface"):
            await self.publisher.show(
                action.view.actor_id,
                await home_screen(self.content, interface=not interface),
                now=datetime.now(UTC),
                message_id=message_id,
                parent_token=None if interface else action.view.token,
                requires_admin=True,
                administrator=True,
            )
            return None
        if action.name not in (INTERFACE if interface else ENTRIES):
            raise NavigationUnavailable()
        selected = self.entries.get(action.name)
        if selected is None:
            raise NavigationUnavailable()
        return await selected(action, data, message_id)


class AdminLabel(BaseFilter):
    def __init__(self, content: ContentRepository) -> None:
        self.content = content

    async def __call__(self, message: Message) -> bool:
        return (
            message.text is not None and message.text == (await self.content.get("menu.admin")).text
        )


def router(controller: AdminHome) -> Router:
    result = Router(name="administrative_home")
    result.message.filter(F.chat.type == "private")
    result.message.register(controller.open_message, Command("admin"))
    result.message.register(controller.open_message, AdminLabel(controller.content))
    return result

"""Publish one navigation context per editable message, without live unbound controls."""

from dataclasses import dataclass, field
from datetime import datetime

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from sui_bot.content.models import RichText, utf16_length
from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import View, ViewState
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.telegram.content import document_text, edit_document, send_document


@dataclass(frozen=True)
class ScreenButton:
    label: str
    action: str | None = None
    url: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if not self.label or (self.action is None) == (self.url is None):
            raise ValueError("A screen button needs one action or URL and a nonempty label")


@dataclass(frozen=True)
class Screen:
    title: RichText
    body: RichText = field(repr=False)
    state: ViewState
    buttons: tuple[tuple[ScreenButton, ...], ...]


class ScreenPublisher:
    def __init__(self, bot: Bot, navigation: NavigationRepository) -> None:
        self.bot, self.navigation = bot, navigation

    async def show(
        self,
        actor_id: int,
        screen: Screen,
        *,
        now: datetime,
        parent_token: str | None = None,
        message_id: int | None = None,
        requires_admin: bool = False,
        administrator: bool = False,
    ) -> View:
        value = document_text(screen.title, screen.body)
        if not 1 <= utf16_length(value.text) <= 4096:
            raise ValueError("A screen must fit one complete Telegram message")
        view = await self.prepare(
            actor_id,
            screen,
            now=now,
            parent_token=parent_token,
            requires_admin=requires_admin,
            administrator=administrator,
        )
        if message_id is None:
            messages = await send_document(self.bot, actor_id, screen.title, screen.body)
            message_id = messages[0].message_id
            await self.navigation.bind(
                view.token, actor_id, actor_id, message_id, now=now, administrator=administrator
            )
        else:
            # Supersede previous callbacks before I/O. Unknown edit outcomes stay inert.
            await self.navigation.bind(
                view.token, actor_id, actor_id, message_id, now=now, administrator=administrator
            )
            await edit_document(self.bot, actor_id, message_id, screen.title, screen.body)
        await self.bot.edit_message_reply_markup(
            chat_id=actor_id, message_id=message_id, reply_markup=self.markup(screen, view.token)
        )
        return View(
            view.token,
            view.actor_id,
            view.chat_id,
            message_id,
            view.state,
            view.parent_token,
            view.requires_admin,
            view.created_at,
            view.expires_at,
        )

    async def prepare(
        self,
        actor_id: int,
        screen: Screen,
        *,
        now: datetime,
        parent_token: str | None = None,
        requires_admin: bool = False,
        administrator: bool = False,
    ) -> View:
        """Prepare an inert context; specialized content publishers bind after persistence."""
        self._validate_controls(screen, parent_token)
        return await self.navigation.create(
            actor_id,
            actor_id,
            screen.state,
            now=now,
            parent_token=parent_token,
            requires_admin=requires_admin,
            administrator=administrator,
        )

    @staticmethod
    def markup(screen: Screen, token: str) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text=button.label,
                        url=button.url,
                        callback_data=callback_data(token, button.action)
                        if button.action
                        else None,
                    )
                    for button in row
                ]
                for row in screen.buttons
            ]
        )

    @staticmethod
    def _validate_controls(screen: Screen, parent_token: str | None) -> None:
        # Validate all controls before sending or changing the current binding.
        allowed = set(screen.state.actions) | {"close"}
        if parent_token is not None:
            allowed.add("back")
        for row in screen.buttons:
            for button in row:
                if button.action is not None and button.action not in allowed:
                    raise ValueError("Screen button has no registered action or origin")

    async def close(
        self, data: str, actor_id: int, message_id: int, *, now: datetime, administrator: bool
    ) -> None:
        await self.navigation.close(
            data, actor_id, actor_id, message_id, now=now, administrator=administrator
        )
        try:
            await self.bot.delete_message(actor_id, message_id)
        except TelegramBadRequest:
            await self.bot.edit_message_reply_markup(
                chat_id=actor_id,
                message_id=message_id,
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[]),
            )

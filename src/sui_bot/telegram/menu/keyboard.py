"""Menu order, administrator visibility and disabled entries use the same policy snapshot."""

from collections.abc import Awaitable, Callable

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup, ReplyKeyboardRemove

from sui_bot.content.repository import ContentRepository
from sui_bot.features.models import MENU_FEATURES, Feature, FeatureUnavailable
from sui_bot.features.repository import FeatureRepository

MENU_PREFIX = "menu."


class MenuKeyboard:
    def __init__(
        self,
        content: ContentRepository,
        policy: FeatureRepository,
        administrator: Callable[[int], bool],
        trial_available: Callable[[int], Awaitable[bool]] | None = None,
    ) -> None:
        self.content, self.policy, self.administrator = content, policy, administrator
        self.trial_available = trial_available

    async def build(self, actor_id: int) -> ReplyKeyboardMarkup | ReplyKeyboardRemove:
        try:
            state = await self.policy.get()
            selected = [item for item in MENU_FEATURES if state.root_enabled(item)]
        except FeatureUnavailable:
            selected = []
        if (
            Feature.TRIAL in selected
            and self.trial_available is not None
            and not await self.trial_available(actor_id)
        ):
            selected.remove(Feature.TRIAL)
        keys = [MENU_PREFIX + item.value for item in selected]
        if self.administrator(actor_id):
            keys.append("menu.admin")
        if not keys:
            return ReplyKeyboardRemove(remove_keyboard=True)
        keys.append("menu.placeholder")
        labels = [value.text for value in await self.content.get_many(tuple(keys))]
        captions = dict(zip(keys, labels, strict=True))
        rows: list[list[KeyboardButton]] = []
        layout = (
            ("trial",),
            ("catalog", "subscriptions"),
            ("profile", "support"),
            ("faq", "proxy"),
            ("information",),
            ("admin",),
        )
        for group in layout:
            buttons = [
                KeyboardButton(
                    text=captions[MENU_PREFIX + name],
                    style="primary" if name == "subscriptions" else None,
                )
                for name in group
                if captions.get(MENU_PREFIX + name)
            ]
            if buttons:
                rows.append(buttons)
        if not rows:
            return ReplyKeyboardRemove(remove_keyboard=True)
        return ReplyKeyboardMarkup(
            keyboard=rows,
            resize_keyboard=True,
            is_persistent=False,
            one_time_keyboard=False,
            input_field_placeholder=captions["menu.placeholder"].strip()[:64] or None,
        )

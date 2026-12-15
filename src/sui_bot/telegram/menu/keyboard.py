"""Menu order, administrator visibility and disabled entries use the same policy snapshot."""

from collections.abc import Awaitable, Callable

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup, ReplyKeyboardRemove

from sui_bot.content.repository import ContentRepository
from sui_bot.features.models import MENU_FEATURES, Feature, FeatureUnavailable
from sui_bot.features.repository import FeatureRepository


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
        keys = ["menu." + item.value for item in selected]
        if self.administrator(actor_id):
            keys.append("menu.admin")
        if not keys:
            return ReplyKeyboardRemove(remove_keyboard=True)
        labels = [value.text for value in await self.content.get_many(tuple(keys))]
        rows: list[list[KeyboardButton]] = []
        if selected and selected[0] == Feature.TRIAL:
            rows.append([KeyboardButton(text=labels.pop(0))])
        rows.extend(
            [KeyboardButton(text=value) for value in labels[index : index + 2]]
            for index in range(0, len(labels), 2)
        )
        return ReplyKeyboardMarkup(
            keyboard=rows, resize_keyboard=True, is_persistent=True, one_time_keyboard=False
        )

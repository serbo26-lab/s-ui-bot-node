"""Menu order, administrator visibility and disabled entries use the same policy snapshot."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup, ReplyKeyboardRemove

from sui_bot.content.repository import ContentRepository
from sui_bot.features.models import MENU_FEATURES, FeatureUnavailable
from sui_bot.features.repository import FeatureRepository
from sui_bot.telegram.menu.receipts.models import Keyboard
from sui_bot.trials.issuance import TrialMenuPage

TrialAvailability = Callable[[int, TrialMenuPage | None], Awaitable[bool]]
MENU_PREFIX = "menu."


@dataclass(frozen=True)
class MenuLayout:
    captions: dict[str, str]

    def render(self, *, administrator: bool, trial: bool) -> Keyboard:
        captions = self.captions.copy()
        if not administrator:
            captions.pop("menu.admin")
        if not trial:
            captions.pop("menu.trial", None)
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


class MenuKeyboard:
    def __init__(
        self,
        content: ContentRepository,
        policy: FeatureRepository,
        administrator: Callable[[int], bool],
        trial_available: TrialAvailability | None = None,
    ) -> None:
        self.content, self.policy, self.administrator = content, policy, administrator
        self.trial_available = trial_available

    async def layout(self) -> MenuLayout:
        state = await self.policy.get()
        keys = [MENU_PREFIX + item.value for item in MENU_FEATURES if state.root_enabled(item)]
        return await self._load(keys)

    async def _load(self, keys: list[str]) -> MenuLayout:
        keys.extend(("menu.admin", "menu.placeholder"))
        values = await self.content.get_many(tuple(keys))
        return MenuLayout({key: value.text for key, value in zip(keys, values, strict=True)})

    async def build(self, actor_id: int) -> Keyboard:
        try:
            layout = await self.layout()
        except FeatureUnavailable:
            layout = await self._load([])
        return await self.for_actor(actor_id, layout, None)

    async def for_actor(
        self, actor_id: int, layout: MenuLayout, page: TrialMenuPage | None
    ) -> Keyboard:
        trial = "menu.trial" in layout.captions
        if trial and self.trial_available is not None:
            trial = await self.trial_available(actor_id, page)
        return layout.render(administrator=self.administrator(actor_id), trial=trial)


@dataclass
class MenuPage:
    layout: MenuLayout
    trials: TrialMenuPage

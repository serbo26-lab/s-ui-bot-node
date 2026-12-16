"""Show actual local profile facts; missing commercial projections are explicit."""

from pydantic import BaseModel, ConfigDict, JsonValue

from sui_bot.navigation.models import ViewState
from sui_bot.profiles.repository import ProfileRepository
from sui_bot.restrictions.repository import Restrictions
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.links import user_reference
from sui_bot.telegram.restrictions.profile import details
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.users.models import TelegramId

PROFILE = "admin.customer.profile"
DATE_FORMAT = "admin.profile.date_format"


class ProfileParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    telegram_id: TelegramId


class ProfileViews:
    def __init__(
        self, profiles: ProfileRepository, copy: SqlCopy, restrictions: Restrictions | None = None
    ) -> None:
        self.profiles, self.copy = profiles, copy
        self.restrictions = restrictions

    async def build(self, params: ProfileParams, *, back: bool) -> Screen:
        profile = await self.profiles.read(params.telegram_id)
        customer = profile.customer
        unknown = await self.copy.text("admin.profile.unknown")
        body = await self.copy.fill(
            "admin.profile.body",
            tgid=user_reference(profile.telegram_id),
            username="@" + customer.username if customer and customer.username else unknown,
            name=" ".join(filter(None, (customer.first_name, customer.last_name)))
            if customer
            else unknown,
            first=await self.copy.format_time(customer.first_seen_at, DATE_FORMAT)
            if customer and customer.first_seen_at
            else unknown,
            last=await self.copy.format_time(customer.last_seen_at, DATE_FORMAT)
            if customer
            else unknown,
            tickets=str(profile.tickets),
            open_tickets=str(profile.open_tickets),
            observed=await self.copy.format_time(profile.observed_at, DATE_FORMAT),
            availability=await self.copy.text("admin.profile.local_only"),
        )
        rows = [
            (ScreenButton(await self.copy.text("admin.profile.tickets"), "tickets"),),
            (ScreenButton(await self.copy.text("admin.profile.refresh"), "refresh"),),
        ]
        actions: dict[str, dict[str, JsonValue]] = {"tickets": {}, "refresh": {}}
        body, extra, restriction_button = await details(
            self.copy, self.restrictions, profile.telegram_id, customer is not None, body, unknown
        )
        actions.update(extra)
        if restriction_button is not None:
            rows.insert(1, (restriction_button,))
        if back:
            rows.append((ScreenButton(await self.copy.text("button.back"), "back"),))
        rows.append((ScreenButton(await self.copy.text("button.close"), "close"),))
        return Screen(
            await self.copy.content.get("admin.profile.title"),
            body,
            ViewState(route=PROFILE, params=params.model_dump(), actions=actions),
            tuple(rows),
        )

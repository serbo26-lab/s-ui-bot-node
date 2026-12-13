"""Show actual local profile facts; missing commercial projections are explicit."""

from pydantic import BaseModel, ConfigDict

from sui_bot.navigation.models import ViewState
from sui_bot.profiles.repository import ProfileRepository
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.links import user_reference
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.users.models import TelegramId

PROFILE = "admin.customer.profile"


class ProfileParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    telegram_id: TelegramId


class ProfileViews:
    def __init__(self, profiles: ProfileRepository, copy: SqlCopy) -> None:
        self.profiles, self.copy = profiles, copy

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
            first=await self.copy.format_time(customer.first_seen_at, "admin.profile.date_format")
            if customer and customer.first_seen_at
            else unknown,
            last=await self.copy.format_time(customer.last_seen_at, "admin.profile.date_format")
            if customer
            else unknown,
            tickets=str(profile.tickets),
            open_tickets=str(profile.open_tickets),
            observed=await self.copy.format_time(profile.observed_at, "admin.profile.date_format"),
            availability=await self.copy.text("admin.profile.local_only"),
        )
        rows = [
            (ScreenButton(await self.copy.text("admin.profile.tickets"), "tickets"),),
            (ScreenButton(await self.copy.text("admin.profile.refresh"), "refresh"),),
        ]
        if back:
            rows.append((ScreenButton(await self.copy.text("button.back"), "back"),))
        rows.append((ScreenButton(await self.copy.text("button.close"), "close"),))
        return Screen(
            await self.copy.content.get("admin.profile.title"),
            body,
            ViewState(
                route=PROFILE, params=params.model_dump(), actions={"tickets": {}, "refresh": {}}
            ),
            tuple(rows),
        )

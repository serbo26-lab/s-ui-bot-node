"""Remember confirmed prompt messages without retaining copies of ticket content."""

from datetime import datetime

from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.support.forms.models import Form
from sui_bot.telegram.support.forms.binding import source_token


class Prompts:
    def __init__(self, navigation: NavigationRepository) -> None:
        self.navigation = navigation

    async def source(self, form: Form, *, now: datetime, administrator: bool) -> View:
        origin = await self.navigation.origin(
            form.origin_token, form.actor_id, form.actor_id, now=now, administrator=administrator
        )
        if origin.message_id is None:
            raise NavigationUnavailable()
        await self.require_source(form.id, origin, now=now, administrator=administrator)
        return origin

    async def require_source(
        self, form_id: str, origin: View, *, now: datetime, administrator: bool
    ) -> None:
        if origin.message_id is None:
            raise NavigationUnavailable()
        async with self.navigation.database.connect() as connection:
            token = await source_token(
                connection, form_id, origin.actor_id, origin.token, origin.message_id
            )
        await self.navigation.resolve(
            callback_data(token, "close"),
            origin.actor_id,
            origin.actor_id,
            origin.message_id,
            now=now,
            administrator=administrator,
        )

    async def current(self, form: Form, *, now: datetime, administrator: bool) -> View | None:
        async with (
            self.navigation.database.connect() as connection,
            connection.execute(
                "SELECT prompt_token FROM support_form_ui WHERE form_id=?", (form.id,)
            ) as cursor,
        ):
            row = await cursor.fetchone()
        if row is None:
            return None
        try:
            origin = await self.navigation.origin(
                row[0], form.actor_id, form.actor_id, now=now, administrator=administrator
            )
            if origin.message_id is None:
                return None
            return (
                await self.navigation.resolve(
                    callback_data(origin.token, "close"),
                    form.actor_id,
                    form.actor_id,
                    origin.message_id,
                    now=now,
                    administrator=administrator,
                )
            ).view
        except NavigationUnavailable:
            return None

    async def remember(self, form: Form, view: View) -> None:
        if view.actor_id != form.actor_id or view.message_id is None:
            raise NavigationUnavailable()
        async with self.navigation.database.transaction() as connection:
            await connection.execute(
                "INSERT INTO support_form_ui(form_id,prompt_token) VALUES(?,?) "
                "ON CONFLICT(form_id) DO UPDATE SET prompt_token=excluded.prompt_token",
                (form.id, view.token),
            )

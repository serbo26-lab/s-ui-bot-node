"""Durable fixed-target reply controls leave the displayed history body intact."""

from aiogram.methods import EditMessageReplyMarkup

from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.navigation.repository import bind_context
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.support.forms.models import Form, FormKind
from sui_bot.telegram.delivery import store
from sui_bot.telegram.delivery.models import Job
from sui_bot.telegram.delivery.requests import freeze
from sui_bot.telegram.delivery.runner import DeliveryRunner
from sui_bot.telegram.screens import Screen
from sui_bot.telegram.support.forms.binding import source_token
from sui_bot.telegram.support.forms.prompts import Prompts
from sui_bot.telegram.support.publication.publisher import HistoryPublisher

SCOPE = "support.form_controls"


class FormControls:
    def __init__(self, histories: HistoryPublisher) -> None:
        self.histories = histories
        self.screens, self.clock = histories.screens, histories.clock
        self.prompts = Prompts(self.screens.navigation)
        self.runner = DeliveryRunner(
            self.screens.bot, histories.delivery, self.eligible, clock=self.clock
        )

    async def show(self, form: Form, screen: Screen) -> None:
        access = self.histories.access
        if not access.allowed(form.actor_id) or (
            form.requires_admin and not access.administrator(form.actor_id)
        ):
            raise NavigationUnavailable()
        origin = await self.prompts.source(
            form, now=self.clock(), administrator=form.requires_admin
        )
        if origin.message_id is None or form.kind == FormKind.CREATE:
            raise NavigationUnavailable()
        view = await self.screens.prepare(
            form.actor_id,
            screen,
            now=self.clock(),
            parent_token=form.origin_token,
            requires_admin=form.requires_admin,
            administrator=form.requires_admin,
        )
        method = EditMessageReplyMarkup(
            chat_id=form.actor_id,
            message_id=origin.message_id,
            reply_markup=self.screens.markup(screen, view.token),
        )
        async with self.screens.navigation.database.transaction() as connection:
            expected = await source_token(
                connection, form.id, form.actor_id, form.origin_token, origin.message_id
            )
            await bind_context(
                connection,
                view.token,
                form.actor_id,
                form.actor_id,
                origin.message_id,
                self.clock(),
                form.requires_admin,
                expected_token=expected,
            )
            await connection.execute(
                "INSERT INTO support_form_ui(form_id,prompt_token) VALUES(?,?) "
                "ON CONFLICT(form_id) DO UPDATE SET prompt_token=excluded.prompt_token",
                (form.id, view.token),
            )
            job = await store.enqueue(
                connection,
                SCOPE,
                view.token,
                form.actor_id,
                [freeze(method, form.actor_id)],
                self.clock(),
            )
        await self.runner.next(job.id)

    async def eligible(self, job: Job) -> bool:
        access = self.histories.access
        if job.scope != SCOPE or not access.allowed(job.recipient_id):
            return False
        async with (
            self.screens.navigation.database.connect() as connection,
            connection.execute(
                "SELECT v.message_id,f.requires_admin FROM support_form_ui u "
                "JOIN support_forms f ON f.id=u.form_id "
                "JOIN navigation_views v ON v.token=u.prompt_token "
                "JOIN navigation_messages n ON n.active_token=v.token "
                "WHERE v.token=? AND f.actor_id=? AND f.phase='message' AND f.expires_at>?",
                (job.reference, job.recipient_id, to_timestamp(self.clock())),
            ) as cursor,
        ):
            row = await cursor.fetchone()
        if row is None or (row[1] and not access.administrator(job.recipient_id)):
            return False
        try:
            await self.screens.navigation.resolve(
                callback_data(job.reference, "close"),
                job.recipient_id,
                job.recipient_id,
                row[0],
                now=self.clock(),
                administrator=access.administrator(job.recipient_id),
            )
        except NavigationUnavailable:
            return False
        return True

    async def tick(self) -> bool:
        healthy = True
        for job_id in await self.histories.delivery.due(SCOPE, now=self.clock()):
            try:
                job = await self.histories.delivery.get(job_id)
                async with self.histories.locks.hold(job.recipient_id):
                    await self.histories.delivery.recover(job_id, now=self.clock())
                    if await self.eligible(job):
                        await self.runner.next(job_id)
                    else:
                        async with self.screens.navigation.database.transaction() as connection:
                            await store.discard_unstarted(connection, job_id, "form_unavailable")
            except Exception:
                healthy = False
        return healthy

"""One validated native observation path feeds both scheduled and confirmed manual sends."""

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta

from aiogram.types import InlineKeyboardMarkup

from sui_bot.catalog.models import MIN_PRICE_MINOR
from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.features import store as features
from sui_bot.features.models import Feature
from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.orders.access.review import window
from sui_bot.orders.access.terms import renewable
from sui_bot.reminders import admission
from sui_bot.reminders.fields import encode_policy
from sui_bot.reminders.models import SCOPE, Kind, QueueItem
from sui_bot.reminders.outgoing import Generation, NoticeUnavailable
from sui_bot.reminders.queue import ReminderQueue
from sui_bot.reminders.runs import ReminderRuns, RunClaim
from sui_bot.reminders.settings import ReminderSettings, SettingsSnapshot
from sui_bot.reminders.templates import NoticeTemplate
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.telegram.content import text_methods
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.delivery import store
from sui_bot.telegram.delivery.controls import bind_controls
from sui_bot.telegram.delivery.models import Job
from sui_bot.telegram.delivery.repository import DeliveryRepository
from sui_bot.telegram.delivery.requests import freeze
from sui_bot.telegram.delivery.runner import DeliveryRunner, utc_now
from sui_bot.telegram.reminders.rendering import ReminderRenderer
from sui_bot.telegram.screens import Screen, ScreenButton, ScreenPublisher

NOTICE = "reminders.notice"
CONTROLS = "expiry_reminder_controls"


class ReminderDeliveries:
    def __init__(
        self,
        database: Database,
        queue: ReminderQueue,
        publisher: ScreenPublisher,
        allowed: Callable[[int], Awaitable[bool]],
        *,
        clock: Callable[[], datetime] = utc_now,
        administrator: Callable[[int], bool] = lambda _: False,
    ) -> None:
        self.database, self.queue, self.publisher, self.allowed = (
            database,
            queue,
            publisher,
            allowed,
        )
        self.commerce = False
        self.clock = clock
        self.administrator = administrator
        self.settings = ReminderSettings(database)
        self.content = ContentRepository(database)
        self.repository = DeliveryRepository(database)
        self.renderer = ReminderRenderer(
            SqlCopy(self.content), publisher.bot, self.settings, clock=clock
        )
        self.runs = ReminderRuns(database)
        self.runner = DeliveryRunner(publisher.bot, self.repository, self.eligible, clock=clock)

    async def observation(self) -> tuple[SettingsSnapshot, tuple[QueueItem, ...]]:
        policy = await self.settings.read()
        observed = await self.queue.source.observe(now=self.clock())
        if await self.settings.read() != policy:
            raise NoticeUnavailable()
        return policy, observed.candidates(policy.policy)

    async def current(self, generation: Generation, *, sending: bool = True) -> bool:
        if generation.invalidated or not await self.allowed(generation.item.target.telegram_id):
            return False
        now = self.clock()
        if sending and not generation.prepared_at <= now < generation.prepared_at + timedelta(
            minutes=1
        ):
            return False
        policy, items = await self.observation()
        if encode_policy(policy.policy) != generation.policy_json or generation.item not in items:
            return False
        try:
            template = await self.content.snapshot(generation.template_key)
        except KeyError:
            return False
        return template.revision == generation.template_revision

    async def eligible(self, job: Job) -> bool:
        if job.scope not in {SCOPE, CONTROLS}:
            return False
        async with self.database.connect() as connection:
            generation = await admission.by_job(connection, job.id)
        if job.recipient_id != generation.item.target.telegram_id:
            return False
        if not await self.current(generation, sending=job.scope == SCOPE):
            return False
        if job.scope == CONTROLS:
            try:
                view = await self.publisher.navigation.current(
                    job.recipient_id,
                    (await self.repository.known(generation.send_job))[-1].message_id,
                    now=self.clock(),
                )
            except NavigationUnavailable:
                return False
            return view.token == generation.view_token
        return True

    async def offer(self, item: QueueItem) -> str | None:
        if not self.commerce or item.informational:
            return None
        async with self.database.connect() as conn:
            await conn.execute("BEGIN")
            flags = await features.snapshot(conn)
            if item.target.kind == Kind.PAID:
                _, days = await window(conn)
                return (
                    "renew"
                    if flags.enabled(Feature.RENEW)
                    and renewable(item.target.expiry, int(self.clock().timestamp()), days)
                    else None
                )
            if flags.enabled(Feature.CATALOG):
                async with conn.execute(
                    "SELECT 1 FROM catalog_offers o JOIN catalog_periods p ON o.key=p.offer_key "
                    "WHERE o.state='published' AND p.enabled=1 AND p.price_minor>=? LIMIT 1",
                    (MIN_PRICE_MINOR,),
                ) as cur:
                    if await cur.fetchone():
                        return "buy"
        return None

    async def prepare(self, item: QueueItem, claim: RunClaim) -> Generation | None:
        policy, items = await self.observation()
        if item not in items or not await self.allowed(item.target.telegram_id):
            return None
        key = NoticeTemplate.for_item(item).key
        template = await self.content.snapshot(key)
        now = self.clock()
        body = await self.renderer.render(template.value, item, now=now)
        methods = text_methods(item.target.telegram_id, body)
        if not methods:
            raise NoticeUnavailable()
        command = await self.offer(item)
        rows = [
            (
                ScreenButton(
                    await self.renderer.copy.text("reminders.notice.subscription"), "subscription"
                ),
            )
        ]
        state = ViewState(
            route=NOTICE, params={"client_id": item.target.client_id}, actions={"subscription": {}}
        )
        if command:
            state.actions[command] = {}
            label = "access.renew" if command == "renew" else "reminders.notice.buy"
            rows.insert(0, (ScreenButton(await self.renderer.copy.text(label), command),))
        rows.append((ScreenButton(await self.renderer.copy.text("button.close"), "close"),))
        screen = Screen(RichText(""), body, state, tuple(rows))
        view = await self.publisher.prepare(item.target.telegram_id, screen, now=now)
        markup = self.publisher.markup(screen, view.token).model_dump_json()
        requests = [freeze(method, item.target.telegram_id) for method in methods]
        async with self.database.transaction() as connection:
            await self.runs.require(connection, claim, now)
            generation = await admission.admit(
                connection, item, policy, template, view, markup, requests, now
            )
            if generation is not None:
                await connection.execute(
                    "INSERT OR IGNORE INTO reminder_run_items(run_id,generation_id) VALUES(?,?)",
                    (claim.id, generation.id),
                )
            return generation

    async def advance(self, generation: Generation) -> None:
        job = await self.repository.recover(generation.send_job, now=self.clock())
        for _ in range(16):
            if job.phase not in {"ready", "inflight"}:
                break
            if not await self.current(generation):
                async with self.database.transaction() as connection:
                    invalidated = await admission.invalidate(connection, generation, self.clock())
                    if not invalidated:
                        await store.discard_unstarted(connection, job.id, "access_revoked")
                return
            progressed = await self.runner.next(job.id)
            if (
                progressed.phase in {"ready", "inflight"}
                and progressed.completed_steps == job.completed_steps
            ):
                return
            job = progressed
        if job.phase == "failed" and job.outcome_code == "access_revoked":
            async with self.database.transaction() as connection:
                await admission.invalidate(connection, generation, self.clock())
        if job.phase == "done":
            await self.controls(generation)

    async def controls(self, generation: Generation) -> None:
        async with self.database.transaction() as connection:
            current = await admission.by_job(connection, generation.send_job)
            job_id = current.controls_job
            if job_id is None:
                async with connection.execute(
                    "SELECT markup_json FROM reminder_generations WHERE id=?", (current.id,)
                ) as cursor:
                    row = await cursor.fetchone()
                assert row is not None
                try:
                    job, _ = await bind_controls(
                        connection,
                        current.send_job,
                        current.view_token,
                        InlineKeyboardMarkup.model_validate_json(row[0]),
                        CONTROLS,
                        str(current.id),
                        self.clock(),
                    )
                except NavigationUnavailable:
                    await connection.execute(
                        "UPDATE reminder_generations SET controls_retired_at=? WHERE id=?",
                        (to_timestamp(self.clock()), current.id),
                    )
                    return
                job_id = job.id
                await connection.execute(
                    "UPDATE reminder_generations SET controls_job=? WHERE id=?",
                    (job_id, current.id),
                )
        job = await self.repository.get(job_id)
        if not await self.eligible(job):
            async with self.database.transaction() as connection:
                await store.discard_unstarted(connection, job_id, "access_revoked")
            return
        await self.runner.next(job_id)

    async def pending(self) -> tuple[Generation, ...]:
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT g.* FROM reminder_generations g WHERE invalidated_at IS NULL AND ("
                "EXISTS(SELECT 1 FROM telegram_delivery_steps s WHERE s.job_id=g.send_job "
                "AND s.phase IN ('ready','inflight')) OR "
                "(controls_job IS NULL AND controls_retired_at IS NULL "
                "AND NOT EXISTS(SELECT 1 FROM telegram_delivery_steps s "
                "WHERE s.job_id=g.send_job AND s.phase<>'done')) OR "
                "EXISTS(SELECT 1 FROM telegram_delivery_steps s WHERE s.job_id=g.controls_job "
                "AND s.phase IN ('ready','inflight'))) ORDER BY g.id LIMIT 32"
            ) as cursor,
        ):
            return tuple(admission.generation_from(row) for row in await cursor.fetchall())

    async def tick(self) -> None:
        await self.runs.automatic(now=self.clock())
        claim = await self.runs.claim(now=self.clock())
        if claim is None:
            return
        try:
            if claim.actor_id is not None and not self.administrator(claim.actor_id):
                await self.runs.finish(claim, now=self.clock(), error="administrator_revoked")
                return
            for generation in await self.pending():
                await self.advance(generation)
            policy = await self.settings.read()
            queue = await self.queue.read(policy.policy, now=self.clock())
            rejected = 0
            await self.runs.progress(claim, len(queue.rows), rejected, now=queue.observed_at)
            prepared_count = 0
            for item in queue.rows:
                if not await self.allowed(item.target.telegram_id):
                    rejected += 1
                    continue
                prepared = await self.prepare(item, claim)
                if prepared is not None:
                    await self.advance(prepared)
                    prepared_count += 1
                if prepared_count >= 32:
                    break
            await self.runs.progress(claim, len(queue.rows), rejected, now=queue.observed_at)
        except Exception:
            await self.runs.finish(claim, now=self.clock(), error="observation_or_delivery_error")
            return
        await self.runs.finish(claim, now=self.clock())

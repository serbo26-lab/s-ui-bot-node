"""One confirmed draft freezes its reviewed audience through the shared form receipts."""

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from uuid import uuid4

import aiosqlite

from sui_bot.broadcasts import codec, store
from sui_bot.broadcasts.audiences import Audience, BroadcastAudience
from sui_bot.broadcasts.messages import BroadcastBody, UrlButton, parse_buttons
from sui_bot.broadcasts.models import AudienceChanged, BroadcastUnavailable, Capture, Form
from sui_bot.interaction.forms import FormSessions
from sui_bot.interaction.models import Change, InputContext, Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.sources import require_current
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.telegram.delivery import store as deliveries

Plan = Callable[[int, BroadcastBody, tuple[UrlButton, ...]], list[tuple[str, str]]]
Queue = Callable[[aiosqlite.Connection, Form, datetime], Awaitable[None]]


class BroadcastForms:
    def __init__(
        self,
        inputs: InputCoordinator,
        audience: BroadcastAudience,
        plan: Plan,
        queue: Queue,
        administrator: Callable[[int], bool],
    ) -> None:
        self.inputs, self.audience, self.plan, self.queue, self.administrator = (
            inputs,
            audience,
            plan,
            queue,
            administrator,
        )
        self.sessions = FormSessions(
            inputs,
            store.FEATURE,
            store.find,
            BroadcastUnavailable,
            frozenset({"body", "buttons", "preview"}),
        )

    async def get(self, form_id: str, actor: int, *, now: datetime) -> Form:
        if not self.administrator(actor):
            raise BroadcastUnavailable()
        return await self.sessions.get(form_id, actor, now=now)

    async def begin(self, origin: View, update: int, *, now: datetime) -> Form:
        if not origin.requires_admin or not self.administrator(origin.actor_id):
            raise NavigationUnavailable()
        identifier, expires = uuid4().hex, min(now + timedelta(hours=1), origin.expires_at)

        async def create(connection: aiosqlite.Connection) -> Target[Form]:
            await require_current(connection, origin, now=now)
            await connection.execute(
                "INSERT INTO broadcast_forms(id,actor_id,origin_token,expires_at) VALUES(?,?,?,?)",
                (identifier, origin.actor_id, origin.token, to_timestamp(expires)),
            )
            form = await store.find(connection, identifier, origin.actor_id, to_timestamp(now))
            return Target(identifier, True, expires, form)

        _, form = await self.inputs.begin(origin.actor_id, store.FEATURE, update, create, now=now)
        return form

    async def capture(
        self,
        context: InputContext,
        body: BroadcastBody | None,
        buttons: str | None,
        update: int,
        *,
        now: datetime,
    ) -> Capture:
        if context.feature != store.FEATURE or not self.administrator(context.actor_id):
            raise BroadcastUnavailable()

        async def accept(
            connection: aiosqlite.Connection, current: InputContext
        ) -> Change[Capture]:
            form = await store.find(
                connection, current.reference, current.actor_id, to_timestamp(now)
            )
            if form.phase == "body":
                if body is None:
                    return Change(Capture(invalid=True), True)
                await connection.execute(
                    "UPDATE broadcast_forms SET body_json=? WHERE id=?",
                    (codec.encode_body(body), form.id),
                )
            elif form.phase == "buttons":
                try:
                    selected = parse_buttons(buttons or "")
                except ValueError:
                    return Change(Capture(invalid=True), True)
                await connection.execute(
                    "UPDATE broadcast_forms SET buttons_json=? WHERE id=?",
                    (codec.encode_buttons(selected), form.id),
                )
            else:
                raise BroadcastUnavailable()
            await connection.execute(
                "UPDATE broadcast_forms SET phase='preview',revision=revision+1,"
                "selection_json=NULL,preview_job=NULL WHERE id=?",
                (form.id,),
            )
            return Change(
                Capture(await store.find(connection, form.id, form.actor_id, to_timestamp(now))),
                False,
            )

        return await self.inputs.change(context, update, accept, now=now, require_input=True)

    async def change(
        self,
        form_id: str,
        actor: int,
        revision: int,
        update: int,
        action: str,
        *,
        now: datetime,
        audience: Audience | None = None,
    ) -> Form:
        if not self.administrator(actor):
            raise BroadcastUnavailable()

        async def apply(connection: aiosqlite.Connection, form: Form) -> Change[Form]:
            if form.phase != "preview" and not (action == "review" and form.body is not None):
                raise BroadcastUnavailable()
            phase = "preview"
            if action in {"body", "buttons"}:
                phase = action
            elif action == "audience" and audience is not None:
                await connection.execute(
                    "UPDATE broadcast_forms SET audience=? WHERE id=?", (audience, form.id)
                )
            elif action == "clear_buttons":
                await connection.execute(
                    "UPDATE broadcast_forms SET buttons_json='[]' WHERE id=?", (form.id,)
                )
            elif action not in {"refresh", "review"}:
                raise BroadcastUnavailable()
            await connection.execute(
                "UPDATE broadcast_forms SET phase=?,revision=revision+1,"
                "selection_json=NULL,preview_job=CASE WHEN ? THEN preview_job ELSE NULL END "
                "WHERE id=?",
                (phase, action in {"audience", "refresh"}, form.id),
            )
            return Change(
                await store.find(connection, form.id, actor, to_timestamp(now)), phase != "preview"
            )

        return await self.sessions.change(form_id, actor, revision, update, apply, now)

    async def review(self, form: Form, *, now: datetime) -> Form:
        if form.phase != "preview" or form.body is None:
            return form
        if form.preview_job is not None and form.selection is not None:
            return form
        selected = await self.audience.observe(form.audience, now=now)
        context = await self.sessions.context(form.id, form.actor_id, now)
        async with self.inputs.database.transaction() as connection:
            current = await store.find(connection, form.id, form.actor_id, to_timestamp(now))
            async with connection.execute(
                "SELECT 1 FROM input_contexts WHERE id=? AND reference=? AND awaiting=0",
                (context.id, form.id),
            ) as cursor:
                if await cursor.fetchone() is None:
                    raise BroadcastUnavailable()
            if current.revision != form.revision or current.phase != "preview":
                raise BroadcastUnavailable()
            if current.preview_job is not None and current.selection is not None:
                return current
            if not self.administrator(form.actor_id):
                raise BroadcastUnavailable()
            preview_job = current.preview_job
            if preview_job is None:
                job = await deliveries.enqueue(
                    connection,
                    store.PREVIEW,
                    form.id + ":" + str(form.revision),
                    form.actor_id,
                    self.plan(form.actor_id, form.body, form.buttons),
                    now,
                )
                preview_job = job.id
            await connection.execute(
                "UPDATE broadcast_forms SET selection_json=?,preview_job=? WHERE id=?",
                (codec.encode_selection(selected), preview_job, form.id),
            )
            return await store.find(connection, form.id, form.actor_id, to_timestamp(now))

    async def confirm(
        self, form_id: str, actor: int, revision: int, update: int, *, now: datetime
    ) -> str:
        known = await self.get(form_id, actor, now=now)
        if known.phase == "saved":
            return await self.sessions.replay(known, revision, update, now)
        selected = await self.audience.observe(known.audience, now=now)
        if known.selection != selected:
            raise AudienceChanged()

        async def commit(connection: aiosqlite.Connection, form: Form) -> str:
            if (
                form.phase != "preview"
                or form.body is None
                or form.preview_job is None
                or not self.administrator(actor)
            ):
                raise BroadcastUnavailable()
            if form.selection != selected:
                raise AudienceChanged()
            if (await deliveries.job(connection, form.preview_job)).phase != "done":
                raise BroadcastUnavailable()
            await self.queue(connection, form, now)
            await connection.execute(
                "UPDATE broadcast_forms SET phase='saved',saved_from_revision=revision,"
                "revision=revision+1 WHERE id=?",
                (form.id,),
            )
            return form.id

        return await self.sessions.save(form_id, actor, revision, update, commit, now=now)

    async def cancel(
        self, form_id: str, actor: int, revision: int, update: int, *, now: datetime
    ) -> None:
        async def discard(connection: aiosqlite.Connection, form: Form) -> None:
            await connection.execute(
                "UPDATE broadcast_forms SET phase='cancelled',revision=revision+1 WHERE id=?",
                (form.id,),
            )

        await self.sessions.cancel(form_id, actor, revision, update, discard, now=now)

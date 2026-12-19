"""Assemble history delivery using shared navigation, actor locks and result receipts."""

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime

from aiogram import Bot

from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.support.models import Actor, TicketUnavailable
from sui_bot.support.repository import SupportRepository
from sui_bot.telegram.delivery.repository import DeliveryRepository
from sui_bot.telegram.delivery.runner import DeliveryRunner, utc_now
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.support.cleanup.worker import OriginalInputCleanup
from sui_bot.telegram.support.forms.refresh import InlineHistoryRefresh
from sui_bot.telegram.support.forms.source import FormSource
from sui_bot.telegram.support.history import HistoryViews
from sui_bot.telegram.support.params import HistoryParams
from sui_bot.telegram.support.publication.access import PublicationAccess
from sui_bot.telegram.support.publication.advancing import PublicationAdvance
from sui_bot.telegram.support.publication.artifacts import ArtifactRepository
from sui_bot.telegram.support.publication.models import Publication
from sui_bot.telegram.support.publication.refresh import (
    HistoryRefreshSource,
    RefreshTarget,
    changed,
)
from sui_bot.telegram.support.publication.refresh_checks import skip
from sui_bot.telegram.support.publication.repository import PresentationRepository
from sui_bot.telegram.support.publication.source import PublicationSource


class HistoryPublisher:
    def __init__(
        self,
        bot: Bot,
        screens: ScreenPublisher,
        views: HistoryViews,
        support: SupportRepository,
        locks: ActorLocks,
        allowed: Callable[[int], bool],
        administrator: Callable[[int], bool],
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.screens, self.views, self.locks, self.clock = screens, views, locks, clock
        self.repository = PresentationRepository(support.database)
        self.delivery = DeliveryRepository(support.database)
        self.artifacts = ArtifactRepository(support.database)
        self.artifact_runner = DeliveryRunner(
            bot, self.delivery, self.artifacts.eligible, clock=clock
        )
        self.access = PublicationAccess(
            self.repository, screens.navigation, support, allowed, administrator, clock
        )
        self.advance = PublicationAdvance(
            self.repository,
            self.delivery,
            DeliveryRunner(bot, self.delivery, self.access.eligible, clock=clock),
            screens.navigation,
            self.access,
            clock,
        )
        self.inline = InlineHistoryRefresh(self)
        self.originals = OriginalInputCleanup(self)

    async def show(
        self,
        actor: Actor,
        params: HistoryParams,
        message_id: int,
        *,
        parent_token: str | None = None,
        replaces_token: str | None = None,
        source: PublicationSource | None = None,
        mark_seen: bool = True,
    ) -> Publication:
        if not self.access.allowed(actor.user_id) or (
            actor.administrator and not self.access.administrator(actor.user_id)
        ):
            raise NavigationUnavailable()
        async with self.locks.hold(actor.user_id):
            frame = await self.views.build(
                actor,
                params,
                back=parent_token is not None and parent_token != params.directory_token,
            )
            if isinstance(source, FormSource):
                title = await self.views.copy.fill(
                    "support.history.saved", ticket=str(params.ticket_id)
                )
                frame = replace(frame, controls=replace(frame.controls, title=title))
            view = await self.screens.prepare(
                actor.user_id,
                frame.controls,
                now=self.clock(),
                parent_token=parent_token,
                requires_admin=actor.administrator,
                administrator=self.access.administrator(actor.user_id),
            )
            footer = await self.screens.prepare(
                actor.user_id,
                frame.controls,
                now=self.clock(),
                parent_token=parent_token,
                requires_admin=actor.administrator,
                administrator=self.access.administrator(actor.user_id),
            )
            publication = await self.repository.begin(
                view,
                footer,
                frame,
                message_id,
                frame.controls.title.text,
                now=self.clock(),
                loading=await self.views.copy.content.get("support.history.loading"),
                cancel_label=await self.views.copy.text("support.history.cancel_view"),
                replaces_token=replaces_token,
                source=source,
                mark_seen=mark_seen,
            )
            if publication.token == view.token:
                await self.screens.navigation.bind(
                    view.token,
                    actor.user_id,
                    actor.user_id,
                    message_id,
                    now=self.clock(),
                    administrator=self.access.administrator(actor.user_id),
                )
            return await self.resume(publication.token)

    async def resume(self, token: str, *, budget: int = 8) -> Publication:
        if type(budget) is not int or not 1 <= budget <= 32:
            raise ValueError("Invalid support presentation work budget")
        initial = await self.repository.get(token)
        async with self.locks.hold(initial.actor_id):
            for _ in range(budget):
                current = await self.repository.get(token)
                try:
                    current, progressed = await self.advance.step(current)
                except NavigationUnavailable, TicketUnavailable:
                    return await self._abandon(current)
                if current.phase in {"failed", "ambiguous", "abandoned"}:
                    await self._discard_partial(current)
                    return current
                if not progressed:
                    return current
            return await self.repository.get(token)

    async def _abandon(self, publication: Publication) -> Publication:
        for job_id in (publication.primary_job, publication.fallback_job, publication.controls_job):
            if job_id is not None:
                await self.delivery.recover(job_id, now=self.clock())
        stopped = await self.repository.move(publication.token, "abandoned")
        await self._discard_partial(stopped)
        return stopped

    async def _discard_partial(self, publication: Publication) -> None:
        await self.artifacts.release(
            publication.token, keep=publication.original_message_id, now=self.clock()
        )
        await self.clean_artifacts(actor_id=publication.actor_id)

    async def tick(self) -> bool:
        healthy = True
        for publication in await self.repository.pending(now=self.clock()):
            try:
                await self.resume(publication.token)
            except Exception:
                healthy = False
        await self.artifacts.queue_orphans(now=self.clock())
        refresh_healthy = await self.refresh_histories()
        inline_healthy = await self.inline.tick()
        original_healthy = await self.originals.tick()
        return (
            await self.clean_artifacts()
            and healthy
            and refresh_healthy
            and inline_healthy
            and original_healthy
        )

    async def refresh_histories(self) -> bool:
        healthy = True
        for selected in await changed(self.screens.navigation, now=self.clock()):
            async with self.locks.hold(selected.actor_id):
                try:
                    await self._refresh_history(selected)
                except NavigationUnavailable, TicketUnavailable:
                    continue
                except Exception:
                    healthy = False
        return healthy

    async def _refresh_history(self, selected: RefreshTarget) -> None:
        if not self.access.allowed(selected.actor_id) or (
            selected.requires_admin and not self.access.administrator(selected.actor_id)
        ):
            await skip(
                self.repository.database, selected.token, selected.revision, now=self.clock()
            )
            return
        origin = (
            await self.screens.navigation.resolve(
                callback_data(selected.token, "close"),
                selected.actor_id,
                selected.actor_id,
                selected.message_id,
                now=self.clock(),
                administrator=self.access.administrator(selected.actor_id),
            )
        ).view
        actor = Actor(selected.actor_id, selected.requires_admin)
        params = HistoryParams.model_validate(origin.state.params)
        frame = await self.views.build(
            actor,
            params,
            back=origin.parent_token is not None and origin.parent_token != params.directory_token,
        )
        if frame.native() is None:
            await skip(
                self.repository.database, selected.token, selected.revision, now=self.clock()
            )
            return
        await self.show(
            actor,
            params,
            selected.message_id,
            parent_token=origin.parent_token,
            replaces_token=origin.token,
            source=HistoryRefreshSource(origin.token),
            mark_seen=False,
        )

    async def release(
        self, token: str, *, keep_message_id: int | None = None, close_message_id: int | None = None
    ) -> None:
        publication = await self.repository.by_view(token)
        if publication is None:
            return
        async with self.locks.hold(publication.actor_id):
            if publication.phase in {"primary", "fallback", "controls"}:
                await self.repository.move(publication.token, "abandoned")
            if close_message_id is not None:
                await self.artifacts.closing_target(publication.token, close_message_id)
            await self.artifacts.release(publication.token, keep=keep_message_id, now=self.clock())
            await self.clean_artifacts(actor_id=publication.actor_id)

    async def clean_artifacts(self, *, actor_id: int | None = None) -> bool:
        healthy = True
        for artifact in await self.artifacts.pending(actor_id, now=self.clock()):
            if artifact.cleanup_job is None:
                continue
            try:
                async with self.locks.hold(artifact.actor_id):
                    await self.artifact_runner.next(artifact.cleanup_job)
                    await self.artifacts.confirmed(artifact, now=self.clock())
            except Exception:
                healthy = False
        return healthy

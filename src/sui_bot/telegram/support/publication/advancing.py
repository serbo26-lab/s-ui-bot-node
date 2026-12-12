"""Resume one frozen history plan without assuming that an unknown send failed."""

from collections.abc import Callable
from datetime import datetime

from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.telegram.delivery.repository import DeliveryRepository
from sui_bot.telegram.delivery.runner import DeliveryRunner
from sui_bot.telegram.support.publication.access import PublicationAccess
from sui_bot.telegram.support.publication.models import Publication, PublicationPhase
from sui_bot.telegram.support.publication.repository import PresentationRepository


class PublicationAdvance:
    def __init__(
        self,
        repository: PresentationRepository,
        delivery: DeliveryRepository,
        runner: DeliveryRunner,
        navigation: NavigationRepository,
        access: PublicationAccess,
        clock: Callable[[], datetime],
    ) -> None:
        self.repository, self.delivery, self.runner = repository, delivery, runner
        self.navigation, self.access, self.clock = navigation, access, clock

    async def step(self, publication: Publication) -> tuple[Publication, bool]:
        if publication.phase == "complete":
            return await self._cleanup(publication)
        await self.access.current(publication)
        selected = {
            "primary": publication.primary_job,
            "fallback": publication.fallback_job,
            "controls": publication.controls_job,
        }
        job_id = selected.get(publication.phase)
        if job_id is None:
            return publication, False
        before = await self.delivery.get(job_id)
        outcome = await self.runner.next(job_id)
        if outcome.phase == "done":
            return await self._done(publication), True
        if outcome.phase == "failed":
            phase: PublicationPhase = (
                "fallback"
                if publication.phase == "primary"
                and outcome.outcome_code == "bad_request"
                and not publication.automatic
                else "failed"
            )
            return await self.repository.move(publication.token, phase), True
        if outcome.phase == "ambiguous":
            return await self.repository.move(publication.token, "ambiguous"), True
        return publication, outcome.completed_steps > before.completed_steps

    async def _done(self, publication: Publication) -> Publication:
        actor = self.access.actor(publication)
        original = await self.navigation.origin(
            publication.token,
            actor.user_id,
            actor.user_id,
            now=self.clock(),
            administrator=self.access.administrator(actor.user_id),
        )
        if publication.phase == "fallback":
            known = await self.delivery.known(publication.fallback_job)
            if not known:
                raise NavigationUnavailable()
            identifier = known[-1].message_id
            await self.navigation.bind(
                publication.footer_token,
                actor.user_id,
                actor.user_id,
                identifier,
                now=self.clock(),
                administrator=self.access.administrator(actor.user_id),
            )
            return await self.repository.controls(original, identifier, now=self.clock())
        return await self.repository.complete(actor, original, now=self.clock())

    async def _cleanup(self, publication: Publication) -> tuple[Publication, bool]:
        if publication.cleanup_job is None:
            return publication, False
        if not await self.repository.cleanup_permitted(publication):
            await self.repository.skip_cleanup(publication.token)
            return publication, False
        before = await self.delivery.get(publication.cleanup_job)
        after = await self.runner.next(publication.cleanup_job)
        return publication, before != after

"""Check current roles, ticket ownership and the exact active presentation generation."""

from collections.abc import Callable
from datetime import datetime

from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.support.models import Actor
from sui_bot.support.repository import SupportRepository
from sui_bot.telegram.delivery.models import Job
from sui_bot.telegram.support.publication.models import Publication
from sui_bot.telegram.support.publication.repository import SCOPE, PresentationRepository


class PublicationAccess:
    def __init__(
        self,
        repository: PresentationRepository,
        navigation: NavigationRepository,
        support: SupportRepository,
        allowed: Callable[[int], bool],
        administrator: Callable[[int], bool],
        clock: Callable[[], datetime],
    ) -> None:
        self.repository, self.navigation, self.support = repository, navigation, support
        self.allowed, self.administrator, self.clock = allowed, administrator, clock

    def actor(self, publication: Publication) -> Actor:
        if not self.allowed(publication.actor_id) or (
            publication.requires_admin and not self.administrator(publication.actor_id)
        ):
            raise NavigationUnavailable()
        return Actor(publication.actor_id, publication.requires_admin)

    async def current(self, publication: Publication) -> View:
        actor = self.actor(publication)
        await self.support.get(actor, publication.ticket_id)
        footer = publication.phase == "controls"
        token = publication.footer_token if footer else publication.token
        message_id = publication.shown_message_id if footer else publication.original_message_id
        if message_id is None:
            raise NavigationUnavailable()
        return (
            await self.navigation.resolve(
                callback_data(token, "close"),
                actor.user_id,
                actor.user_id,
                message_id,
                now=self.clock(),
                administrator=self.administrator(actor.user_id),
            )
        ).view

    async def eligible(self, job: Job) -> bool:
        if job.scope != SCOPE:
            return False
        token, separator, suffix = job.reference.partition(":")
        if not separator:
            return False
        publication = await self.repository.get(token)
        if publication.actor_id != job.recipient_id:
            return False
        if suffix == "cleanup":
            return (
                publication.phase == "complete"
                and publication.cleanup_job == job.id
                and await self.repository.cleanup_permitted(publication)
            )
        selected = {
            "primary": publication.primary_job,
            "fallback": publication.fallback_job,
            "controls": publication.controls_job,
        }
        if publication.phase != suffix or selected.get(suffix) != job.id:
            return False
        await self.current(publication)
        return True

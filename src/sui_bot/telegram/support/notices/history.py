"""Recover actual prior history and prepare its directory return context."""

from dataclasses import dataclass, field

from sui_bot.navigation.models import NavigationUnavailable, View, ViewState
from sui_bot.support.models import Actor
from sui_bot.telegram.support.directory import DirectoryViews
from sui_bot.telegram.support.params import (
    ADMIN_DIRECTORY,
    DIRECTORY,
    DirectoryParams,
    HistoryParams,
)
from sui_bot.telegram.support.publication.publisher import HistoryPublisher


@dataclass(frozen=True)
class PreviousHistory:
    token: str = field(repr=False)
    params: HistoryParams


class NoticeHistory:
    def __init__(self, histories: HistoryPublisher, directories: DirectoryViews) -> None:
        self.histories, self.directories = histories, directories

    async def previous(self, actor: Actor, ticket_id: int) -> PreviousHistory | None:
        async with (
            self.histories.repository.database.connect() as connection,
            connection.execute(
                "SELECT p.view_token,v.state_json FROM support_presentations p "
                "JOIN navigation_views v ON v.token=p.view_token "
                "WHERE p.actor_id=? AND p.ticket_id=? AND p.requires_admin=? "
                "AND p.phase='complete' "
                "AND EXISTS(SELECT 1 FROM navigation_messages n WHERE n.actor_id=p.actor_id "
                "AND (n.active_token IN (p.view_token,p.footer_token) OR EXISTS("
                "SELECT 1 FROM support_form_ui u JOIN support_forms f ON f.id=u.form_id "
                "WHERE u.prompt_token=n.active_token AND f.actor_id=p.actor_id "
                "AND f.origin_token IN (p.view_token,p.footer_token)))) "
                "ORDER BY p.rowid DESC LIMIT 1",
                (actor.user_id, ticket_id, actor.administrator),
            ) as cursor,
        ):
            row = await cursor.fetchone()
        if row is None:
            return None
        params = HistoryParams.model_validate(ViewState.model_validate_json(row[1]).params)
        return PreviousHistory(row[0], params)

    async def directory(self, actor: Actor, previous: PreviousHistory | None, notice: View) -> View:
        params, parent = DirectoryParams(), None
        screens, clock = self.histories.screens, self.histories.clock
        administrator = self.histories.access.administrator(actor.user_id)
        if previous is not None and previous.params.directory_token is not None:
            try:
                origin = await screens.navigation.origin(
                    previous.params.directory_token,
                    actor.user_id,
                    actor.user_id,
                    now=clock(),
                    administrator=administrator,
                )
                if origin.requires_admin != actor.administrator or origin.state.route not in {
                    DIRECTORY,
                    ADMIN_DIRECTORY,
                }:
                    raise NavigationUnavailable()
                params, parent = (
                    DirectoryParams.model_validate(origin.state.params),
                    origin.parent_token,
                )
            except NavigationUnavailable:
                pass
        screen = await self.directories.build(actor, params, back=parent is not None)
        try:
            prepared = await screens.prepare(
                actor.user_id,
                screen,
                now=clock(),
                parent_token=parent,
                requires_admin=actor.administrator,
                administrator=administrator,
            )
        except NavigationUnavailable:
            if parent is None:
                raise
            prepared = await screens.prepare(
                actor.user_id,
                await self.directories.build(actor, params, back=False),
                now=clock(),
                requires_admin=actor.administrator,
                administrator=administrator,
            )
        return await screens.navigation.remember_return(
            prepared, notice, now=clock(), administrator=administrator
        )

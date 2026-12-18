"""SQL-backed notices advertise a public event without copying private history."""

from sui_bot.navigation.models import ViewState
from sui_bot.support.models import Actor
from sui_bot.support.repository import SupportRepository
from sui_bot.telegram.links import user_reference
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.support.copy import SupportCopy
from sui_bot.telegram.support.notices.models import ADMIN_NOTICE, NOTICE, Intent


class NoticeViews:
    def __init__(self, support: SupportRepository, copy: SupportCopy) -> None:
        self.support, self.copy = support, copy

    async def build(self, intent: Intent, actor: Actor) -> Screen:
        ticket = await self.support.get(actor, intent.ticket_id)
        kind = intent.kind
        unseen = await self.support.unseen(actor, ticket.id)
        body = (
            "support.notice.body." if actor.administrator else "support.customer.notice."
        ) + kind
        if kind == "message" and unseen == 0:
            body += ".displayed"
        return Screen(
            await self.copy.content.get("support.notice.title." + kind),
            await self.copy.fill(
                body,
                ticket=str(ticket.id),
                subject=ticket.subject or await self.copy.text("support.subject.missing"),
                tgid=user_reference(ticket.user_id) if actor.administrator else "",
                unseen=str(unseen),
                date=await self.copy.stamp(intent.created_at),
            ),
            ViewState(
                route=ADMIN_NOTICE if actor.administrator else NOTICE,
                params={"ticket_id": ticket.id},
                actions={"open": {}},
            ),
            (
                (ScreenButton(await self.copy.text("support.notice.open"), "open"),),
                (ScreenButton(await self.copy.text("button.close"), "close"),),
            ),
        )

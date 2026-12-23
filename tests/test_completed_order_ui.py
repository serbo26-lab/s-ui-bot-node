"""Check the customer receipt and the staff reconciliation control for each operation."""

from sui_bot.content.defaults import stock
from sui_bot.content.repository import ContentRepository
from sui_bot.orders.models import OrderKind
from sui_bot.payments.reading.history import History
from sui_bot.telegram.access_notices import AccessNotices
from sui_bot.telegram.accounts.history import PaymentViews
from sui_bot.telegram.copy import SqlCopy
from tests.test_batch_settlement import ACTORS, drain, prepare, settle
from tests.trial_fixtures import issuance as issuance


async def test_completed_order_text_and_actions(issuance, admin):
    await prepare(issuance)
    content = ContentRepository(issuance.database)
    await content.seed(stock())
    history = History(issuance.database, lambda actor: actor == 200)
    views = PaymentViews(history, SqlCopy(content), manual=False)
    actor = ACTORS[0]
    notices = AccessNotices(
        admin.bot, issuance.database, SqlCopy(content), lambda uid: uid == actor
    )
    client = None
    for kind, expected in (
        (OrderKind.PURCHASE, "Подписка оформлена"),
        (OrderKind.RENEW, "Подписка продлена"),
        (OrderKind.CHANGE, "Тариф изменён"),
    ):
        if kind == OrderKind.RENEW:
            issuance.panel.cards[0].update(up=1, down=1, remark="")
        key = await settle(issuance, actor, kind, client)
        await drain(issuance)
        client = issuance.panel.cards[0]["id"]
        record = await history.selected(actor, key, staff=False)
        screen = await views.record(record, False)
        assert expected in screen.body.text
        assert "check" not in screen.state.actions
        staff = await views.record(await history.selected(200, key, staff=True), True)
        assert "check" in staff.state.actions
        start = len(admin.session.calls)
        await notices.deliver()
        await notices.deliver()
        sent = [
            call.text
            for call in admin.session.calls[start:]
            if call.__api_method__ == "sendMessage"
        ]
        assert len(sent) == 1
        assert expected in sent[0]

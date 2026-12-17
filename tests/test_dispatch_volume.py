"""Synthetic batches exercise the existing workers without Telegram or network access."""

import asyncio
from collections import Counter
from dataclasses import replace
from datetime import timedelta

from sui_bot.broadcasts.audiences import Audience, BroadcastAudience
from sui_bot.broadcasts.results import BroadcastResults
from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.reminders.models import Observation, Policy
from sui_bot.reminders.queue import ReminderQueue
from sui_bot.reminders.reading import ReminderSource
from sui_bot.telegram.reminders.sending import ReminderDeliveries
from sui_bot.trials.reading import TrialReads
from sui_bot.users.access import ActiveAccessSource
from sui_bot.users.availability import KnownUsers
from tests.native_panel_fixtures import summary
from tests.test_broadcast_ui import app as app
from tests.test_broadcast_ui import delivery, observe, rows
from tests.test_reminder_sending import sending as sending
from tests.trial_fixtures import NOW
from tests.trial_fixtures import issuance as issuance


async def test_two_independent_populations_and_repeated_inventory(issuance):
    panel = issuance.panel
    db = issuance.database
    panel.cards = [
        summary(
            id=n + 1,
            name=f"Sample_{n}",
            desc=f"TGID={100 + n % 1000} PLAN=example",
            expiry=int(NOW.timestamp()) + 3600,
        )
        for n in range(10_000)
    ]
    grants = TrialReads(db, panel, "primary")
    plans = CatalogMarkers(db)
    reminders = ReminderQueue(ReminderSource(panel, plans, grants), db)
    broadcasts = BroadcastAudience(
        ActiveAccessSource(panel, plans, grants), KnownUsers(db), lambda uid: uid == 100
    )
    for _ in range(2):
        queue, audience = await asyncio.gather(
            reminders.read(Policy(), now=NOW), broadcasts.observe(Audience.PAID, now=NOW)
        )
        assert len(queue.rows) == len({item.reference for item in queue.rows}) == 10_000
        assert audience.recipients == tuple(range(101, 1100))
        assert audience.excluded_administrators == 1
    assert not panel.writes


async def test_concurrent_customers_and_broadcast_restart(app):
    recipients = set(range(42, 79))
    for start in range(43, 79, 12):
        await asyncio.gather(*(observe(app, n) for n in range(start, start + 12)))
    await app.text("/admin")
    await app.click("broadcast")
    await app.text("Example batch")
    await app.click("audience_all_known")
    form = (await app.view()).state.params["form_id"]
    button = app.button_data("confirm")
    for _ in range(2):
        await app.click("confirm", data=button)
    assert len(await rows(app)) == len(recipients)

    async def allowed(actor):
        return actor in recipients

    for expected in [16, 32, 37, 37]:
        await delivery(app, allowed=allowed).tick()
        result = await BroadcastResults(app.database).read(form)
        assert result.sent == expected
        assert result.pending == len(recipients) - expected
    actual = Counter(
        call.chat_id
        for call in app.session.calls
        if call.__api_method__ == "sendMessage"
        and call.chat_id in recipients
        and call.text == "Example batch"
    )
    assert actual == Counter(recipients)


async def test_reminder_pass_is_bounded_and_recreated_workers_drain_it_once(sending):
    targets = tuple(replace(sending.target, client_id=i, telegram_id=100 + i) for i in range(1, 36))
    sending.source.observe.side_effect = lambda *, now: Observation(now, targets, frozenset())
    for minute, count in ((0, 32), (1, 32), (5, 35), (10, 67), (15, 70), (20, 70)):
        sending.clock.now = NOW + timedelta(minutes=minute)
        worker = ReminderDeliveries(
            sending.app.database,
            sending.service.queue,
            sending.service.publisher,
            sending.allowed,
            clock=lambda: sending.clock.now,
        )
        await worker.tick()
        sent = [
            call.chat_id
            for call in sending.app.session.calls
            if call.__api_method__ == "sendMessage"
        ]
        assert len(sent) == count
        phase_start = 35 if minute >= 10 else 0
        assert len(set(sent[phase_start:])) == count - phase_start
        assert (
            len((await worker.queue.read(Policy(), now=sending.clock.now)).rows)
            == 35 + phase_start - count
        )
    assert Counter(sent) == Counter({target.telegram_id: 2 for target in targets})

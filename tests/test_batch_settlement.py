"""Exercise a shared ledger across batches using only invented panel and payment data."""

import asyncio
import sqlite3
from contextlib import closing

from sui_bot.integrations.panel.native.trial_conversion import EditableTrial
from sui_bot.orders.access.apply import AccessWorker
from sui_bot.orders.access.review import AccessReviews, Choice
from sui_bot.orders.application.service import PaidPurchase
from sui_bot.orders.application.worker import PaidPurchaseWorker
from sui_bot.orders.checkout.service import PurchaseCheckout
from sui_bot.orders.models import OrderKind
from sui_bot.storage.database import Database
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.test_access_lifecycle import DAY, NOW, STAMP, frame
from tests.test_purchase_checkout import Admission, Pricing
from tests.test_review_boundaries import issue
from tests.test_settlement import reconcile
from tests.trial_fixtures import Panel, offer
from tests.trial_fixtures import issuance as issuance

ACTORS = tuple(range(101, 111))


class Fleet(Panel):
    async def group_facts(self, name):
        return self.group.model_copy(update={"name": name})

    async def edit_access(self, edit):
        card = next(row for row in self.cards if row["id"] == edit.client_id)
        wire = edit.wire(EditableTrial.model_validate(card))
        assert wire.pop("preserveTraffic")
        card.update(wire)
        self.writes.append(edit)


async def prepare(ctx):
    ctx.panel = Fleet()
    await offer(ctx.database, "second", price=13000)
    async with ctx.database.transaction() as conn:
        await conn.execute("UPDATE catalog_periods SET reset_days=NULL,auto_reset=0")
        await conn.execute(
            "UPDATE catalog_native_group_bindings SET group_name='Second' WHERE offer_key='second'"
        )
    for actor in ACTORS:
        await CustomerRepository(ctx.database).observe(
            TelegramIdentity(telegram_id=actor, username=None, first_name="Synthetic"), NOW
        )


async def order(ctx, actor, kind, client_id):
    origin = await frame(ctx.database, NOW, actor=actor)
    if kind == OrderKind.PURCHASE:
        pricing = Pricing()
        pricing.discount = 0
        checkout = PurchaseCheckout(
            ctx.database,
            ctx.panel,
            "primary",
            pricing,
            ACTORS.__contains__,
            admission=Admission(),
            clock=lambda: NOW,
        )
        proposal = await checkout.preview(origin, "example", "period")
        return await checkout.confirm(origin, proposal)
    service = AccessReviews(ctx.database, ctx.panel, "primary", ACTORS.__contains__)
    renew = kind == OrderKind.RENEW
    choice = Choice(
        kind=kind,
        client_id=client_id,
        offer="example" if renew else "second",
        period="period" if renew else None,
    )
    key, _ = await service.prepare(origin, choice, NOW)
    confirm = await frame(ctx.database, NOW, origin.token, actor)
    return await service.confirm(confirm, key, NOW)


async def settle(ctx, actor, kind, client_id):
    saved = await order(ctx, actor, kind, client_id)
    invoice = await issue(ctx, saved, actor=actor)
    amount = invoice.reference.expected.amount_minor
    fee = (0, 1100, 1200, 137)[actor % 4]
    total = (amount + fee) / 100
    result = await reconcile(
        ctx,
        invoice,
        paymentDetails={"currency": "RUB", "amount": total},
        paidAmount=total,
        pendingAmount=0,
        refundedAmount=0,
        comission=fee / 100,
        comissionType=0,
    )
    evidence = result.receipt.evidence
    assert evidence.customer_fee_minor == fee
    assert (evidence.order_amount_minor, evidence.received_amount_minor) == (amount, amount + fee)
    return saved.id


async def drain(ctx, passes=3):
    db = Database(ctx.database.path)
    purchase = PaidPurchaseWorker(PaidPurchase(db, ctx.panel, "primary", clock=lambda: NOW))
    access = AccessWorker(db, ctx.panel, "primary", lambda: NOW)
    for _ in range(passes):
        await purchase.apply_pending()
        await access.scan()


def restore(database, step):
    path = database.path.with_name(f"restored-{step}.sqlite")
    with closing(sqlite3.connect(database.path)) as source, closing(sqlite3.connect(path)) as copy:
        source.backup(copy)
        assert copy.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert not copy.execute("PRAGMA foreign_key_check").fetchall()
    return Database(path)


async def test_concurrent_customers_keep_their_own_access_across_worker_restarts(issuance):
    ctx = issuance
    await prepare(ctx)
    clients = {}
    names = {}
    for step, kind in enumerate((OrderKind.PURCHASE, OrderKind.RENEW, OrderKind.CHANGE), 1):
        if kind == OrderKind.RENEW:
            for card in ctx.panel.cards:
                card.update(up=card["id"], down=1, remark="Synthetic note")
        ids = await asyncio.gather(*(settle(ctx, a, kind, clients.get(a)) for a in ACTORS))
        await drain(ctx, passes=1)
        ctx.database = restore(ctx.database, step)
        await drain(ctx)
        assert len(ctx.panel.writes) == step * len(ACTORS)
        await drain(ctx)
        assert len(ctx.panel.writes) == step * len(ACTORS)
        assert len(ctx.panel.cards) == len(ACTORS)
        async with ctx.database.connect() as conn:
            rows = await conn.execute_fetchall(
                "SELECT order_id, native_client_id FROM commercial_access_applications "
                "WHERE phase='applied'"
            )
        applied = dict(rows)
        assert len(applied) == step * len(ACTORS)
        for actor, key in zip(ACTORS, ids, strict=True):
            assert applied[key] == clients.setdefault(actor, applied[key])
            card = await ctx.panel.client(clients[actor])
            assert f"TGID={actor}" in card.desc.split()
            assert card.expiry == STAMP + (30 if step == 1 else 60) * DAY
            assert card.group == ("Second" if step == 3 else "Synthetic group")
            assert card.enable
            assert names.setdefault(actor, card.name) == card.name
            if step > 1:
                assert (card.up, card.down) == (card.id, 1)
        assert len(set(names.values())) == len(ACTORS)

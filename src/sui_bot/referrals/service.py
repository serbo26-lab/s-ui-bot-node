"""First accepted link, distinct executed invitees and transaction-local pricing."""

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

import aiosqlite

from sui_bot.catalog.models import MIN_PRICE_MINOR
from sui_bot.identifiers import SQLITE_INTEGER_MAX
from sui_bot.orders.checkout.models import PurchaseUnavailable
from sui_bot.orders.models import Charge
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp


class Mode(StrEnum):
    ENABLED = "enabled"
    EARNED = "earned"
    PAUSED = "paused"


@dataclass(frozen=True)
class Policy:
    revision: int
    mode: Mode
    first: int
    step: int
    cap: int

    def effective(self, count: int) -> int:
        if not count or self.mode == Mode.PAUSED:
            return 0
        return min(self.cap, self.first + (count - 1) * self.step)


@dataclass(frozen=True)
class Summary:
    policy: Policy
    invited: int
    qualified: int

    @property
    def discount(self) -> int:
        return self.policy.effective(self.qualified)

    def charge(self, base: int) -> Charge:
        if base < MIN_PRICE_MINOR:
            raise PurchaseUnavailable()
        whole = (base * self.discount + 999_999) // 1_000_000
        return Charge(base_minor=base, discount_minor=min(whole * 100, base - MIN_PRICE_MINOR))


async def policy(connection: aiosqlite.Connection) -> Policy:
    async with connection.execute("SELECT * FROM referral_policy WHERE singleton=1") as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise PurchaseUnavailable()
    return Policy(row[1], Mode(row[2]), row[3], row[4], row[5])


async def summary(connection: aiosqlite.Connection, actor: int) -> Summary:
    async with connection.execute(
        "SELECT count(*),count(q.invitee) FROM referral_bindings b "
        "LEFT JOIN qualified_invitees q ON q.invitee=b.invitee WHERE b.inviter=?",
        (actor,),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise PurchaseUnavailable()
    return Summary(await policy(connection), row[0], row[1])


class Referrals:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def accept(self, actor: int, payload: str, now: datetime) -> bool:
        match = re.fullmatch(r"ref_([1-9]\d{0,18})", payload, re.ASCII)
        if not match:
            return False
        inviter = int(match[1])
        if inviter == actor or inviter > SQLITE_INTEGER_MAX:
            return False
        async with self.database.transaction() as connection:
            if (await policy(connection)).mode != Mode.ENABLED:
                return False
            async with connection.execute(
                "INSERT INTO referral_bindings(invitee,inviter,bound_at) "
                "SELECT u.telegram_id,p.telegram_id,? FROM customers u JOIN customers p "
                "WHERE u.telegram_id=? AND p.telegram_id=? ON CONFLICT(invitee) DO NOTHING",
                (to_timestamp(now), actor, inviter),
            ) as cursor:
                return cursor.rowcount == 1

    async def switch(self, actor: int, revision: int, mode: Mode, now: datetime) -> None:
        async with self.database.transaction() as connection:
            async with connection.execute(
                "UPDATE referral_policy SET revision=revision+1,mode=? "
                "WHERE singleton=1 AND revision=? AND mode<>?",
                (mode, revision, mode),
            ) as cursor:
                if cursor.rowcount != 1:
                    raise PurchaseUnavailable()
            await connection.execute(
                "INSERT INTO referral_modes VALUES(?,?,?,?)",
                (revision + 1, actor, mode, to_timestamp(now)),
            )

    async def charge(self, customer_ref: str, base_minor: int) -> Charge:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            async with connection.execute(
                "SELECT telegram_id FROM customers WHERE customer_ref=?", (customer_ref,)
            ) as cursor:
                row = await cursor.fetchone()
            if row is None:
                raise PurchaseUnavailable()
            return (await summary(connection, row[0])).charge(base_minor)

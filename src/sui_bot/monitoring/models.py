"""Observed entry actions and confirmed outcomes remain different sources."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Period(StrEnum):
    TODAY = "today"
    WEEK = "week"
    MONTH = "month"
    ALL = "all"


class Event(StrEnum):
    START = "start"
    MENU = "menu"
    FAQ = "faq"
    CONNECTION = "connection"
    PROFILE = "profile"
    REFERRALS = "referrals"
    SUPPORT = "support"
    PURCHASE_OPEN = "purchase_open"
    PURCHASE_PREVIEW = "purchase_preview"
    PURCHASE_PAYMENT = "purchase_payment"
    RENEW_OPEN = "renew_open"
    RENEW_PREVIEW = "renew_preview"
    RENEW_PAYMENT = "renew_payment"
    CHANGE_OPEN = "change_open"
    TRIAL_OPEN = "trial_open"


class MonitoringUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The monitoring observation is unavailable")


@dataclass(frozen=True)
class Window:
    period: Period
    since: datetime | None
    until: datetime
    timezone: str


@dataclass(frozen=True)
class Users:
    total: int
    unreachable: int
    new: int | None
    active: int | None
    unknown_first_seen: int


@dataclass(frozen=True)
class Count:
    value: int | None
    since: datetime | None
    partial: bool


@dataclass(frozen=True)
class Money:
    payments: int
    order_minor: int
    received_minor: int = 0
    unknown_received: int = 0


@dataclass(frozen=True)
class Executions:
    purchase: int
    renew: int
    change: int
    manual: int
    free: int
    refunds: int
    amount: int
    unknown: int


@dataclass(frozen=True)
class Snapshot:
    window: Window
    users: Users
    events: tuple[tuple[Event, Count], ...]
    money: Money
    trials_issued: Count
    executed: Executions

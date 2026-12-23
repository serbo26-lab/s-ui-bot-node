"""A normalized evidence package. Unknown source fields require an explicit mapping."""

import hashlib
import json
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, Field, JsonValue, StrictBool, StringConstraints, model_validator

from sui_bot.catalog.markers.importing import SourceOffer
from sui_bot.catalog.markers.models import Marker
from sui_bot.catalog.models import CatalogKey, PeriodTerms, SaleState, Value
from sui_bot.content.models import Entity, RichText
from sui_bot.external_sources.models import Definition
from sui_bot.features.models import Feature
from sui_bot.identifiers import Positive
from sui_bot.information.models import LinkValue, Visibility
from sui_bot.integrations.panel.models import Reference
from sui_bot.integrations.panel.native.groups import NativeGroupFacts
from sui_bot.integrations.panel.native.listeners import Listener
from sui_bot.orders.models import Charge, OrderKind, RequestKey
from sui_bot.referrals.service import Mode
from sui_bot.reminders.models import Policy, Stage
from sui_bot.support.media import StoredPart
from sui_bot.support.models import ContentType, Role, Status, WaitingFor
from sui_bot.telegram_proxies.models import Audience
from sui_bot.telegram_proxies.models import Value as ProxyValue
from sui_bot.users.models import TelegramIdentity, Username

Digest = Annotated[str, StringConstraints(strict=True, pattern="^[a-f0-9]{64}$")]
Key = Annotated[str, StringConstraints(strict=True, pattern=r"^[a-zA-Z0-9_.:-]{1,128}$")]


class Person(Value):
    identity: TelegramIdentity
    first_seen: AwareDatetime | None
    last_seen: AwareDatetime
    reachable_at: AwareDatetime | None = None
    unreachable_at: AwareDatetime | None = None


class Restriction(Value):
    id: RequestKey
    actor: Positive
    customer: Positive
    blocked: StrictBool
    reason: str
    at: AwareDatetime


class Copy(Value):
    key: Key
    text: str
    entities: tuple[dict[str, object], ...] = ()
    deleted: StrictBool = False
    revision: Positive = 1

    def rich(self) -> RichText:
        return RichText(self.text, tuple(Entity.from_dict(x) for x in self.entities))


class Period(Value):
    key: CatalogKey
    terms: PeriodTerms
    enabled: StrictBool


class Plan(SourceOffer):
    state: SaleState
    description: RichText = RichText("")
    periods: tuple[Period, ...]
    group: NativeGroupFacts | None
    verified_at: AwareDatetime | None


class ReferralPolicy(Value):
    mode: Mode
    first_bp: int = Field(strict=True, ge=0, le=10000)
    step_bp: int = Field(strict=True, ge=0, le=10000)
    cap_bp: int = Field(strict=True, ge=0, le=10000)


class Binding(Value):
    invitee: Positive
    inviter: Positive
    at: AwareDatetime


class HistoricalPaymentEvent(Value):
    id: Positive
    kind: Key
    at: AwareDatetime
    actor: int | None = Field(default=None, ge=0)
    role: Key
    # Keep earlier business-v1 records byte-identical on replay when no label is known.
    payment_method: str | None = Field(
        default=None, strict=True, repr=False, exclude_if=lambda value: value is None
    )
    details: dict[str, JsonValue] = Field(default_factory=dict)


class HistoricalOrder(Value):
    id: Key
    owner: Positive
    kind: OrderKind
    offer: CatalogKey
    period: CatalogKey
    terms: PeriodTerms | None
    charge: Charge | None
    created: AwareDatetime
    provider: Literal["platega", "stars", "test_stars", "manual"]
    status: Key
    method: Key | None = None
    transaction: Key | None = None
    verified_minor: Positive | None = None
    verified_at: AwareDatetime | None = None
    received_minor: Positive | None = None
    stars: Positive | None = None
    refunded_minor: Positive | None = None
    refunded_at: AwareDatetime | None = None
    manual_actor: Positive | None = None
    manual_at: AwareDatetime | None = None
    applied_at: AwareDatetime | None = None
    qualification_at: AwareDatetime | None = None
    proof_sha256: Digest | None = None
    unresolved: StrictBool
    events: tuple[HistoricalPaymentEvent, ...] = ()

    @model_validator(mode="after")
    def evidence(self) -> Self:
        if self.provider == "test_stars":
            if self.qualification_at:
                raise ValueError("Test case cannot contribute")
            return self
        self.validate_funds()
        self.validate_qualification()
        if self.verified_minor and self.charge and self.verified_minor != self.charge.amount_minor:
            raise ValueError("Verified amount differs from the original charge")
        if self.received_minor and (
            self.verified_minor is None or self.received_minor < self.verified_minor
        ):
            raise ValueError("Gross receipts require a verified order amount")
        if self.stars is not None and (self.provider != "stars" or self.charge is not None):
            raise ValueError("Stars must not be treated as RUB")
        authorizations = [d for d in (self.manual_at, self.verified_at) if d is not None]
        if self.qualification_at and (
            self.unresolved or not authorizations or self.qualification_at < min(authorizations)
        ):
            raise ValueError("Qualification lacks timely authority")
        return self

    def validate_funds(self) -> None:
        for amount, stamp in (
            (self.manual_actor, self.manual_at),
            (self.verified_minor, self.verified_at),
            (self.refunded_minor, self.refunded_at),
        ):
            if (amount is None) != (stamp is None) or (stamp and stamp < self.created):
                raise ValueError("Dated evidence is required")
        if self.verified_minor and not (self.provider == "platega" and self.transaction):
            raise ValueError("Verified funds require their transaction")
        if self.refunded_minor and (
            not self.verified_minor
            or self.refunded_minor > (self.received_minor or self.verified_minor)
            or not self.verified_at
            or not self.refunded_at
            or self.refunded_at < self.verified_at
        ):
            raise ValueError("Refund is not correlated")

    def validate_qualification(self) -> None:
        if self.applied_at and self.applied_at < self.created:
            raise ValueError("Invalid execution time")
        if (self.verified_at or self.manual_at or self.applied_at) and not self.proof_sha256:
            raise ValueError("Historical facts require a source proof")
        if self.qualification_at and not (
            self.applied_at
            and self.qualification_at >= self.applied_at
            and self.charge
            and self.charge.amount_minor > 0
            and (self.verified_at or self.manual_at)
        ):
            raise ValueError("Unproved referral qualification")
        if any(event.at < self.created for event in self.events):
            raise ValueError("Historical event predates its order")


class Question(Value):
    id: int = Field(strict=True, ge=0)
    parent: int | None
    title_key: Key
    body_key: Key
    url: str | None = None
    enabled: StrictBool = True
    created: AwareDatetime
    updated: AwareDatetime


class Info(Value):
    id: RequestKey
    value: LinkValue


class Proxy(Value):
    id: Positive
    value: ProxyValue
    created: AwareDatetime
    updated: AwareDatetime


class Source(Value):
    id: Positive
    value: Definition
    created: AwareDatetime
    updated: AwareDatetime
    checked_at: AwareDatetime | None
    check_ok: StrictBool | None


class Message(Value):
    id: Positive
    sender: int = Field(strict=True, ge=0)
    role: Role
    text: str
    entities: tuple[dict[str, object], ...] = ()
    kind: ContentType = "text"
    file_id: str | None = None
    file_name: str | None = None
    mime_type: str | None = None
    at: AwareDatetime
    album: tuple[StoredPart, ...] = Field(default=(), max_length=10)


class Ticket(Value):
    id: Positive
    customer: Positive
    username: Username | None
    status: Status
    waiting_for: WaitingFor
    subject: str | None
    created: AwareDatetime
    updated: AwareDatetime
    closed: AwareDatetime | None
    reopened: AwareDatetime | None
    replied: AwareDatetime | None
    messages: tuple[Message, ...]


class Reminder(Value):
    client: Positive
    owner: Positive
    expiry: Positive
    stage: Stage
    result: Literal["delivered", "uncertain"]
    at: AwareDatetime


class HistoricalReminder(Value):
    kind: Literal["run", "delivery"]
    id: Positive
    at: AwareDatetime
    digest: Digest
    payload: dict[str, JsonValue] = Field(default_factory=dict)


class Package(Value):
    version: Literal["business-v1"]
    exported_at: AwareDatetime
    source_schema: Digest
    source_archive: Digest
    panel_key: Reference
    server_code: Marker
    customers: tuple[Person, ...]
    restrictions: tuple[Restriction, ...]
    plans: tuple[Plan, ...]
    local_inventory: tuple[Listener, ...] = ()
    default_inbounds: tuple[Positive, ...] = ()
    trial_inbounds: tuple[Positive, ...] | None = None
    orders: tuple[HistoricalOrder, ...]
    referral_policy: ReferralPolicy
    bindings: tuple[Binding, ...]
    copy_slots: tuple[Copy, ...]
    switches: dict[Feature, StrictBool]
    questions: tuple[Question, ...]
    routes: dict[Key, int | None]
    instruction_pages: tuple[Positive, ...] = ()
    information: Visibility
    information_links: tuple[Info, ...]
    tickets: tuple[Ticket, ...]
    media_bot_id: Positive | None
    proxy_audience: Audience
    proxies: tuple[Proxy, ...]
    sources: tuple[Source, ...]
    reminder_policy: Policy
    reminder_marks: tuple[Reminder, ...]
    reminder_archive: tuple[HistoricalReminder, ...] = ()
    excluded_trials: int = Field(strict=True, ge=0)
    unmapped: dict[Key, Positive]


def unique(items: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate field")
    return result


def load(directory: Path, source: Path, digest: str) -> Package:
    path = source.resolve(strict=True)
    if not path.is_relative_to(directory.resolve(strict=True)) or not path.is_file():
        raise ValueError("Untrusted package location")
    maximum = 64 * 1024 * 1024
    with path.open("rb") as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Source size or digest mismatch")
    json.loads(raw, object_pairs_hook=unique)
    return Package.model_validate_json(raw)

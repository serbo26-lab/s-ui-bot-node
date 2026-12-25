"""Native subscription URL projection, using the panel's own published base URI."""

from dataclasses import dataclass, field
from urllib.parse import quote, urlsplit

from sui_bot.integrations.panel.errors import PanelError

FORMAT_ORDER = ("clash", "happ", "shadowrocket", "json", "plain")
KNOWN_FORMATS = frozenset(FORMAT_ORDER)
LEGACY_DELIVERY = frozenset({"clash", "happ", "json", "plain"})
DEFAULT_VISIBLE = frozenset({"clash", "happ"})
IMPORT_FORMATS = frozenset({"clash", "happ", "shadowrocket"})


def known_formats(value: object, allowed: frozenset[str]) -> frozenset[str] | None:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        return None
    return frozenset(value).intersection(allowed)


def subscription_base(value: object) -> str:
    if not isinstance(value, dict):
        raise PanelError("protocol_error", status=200)
    base = value.get("subURI")
    if not isinstance(base, str):
        raise PanelError("protocol_error", status=200)
    try:
        parsed = urlsplit(base)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or parsed.port == 0
            or not parsed.path.endswith("/")
            or len(base) > 2048
            or "\\" in base
            or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in base)
        ):
            raise ValueError("Invalid native subscription base")
        parsed.hostname.encode("idna")
    except ValueError:
        raise PanelError("protocol_error", status=200) from None
    return base


@dataclass(frozen=True)
class SubscriptionContext:
    base: str = field(repr=False)
    formats: frozenset[str] = frozenset()
    delivery_formats: frozenset[str] = LEGACY_DELIVERY

    @classmethod
    def from_load(cls, value: object) -> SubscriptionContext:
        base = subscription_base(value)
        if not isinstance(value, dict):
            raise PanelError("protocol_error", status=200)
        imports = known_formats(value.get("subImportFormats"), IMPORT_FORMATS) or frozenset()
        delivery = known_formats(value.get("subDeliveryFormats"), KNOWN_FORMATS)
        if delivery is None:
            delivery = LEGACY_DELIVERY
        # Older panels advertise only the import page. That is sufficient
        # evidence of the matching native Shadowrocket format, never a guess.
        delivery = delivery | imports
        return cls(base, imports, delivery)


@dataclass(frozen=True)
class SubscriptionURLs:
    happ: str = field(repr=False)
    clash: str = field(repr=False)
    formats: frozenset[str] = frozenset()
    delivery_formats: frozenset[str] = LEGACY_DELIVERY

    def address(self, kind: str) -> str | None:
        if kind not in KNOWN_FORMATS or kind not in self.delivery_formats:
            return None
        base = self.happ.partition("?")[0]
        if kind == "plain":
            return base
        return f"{base}?format={kind}"

    def rule_address(self, kind: str) -> str | None:
        if kind != "shadowrocket" or self.address(kind) is None:
            return None
        return self.happ.partition("?")[0] + "/shadowrocket.conf"

    def visible(self, enabled: frozenset[str]) -> tuple[tuple[str, str], ...]:
        return tuple(
            (kind, address)
            for kind in FORMAT_ORDER
            if kind in enabled and (address := self.address(kind)) is not None
        )

    def import_page(self, kind: str) -> str | None:
        """Only native HTTPS exports can be handed to the panel import page."""
        if kind not in self.formats or kind not in IMPORT_FORMATS:
            return None
        address = self.address(kind)
        if address is None:
            return None
        base, _, query = address.partition("?")
        page = f"{base}?format=import-{kind}"
        if not base.startswith("https://") or query != f"format={kind}" or len(page) > 2048:
            return None
        return page

    @classmethod
    def from_native(
        cls,
        base: str,
        name: str,
        formats: frozenset[str] = frozenset(),
        delivery_formats: frozenset[str] = LEGACY_DELIVERY,
    ) -> SubscriptionURLs:
        root = subscription_base({"subURI": base})
        # Native :subid is a single route segment. Do not invent a URL for a
        # name the native route cannot address or normalize an existing name.
        if name in {".", ".."} or "/" in name or not name:
            raise PanelError("subscription_url_unavailable")
        url = root + quote(name, safe="")
        return cls(url + "?format=happ", url + "?format=clash", formats, delivery_formats | formats)

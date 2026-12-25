"""Native subscription URL projection, using the panel's own published base URI."""

from dataclasses import dataclass, field
from urllib.parse import quote, unquote, urlsplit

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
            # Older panels may advertise only the installation page. The
            # per-client link endpoint is still required for Shadowrocket.
            delivery = LEGACY_DELIVERY | imports
        return cls(base, imports, delivery)


def shadowrocket_server_root(servers: str, name: str) -> tuple[str, str]:
    root, _, query = servers.partition("?")
    base, _, segment = root.rpartition("/")
    subscription_base({"subURI": base + "/"})
    if (
        query != "format=shadowrocket"
        or unquote(segment) != name
        or len(servers) > 2048
        or "#" in root
        or "\\" in root
        or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in root)
    ):
        raise PanelError("protocol_error", status=200)
    return root, base


def validate_shadowrocket_rules(rules: str, base: str) -> None:
    if not rules.startswith(base + "/"):
        raise PanelError("protocol_error", status=200)
    rule_path = rules.removeprefix(base + "/")
    token, sep, suffix = rule_path.partition("/")
    if (
        not sep
        or suffix != "shadowrocket.conf"
        or not token
        or any(not (char.isascii() and (char.isalnum() or char in ".-_")) for char in token)
        or len(rules) > 2048
    ):
        raise PanelError("protocol_error", status=200)


@dataclass(frozen=True)
class ShadowrocketLinks:
    """Only server-issued addresses; never reconstruct the signed rules token."""

    servers: str = field(repr=False)
    rules: str | None = field(default=None, repr=False)
    install: str | None = field(default=None, repr=False)

    @classmethod
    def from_response(cls, value: object, name: str) -> ShadowrocketLinks | None:
        if not isinstance(value, dict):
            raise PanelError("protocol_error", status=200)
        if value.get("problem"):
            return None
        servers = value.get("servers")
        rules = value.get("rules")
        install = value.get("install")
        if not isinstance(servers, str):
            raise PanelError("protocol_error", status=200)
        root, base = shadowrocket_server_root(servers, name)
        if rules is not None:
            if not isinstance(rules, str):
                raise PanelError("protocol_error", status=200)
            validate_shadowrocket_rules(rules, base)
        if install is not None and (
            install != root + "/shadowrocket/install" or len(install) > 2048
        ):
            raise PanelError("protocol_error", status=200)
        return cls(servers, rules, install)


@dataclass(frozen=True)
class SubscriptionURLs:
    happ: str = field(repr=False)
    clash: str = field(repr=False)
    formats: frozenset[str] = frozenset()
    delivery_formats: frozenset[str] = LEGACY_DELIVERY
    shadowrocket: ShadowrocketLinks | None = field(default=None, repr=False)

    def address(self, kind: str) -> str | None:
        if kind not in KNOWN_FORMATS or kind not in self.delivery_formats:
            return None
        if kind == "shadowrocket":
            return self.shadowrocket.servers if self.shadowrocket else None
        base = self.happ.partition("?")[0]
        if kind == "plain":
            return base
        return f"{base}?format={kind}"

    def rule_address(self, kind: str) -> str | None:
        if kind != "shadowrocket" or self.address(kind) is None or self.shadowrocket is None:
            return None
        return self.shadowrocket.rules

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
        if kind == "shadowrocket":
            if not address.startswith("https://") or self.shadowrocket is None:
                return None
            return self.shadowrocket.install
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
        shadowrocket: ShadowrocketLinks | None = None,
    ) -> SubscriptionURLs:
        root = subscription_base({"subURI": base})
        # Native :subid is a single route segment. Do not invent a URL for a
        # name the native route cannot address or normalize an existing name.
        if name in {".", ".."} or "/" in name or not name:
            raise PanelError("subscription_url_unavailable")
        url = root + quote(name, safe="")
        return cls(
            url + "?format=happ", url + "?format=clash", formats, delivery_formats, shadowrocket
        )

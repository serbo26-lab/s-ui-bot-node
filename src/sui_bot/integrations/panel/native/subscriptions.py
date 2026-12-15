"""Native subscription URL projection, using the panel's own published base URI."""

from dataclasses import dataclass, field
from urllib.parse import quote, urlsplit

from sui_bot.integrations.panel.errors import PanelError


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
class SubscriptionURLs:
    happ: str = field(repr=False)
    clash: str = field(repr=False)

    @classmethod
    def from_native(cls, base: str, name: str) -> SubscriptionURLs:
        root = subscription_base({"subURI": base})
        # Native :subid is a single route segment. Do not invent a URL for a
        # name the native route cannot address or normalize an existing name.
        if name in {".", ".."} or "/" in name or not name:
            raise PanelError("subscription_url_unavailable")
        url = root + quote(name, safe="")
        return cls(url + "?format=happ", url + "?format=clash")

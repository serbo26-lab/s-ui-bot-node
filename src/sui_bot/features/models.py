"""Known features have explicit scope; configuration grants no ownership or role."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from sui_bot.identifiers import Positive


class Feature(StrEnum):
    TRIAL = "trial"
    CATALOG = "catalog"
    SUBSCRIPTIONS = "subscriptions"
    PROFILE = "profile"
    SUPPORT = "support"
    FAQ = "faq"
    PROXY = "proxy"
    INFORMATION = "information"
    RENEW = "renew"
    CHANGE = "change"
    SUB_HAPP = "sub_happ"
    SUB_CLASH = "sub_clash"
    SUB_SHADOWROCKET = "sub_shadowrocket"
    SUB_JSON = "sub_json"
    SUB_PLAIN = "sub_plain"


MENU_FEATURES = tuple(Feature)[:8]
ENTRY_ONLY = frozenset({Feature.SUBSCRIPTIONS, Feature.PROFILE, Feature.SUPPORT, Feature.FAQ})
STORED_FEATURES = tuple(item for item in Feature if item != Feature.INFORMATION)


SUBSCRIPTION_FEATURES: Mapping[str, Feature] = {
    "clash": Feature.SUB_CLASH,
    "happ": Feature.SUB_HAPP,
    "shadowrocket": Feature.SUB_SHADOWROCKET,
    "json": Feature.SUB_JSON,
    "plain": Feature.SUB_PLAIN,
}


SUBSCRIPTION_DEFAULTS: Mapping[Feature, bool] = {
    Feature.SUB_HAPP: True,
    Feature.SUB_CLASH: True,
    Feature.SUB_SHADOWROCKET: False,
    Feature.SUB_JSON: False,
    Feature.SUB_PLAIN: False,
}


class FeatureConflict(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Feature settings changed; review the current configuration")


class FeatureUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Feature configuration is incomplete or unavailable")


class PolicyRevision(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    local: Positive
    information: Positive


@dataclass(frozen=True)
class FeatureSnapshot:
    revision: PolicyRevision
    flags: Mapping[Feature, bool]

    def enabled(self, feature: Feature) -> bool:
        return self.flags[Feature(feature)]

    def root_enabled(self, feature: Feature) -> bool:
        if Feature(feature) not in MENU_FEATURES:
            raise ValueError("An action-only control has no root menu entry")
        return self.enabled(feature)

    def contextual_enabled(self, feature: Feature) -> bool:
        selected = Feature(feature)
        return selected in ENTRY_ONLY or self.enabled(selected)

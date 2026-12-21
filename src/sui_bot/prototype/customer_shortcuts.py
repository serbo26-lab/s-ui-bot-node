"""Open a customer shortcut in its own message, keeping the source usable."""

from sui_bot.features.models import Feature
from sui_bot.features.repository import FeatureRepository
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.telegram.accounts.controller import Accounts
from sui_bot.telegram.accounts.profile import ACCOUNT
from sui_bot.telegram.subscriptions.controller import SubscriptionController
from sui_bot.telegram.subscriptions.params import SubscriptionParams


def wire_customer_shortcuts(accounts: Accounts, subscriptions: SubscriptionController) -> None:
    flags = FeatureRepository(accounts.copy.content.database)

    async def accesses(action: ResolvedAction, data: str, message_id: int) -> None:
        view = action.view
        if (
            view.requires_admin
            or view.state.route != ACCOUNT
            or not accounts.settings.allows_customer(view.actor_id)
            or not (await flags.get()).root_enabled(Feature.SUBSCRIPTIONS)
        ):
            raise NavigationUnavailable()
        await subscriptions.show(view.actor_id, SubscriptionParams())

    accounts.shortcuts["subscriptions"] = accesses

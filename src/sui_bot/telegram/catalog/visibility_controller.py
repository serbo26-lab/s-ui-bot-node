"""Confirmed publication uses existing native reads and bot-only visibility transitions."""

import json
from datetime import UTC, datetime

from sui_bot.catalog.binding.models import GroupChanged, GroupUnavailable
from sui_bot.catalog.models import CatalogConflict, CatalogUnavailable, SaleState
from sui_bot.catalog.publication.models import PublicationUnavailable
from sui_bot.catalog.publication.service import CatalogVisibility
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.telegram.catalog.controller import CatalogController
from sui_bot.telegram.catalog.params import OFFER, VISIBILITY, OfferParams, VisibilityParams
from sui_bot.telegram.catalog.visibility_views import VisibilityViews
from sui_bot.telegram.form_navigation import administrative_origin


class VisibilityController:
    def __init__(
        self, views: VisibilityViews, visibility: CatalogVisibility, catalog: CatalogController
    ) -> None:
        self.views, self.visibility, self.catalog = views, visibility, catalog
        self.publisher, self.copy = catalog.publisher, views.copy

    async def from_offer(self, action: ResolvedAction, message_id: int) -> str | None:
        self.catalog.require(action.view)
        if action.view.state.route != OFFER or action.name not in {"publish", "hide"}:
            raise NavigationUnavailable()
        params = OfferParams.model_validate(action.view.state.params)
        target = SaleState.PUBLISHED if action.name == "publish" else SaleState.HIDDEN
        try:
            proposal = await self.visibility.preview(
                action.view, params.key, params.revision, target
            )
            screen = await self.views.review(proposal)
            await self.catalog.show(
                action.view.actor_id, screen, parent=action.view.token, message_id=message_id
            )
        except CatalogConflict, GroupChanged:
            return await self.copy.text("catalog.visibility.changed")
        except CatalogUnavailable, PublicationUnavailable, GroupUnavailable, PanelError:
            return await self.copy.text("catalog.visibility.unavailable")
        return None

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        view = action.view
        self.catalog.require(view)
        if view.state.route != VISIBILITY:
            raise NavigationUnavailable()
        # Native read facts are strict models: decode their persisted JSON shape
        # as JSON, preserving tuple/time validation without weakening those models.
        params = VisibilityParams.model_validate_json(json.dumps(view.state.params))
        if action.name == "close":
            await self.publisher.close(
                data, view.actor_id, message_id, now=datetime.now(UTC), administrator=True
            )
            return None
        if action.name not in {"save", "back"}:
            raise NavigationUnavailable()
        if view.parent_token is None:
            raise NavigationUnavailable()
        origin, _ = await administrative_origin(
            self.publisher, view.actor_id, view.parent_token, self.catalog.administrator
        )
        if origin.state.route != OFFER:
            raise NavigationUnavailable()
        if OfferParams.model_validate(origin.state.params).key != params.proposal.offer_key:
            raise NavigationUnavailable()
        try:
            if action.name == "save":
                await self.visibility.confirm(view, params.proposal)
            await self.catalog.restore(origin, message_id)
        except CatalogConflict, GroupChanged:
            return await self.copy.text("catalog.visibility.changed")
        except CatalogUnavailable, PublicationUnavailable, GroupUnavailable, PanelError:
            return await self.copy.text("catalog.visibility.unavailable")
        return None

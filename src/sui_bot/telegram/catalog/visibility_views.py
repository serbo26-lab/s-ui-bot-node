"""A durable visibility review contains the exact state and current publication facts."""

from sui_bot.catalog.models import CatalogConflict
from sui_bot.catalog.publication.models import VisibilityProposal
from sui_bot.navigation.models import ViewState
from sui_bot.telegram.catalog.groups.views import GroupViews
from sui_bot.telegram.catalog.params import VISIBILITY, VisibilityParams
from sui_bot.telegram.catalog.views import CatalogViews
from sui_bot.telegram.screens import Screen, ScreenButton


class VisibilityViews:
    def __init__(self, catalog: CatalogViews, groups: GroupViews) -> None:
        self.catalog, self.groups, self.copy = catalog, groups, catalog.copy

    async def review(self, proposal: VisibilityProposal) -> Screen:
        header = await self.catalog.queries.offer_header(proposal.offer_key)
        if header.revision != proposal.base_revision or header.state != proposal.previous:
            raise CatalogConflict()
        group = (
            await self.groups.facts(proposal.group)
            if proposal.group is not None
            else await self.copy.content.get("catalog.visibility.no_native_check")
        )
        key = "catalog.visibility.review." + proposal.target
        rows: list[tuple[ScreenButton, ...]] = [
            (await self.catalog.button("catalog.visibility.confirm." + proposal.target, "save"),)
        ]
        await self.catalog.tail(rows, back=True, back_key="catalog.visibility.cancel")
        return Screen(
            await self.copy.content.get("catalog.visibility.title"),
            await self.copy.fill(
                key,
                title=header.metadata.title,
                previous=await self.copy.text("catalog.state." + proposal.previous),
                target=await self.copy.text("catalog.state." + proposal.target),
                periods=str(header.available_periods),
                group=group,
            ),
            ViewState(
                route=VISIBILITY,
                params=VisibilityParams(proposal=proposal).model_dump(mode="json"),
                actions={"save": {}},
            ),
            tuple(rows),
        )

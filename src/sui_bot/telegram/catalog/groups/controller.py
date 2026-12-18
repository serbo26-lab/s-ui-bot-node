"""Group selection shares the bound catalog origin, confirmations and saved receipts."""

from datetime import UTC, datetime

from sui_bot.catalog.binding.interaction import GroupBindings
from sui_bot.catalog.binding.models import GroupChanged, GroupUnavailable
from sui_bot.catalog.binding.transfers import Plan, Transfers
from sui_bot.catalog.models import CatalogConflict, CatalogUnavailable
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.interaction.models import InputUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.catalog.controller import CatalogController
from sui_bot.telegram.catalog.groups.params import (
    GROUP_FORM,
    GROUPS,
    TRANSFER,
    GroupListParams,
    SelectionParams,
)
from sui_bot.telegram.catalog.groups.views import GroupViews
from sui_bot.telegram.catalog.params import OFFER, InputFormParams, OfferParams
from sui_bot.telegram.form_input import InputCopy, ReviewInput, TextFormRuntime
from sui_bot.telegram.form_navigation import administrative_origin, leave_form, update_id
from sui_bot.telegram.locks import ActorLocks


class GroupController:
    def __init__(
        self,
        views: GroupViews,
        bindings: GroupBindings,
        catalog: CatalogController,
        locks: ActorLocks,
    ) -> None:
        self.views, self.bindings, self.catalog = views, bindings, catalog
        self.publisher, self.administrator = catalog.publisher, catalog.administrator
        self.transfers: Transfers | None = None
        self.input = ReviewInput(
            TextFormRuntime(self.publisher, views.copy, bindings.inputs, locks, self.administrator),
            InputCopy(
                "catalog.group.use_review", "catalog.group.use_review", "catalog.unavailable"
            ),
            (GroupUnavailable,),
        )

    async def from_offer(self, action: ResolvedAction, message_id: int) -> None:
        self.catalog.require(action.view)
        if action.view.state.route != OFFER or action.name not in {"groups", "transfer"}:
            raise NavigationUnavailable()
        params = GroupListParams.model_validate(
            {
                **action.view.state.params,
                "transfer": action.name == "transfer",
                "offer_origin": action.view.token,
            }
        )
        await self.catalog.show(
            action.view.actor_id,
            await self.views.directory_screen(params, back=True),
            parent=action.view.token,
            message_id=message_id,
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.catalog.require(action.view)
        try:
            if action.view.state.route == TRANSFER and action.name == "save":
                if self.transfers is None or not action.view.parent_token:
                    raise GroupUnavailable()
                await self.transfers.approve(
                    action.view, Plan.model_validate(action.view.state.params), datetime.now(UTC)
                )
                previous = await self.publisher.navigation.origin(
                    action.view.parent_token,
                    action.view.actor_id,
                    action.view.actor_id,
                    now=datetime.now(UTC),
                    administrator=True,
                )
                await self.restore(previous, message_id)
                return await self.views.copy.text("transfer.accepted")
            if action.view.state.route in {GROUPS, TRANSFER}:
                await self._directory_action(action, data, message_id)
            elif action.view.state.route == GROUP_FORM:
                await self._form_action(action, data, message_id)
            else:
                raise NavigationUnavailable()
        except CatalogConflict:
            return await self.views.copy.text("catalog.edit.conflict")
        except GroupChanged:
            return await self.views.copy.text("catalog.group.changed")
        except PanelError, GroupUnavailable:
            return await self.views.copy.text("catalog.group.selection_failed")
        except CatalogUnavailable, InputUnavailable:
            return await self.views.copy.text("catalog.unavailable")
        return None

    async def _directory_action(self, action: ResolvedAction, data: str, message_id: int) -> None:
        view = action.view
        if action.name == "close":
            await self.catalog.act(action, data, message_id)
            return
        if action.name == "back":
            origin = await self.publisher.navigation.parent(
                data,
                view.actor_id,
                view.actor_id,
                message_id,
                now=datetime.now(UTC),
                administrator=True,
            )
            await self.restore(origin, message_id)
            return
        params = GroupListParams.model_validate(view.state.params)
        if action.name.startswith("group_"):
            selected = SelectionParams.model_validate(action.params)
            if params.transfer:
                if self.transfers is None:
                    raise GroupUnavailable()
                plan, _, _, _ = await self.transfers.inventory(
                    params.key, params.revision, selected.group_name
                )
                await self.catalog.show(
                    view.actor_id,
                    await self.views.transfer(plan),
                    parent=view.token,
                    message_id=message_id,
                )
                return
            form = await self.bindings.begin(
                view, params.key, params.revision, selected.group_name, update_id(action)
            )
            origin, source_message = await administrative_origin(
                self.publisher, form.actor_id, form.origin_token, self.administrator
            )
            await self.catalog.show(
                form.actor_id,
                await self.views.review(form),
                parent=origin.token,
                message_id=source_message,
            )
            return
        if action.name not in {"next", "refresh"}:
            raise NavigationUnavailable()
        selected_page = GroupListParams.model_validate({**params.model_dump(), **action.params})
        parent = view.token if action.name == "next" else view.parent_token
        await self.catalog.show(
            view.actor_id,
            await self.views.directory_screen(selected_page, back=parent is not None),
            parent=parent,
            message_id=message_id,
        )

    async def restore(self, origin: View, message_id: int) -> None:
        self.catalog.require(origin)
        if origin.state.route != GROUPS:
            await self.catalog.restore(origin, message_id)
            return
        await self.catalog.show(
            origin.actor_id,
            await self.views.directory_screen(
                GroupListParams.model_validate(origin.state.params),
                back=origin.parent_token is not None,
            ),
            parent=origin.parent_token,
            message_id=message_id,
        )

    async def _form_action(self, action: ResolvedAction, data: str, message_id: int) -> None:
        params = InputFormParams.model_validate(action.view.state.params)
        if action.name in {"back", "close"}:

            async def cancel() -> None:
                await self.bindings.cancel(
                    params.form_id, action.view.actor_id, params.revision, update_id(action)
                )

            await leave_form(
                self.publisher,
                action,
                data,
                message_id,
                cancel,
                self.restore,
                (GroupUnavailable, InputUnavailable),
            )
            return
        if action.name != "save":
            raise NavigationUnavailable()
        form = await self.bindings.get(params.form_id, action.view.actor_id)
        key = await self.bindings.save(
            params.form_id, action.view.actor_id, params.revision, update_id(action)
        )
        origin, _ = await administrative_origin(
            self.publisher, form.actor_id, form.origin_token, self.administrator
        )
        if origin.state.route != GROUPS:
            raise NavigationUnavailable()
        group_params = GroupListParams.model_validate(origin.state.params)
        origin, _ = await administrative_origin(
            self.publisher, form.actor_id, group_params.offer_origin, self.administrator
        )
        if (
            origin.state.route != OFFER
            or OfferParams.model_validate(origin.state.params).key != key
        ):
            raise NavigationUnavailable()
        await self.catalog.restore(origin, message_id)

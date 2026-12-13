"""Explicit profile ownership intersects every ticket filter, query and page."""

import pytest

from sui_bot.support.directory_models import TicketFilter
from tests.test_support_directory import ADMIN, OWNER, identifiers, imported
from tests.test_support_directory import support as support


async def test_owner_constraint_survives_every_keyset_page_and_search(support):
    for identifier in range(1, 28):
        await imported(
            support,
            identifier,
            user=100 if identifier % 2 else 200,
            status="closed",
            subject="Matching ticket",
        )
    seen, after = [], None
    while True:
        page = await support.directory(
            ADMIN, owner_id=100, selected=TicketFilter.CLOSED, query="Matching", after=after
        )
        seen.extend(identifiers(page))
        after = page.next_position
        if after is None:
            break
    assert seen == list(range(27, 0, -2))
    assert not (await support.directory(ADMIN, owner_id=100, query="#2")).tickets
    assert not (await support.directory(ADMIN, owner_id=100, selected=TicketFilter.OPEN)).tickets
    own = await support.directory(OWNER, owner_id=100)
    assert all(item.ticket.user_id == 100 for item in own.tickets)


@pytest.mark.parametrize("owner_id", [0, -1, True, 2**63])
async def test_invalid_owner_scope_does_not_fall_back_to_all_tickets(support, owner_id):
    with pytest.raises(ValueError):
        await support.directory(ADMIN, owner_id=owner_id)

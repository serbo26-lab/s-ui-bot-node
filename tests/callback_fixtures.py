"""Invented callback credentials and payloads never represent actual transactions."""

import json

from tests.test_catalog_drafts import NOW
from tests.test_platega_client import MERCHANT, SECRET, TRANSACTION


def body(**changes):
    return {
        "id": TRANSACTION,
        "amount": 90,
        "currency": "RUB",
        "status": "CONFIRMED",
        "paymentMethod": 2,
        "payload": "order:" + "a" * 32,
        **changes,
    }


def encoded_callback(**changes):
    return json.dumps(body(**changes)).encode()


async def receive(inbox, *, content=None, now=None, **changes):
    return await inbox.receive(
        changes.get("merchant", MERCHANT),
        changes.get("secret", SECRET),
        content if content is not None else encoded_callback(),
        now=now or NOW,
    )

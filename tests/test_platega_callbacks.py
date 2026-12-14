"""Only authenticated bounded hints enter the callback journal; none proves money."""

import json
from datetime import UTC, datetime
from decimal import Decimal, localcontext
from uuid import UUID

import pytest
from pydantic import ValidationError

from sui_bot.integrations.platega.callbacks import CallbackKind, decode_callback
from sui_bot.integrations.platega.errors import PlategaError
from sui_bot.payments.inbox.codec import encode
from tests.callback_fixtures import body
from tests.callback_fixtures import encoded_callback as content
from tests.test_platega_client import MERCHANT, SECRET, TRANSACTION
from tests.test_platega_client import settings as settings


def decode(settings, data=None, *, merchant=MERCHANT, secret=SECRET):
    return decode_callback(
        settings.credentials(), merchant, secret, data if data is not None else content()
    )


def test_authenticated_minimal_notice_remains_a_hint_not_verified_money(settings):
    value = decode(settings)
    assert value.merchant_id == UUID(MERCHANT)
    assert value.subject_id == UUID(TRANSACTION)
    assert value.kind == CallbackKind.TRANSACTION
    assert value.amount == Decimal(90)
    assert value.status == "CONFIRMED"
    assert SECRET not in repr(value)
    assert TRANSACTION not in repr(value)
    assert "order:" not in repr(value)


@pytest.mark.parametrize(
    "merchant,secret",
    [
        (None, SECRET),
        (MERCHANT, None),
        (MERCHANT, ""),
        (TRANSACTION, SECRET),
        (MERCHANT, "wrong"),
        (MERCHANT, SECRET + " "),
        ("☃", SECRET),
        (MERCHANT, "☃"),
        ("a" * 1025, SECRET),
    ],
)
def test_bad_authorization_is_rejected_before_body_parsing(settings, merchant, secret):
    with pytest.raises(PlategaError, match="callback_unauthorized"):
        decode(settings, b"not-json", merchant=merchant, secret=secret)


def test_header_uuid_case_is_normalized_without_changing_exact_secret_semantics(settings):
    assert decode(settings, merchant=MERCHANT.upper()).merchant_id == UUID(MERCHANT)


@pytest.mark.parametrize(
    "data",
    [
        b"[]",
        b"null",
        b"{",
        b'{"id":"a","id":"b"}',
        b'{"amount":NaN}',
        b'{"amount":Infinity}',
        b'{"amount":-Infinity}',
        b"x" * (64 * 1024 + 1),
    ],
)
def test_ambiguous_malformed_or_oversized_json_is_rejected(settings, data):
    with pytest.raises(PlategaError):
        decode(settings, data)


@pytest.mark.parametrize(
    "field,value",
    [
        ("id", "not-a-uuid"),
        ("id", None),
        ("amount", True),
        ("amount", -1),
        ("amount", "NaN"),
        ("amount", None),
        ("status", ""),
        ("status", "confirmed"),
        ("status", "SUBSCRIPTION_ ACTIVATED"),
        ("status", "X" * 65),
        ("currency", ""),
        ("paymentMethod", True),
        ("paymentMethod", -1),
        ("paymentMethod", "2"),
        ("payload", "x" * 257),
        ("payload", 1),
        ("subscriptionId", "bad"),
        ("paymentLinkId", "bad"),
        ("refundId", "bad"),
        ("refundAmount", -1),
        ("refundedAmount", True),
        ("refundableAmount", "Infinity"),
        ("isTrial", 1),
        ("nextChargeAt", "2030-01-01T10:00:00"),
        ("nextChargeAt", 123),
    ],
)
def test_invalid_known_callback_fields_fail_closed(settings, field, value):
    data = json.dumps(body(**{field: value})).encode()
    with pytest.raises(PlategaError, match="callback_protocol_error"):
        decode(settings, data)


@pytest.mark.parametrize("name", ["id", "amount", "currency", "status"])
def test_missing_required_hint_fields_are_not_invented(settings, name):
    data = body()
    del data[name]
    encoded = json.dumps(data).encode()
    with pytest.raises(PlategaError, match="callback_protocol_error"):
        decode(settings, encoded)


@pytest.mark.parametrize("payload", [None, ""])
def test_optional_or_empty_payload_is_not_replaced_with_an_order_guess(settings, payload):
    value = decode(settings, content(payload=payload))
    assert value.payload == payload
    data = body()
    del data["payload"]
    assert decode(settings, json.dumps(data).encode()).payload is None


@pytest.mark.parametrize(
    "status", ["SUBSCRIPTION_ACTIVATED", "SUBSCRIPTION_CANCELLED", "SUBSCRIPTION_FUTURE_STATUS"]
)
def test_subscription_status_uses_a_non_transaction_subject_identity(settings, status):
    assert decode(settings, content(status=status)).kind == CallbackKind.SUBSCRIPTION


def test_a_payment_for_a_recurring_subscription_is_still_a_transaction(settings):
    value = decode(settings, content(subscriptionId=MERCHANT, isTrial=True))
    assert value.kind == CallbackKind.TRANSACTION
    assert value.subscription_id == UUID(MERCHANT)
    assert value.is_trial is True


@pytest.mark.parametrize(
    "claims",
    [
        {"merchantId": TRANSACTION},
        {"mechantId": TRANSACTION},
        {"merchantId": MERCHANT, "mechantId": TRANSACTION},
        {"merchantId": None},
    ],
)
def test_optional_body_merchant_claim_cannot_contradict_authenticated_headers(settings, claims):
    data = content(**claims)
    with pytest.raises(PlategaError, match="callback_protocol_error"):
        decode(settings, data)


def test_equivalent_uuid_decimal_timezone_and_json_order_have_one_semantic_fingerprint(settings):
    first = body(amount="90.000", nextChargeAt="2030-01-01T12:00:00+02:00", merchantId=MERCHANT)
    second = body(amount=90, nextChargeAt="2030-01-01T10:00:00Z", id=TRANSACTION.upper())
    one = decode(settings, json.dumps(first).encode())
    two = decode(settings, json.dumps(second, sort_keys=True).encode())
    assert one.next_charge_at == datetime(2030, 1, 1, 10, tzinfo=UTC)
    assert one == two
    assert encode(one) == encode(two)


def test_large_negative_decimal_exponents_do_not_expand_or_depend_on_global_precision(settings):
    exponent = 10**9
    scientific = f"1e-{exponent}"
    data = content(amount=scientific)
    with localcontext() as context:
        context.prec = 2
        encoded, fingerprint = encode(decode(settings, data))
    assert len(encoded) < 500
    assert scientific in encoded
    assert len(fingerprint) == 64


def test_unknown_provider_fields_are_not_copied_into_private_event_storage(settings):
    encoded, _ = encode(decode(settings, content(untrustedDiagnostic=SECRET)))
    assert SECRET not in encoded
    assert "untrustedDiagnostic" not in encoded


def test_invalid_model_copy_cannot_bypass_the_storage_codec(settings):
    copied = decode(settings).model_copy(update={"amount": True})
    with pytest.raises(ValidationError):
        encode(copied)


@pytest.mark.parametrize("field", ["payload", "currency", "refundStatus"])
def test_unpaired_unicode_surrogate_is_a_redacted_protocol_error(settings, field):
    raw = content(**{field: "\ud800"})
    with pytest.raises(PlategaError, match="callback_protocol_error"):
        decode(settings, raw)


def test_zero_amount_and_signed_zero_have_the_same_bounded_semantic_encoding(settings):
    first, second = decode(settings, content(amount=0)), decode(settings, content(amount="-0.00"))
    assert encode(first) == encode(second)

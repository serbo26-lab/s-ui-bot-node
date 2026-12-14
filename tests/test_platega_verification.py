"""Synthetic provider evidence must match the immutable order exactly."""

import json
from decimal import Decimal, localcontext
from uuid import UUID

import pytest
from pydantic import ValidationError

from sui_bot.integrations.platega.errors import PaymentConflict, PlategaError
from sui_bot.integrations.platega.models import ExpectedPayment, Transaction
from sui_bot.integrations.platega.verification import verify_payment
from sui_bot.integrations.platega.wire import MAX_RESPONSE_BYTES, decode_transaction

TRANSACTION = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee1"
MERCHANT = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee2"
OTHER = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee3"
PAYLOAD = "order:synthetic-one"


@pytest.fixture
def expected():
    return ExpectedPayment(
        transaction_id=TRANSACTION, merchant_id=MERCHANT, payload=PAYLOAD, amount_minor=10000
    )


@pytest.fixture
def wire():
    return {
        "id": TRANSACTION,
        "mechantId": MERCHANT,
        "payload": PAYLOAD,
        "status": "CONFIRMED",
        "paymentDetails": {"amount": 100, "currency": "RUB"},
    }


def observation(wire, **fields):
    return decode_transaction(json.dumps({**wire, **fields}).encode())


def test_base_amount_is_verified_without_subtracting_a_merchant_fee(expected, wire):
    result = verify_payment(expected, observation(wire, comission=11, comissionType=1))
    assert result.order_amount_minor == result.received_amount_minor == 10000
    assert result.customer_fee_minor == result.rounding_minor == 0


@pytest.mark.parametrize("fee", ["11", "11.25", "0.01"])
def test_exact_buyer_fee_is_separate_from_purchased_value(expected, wire, fee):
    value = Decimal(100) + Decimal(fee)
    wire["paymentDetails"]["amount"] = str(value)
    result = verify_payment(expected, observation(wire, comission=fee, comissionType=0))
    assert result.order_amount_minor == 10000
    assert result.received_amount_minor == int(value * 100)
    assert result.customer_fee_minor == int(Decimal(fee) * 100)
    assert result.rounding_minor == 0


def test_established_sbp_whole_ruble_rounding_preserves_the_original_price(expected, wire):
    wire["paymentDetails"]["amount"] = 112
    value = observation(
        wire,
        comission="11.25",
        comissionType=0,
        paymentMethod="SBPQR",
        paidAmount=112,
        pendingAmount=0,
    )
    result = verify_payment(expected, value)
    assert result.order_amount_minor == 10000
    assert result.received_amount_minor == 11200
    assert result.customer_fee_minor == 1125
    assert result.rounding_minor == 75


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("id", UUID(OTHER), "transaction"),
        ("merchant_id", UUID(OTHER), "merchant"),
        ("payload", "order:another", "payload"),
        ("status", "PENDING", "status"),
        ("status", "DISPUTED", "status"),
        ("status", "CHARGEBACKED", "status"),
        ("status", "PARTIALLY_REFUNDED", "status"),
        ("status", "CANCELED", "status"),
        ("status", "NEW_PROVIDER_STATUS", "status"),
        ("currency", "USD", "currency"),
        ("currency", "rub", "currency"),
        ("amount", Decimal("99.99"), "amount"),
        ("amount", Decimal("100.01"), "amount"),
        ("amount", Decimal("100.00000000000000001"), "amount"),
    ],
)
def test_mismatched_confirmations_cannot_be_accepted(expected, wire, field, value, reason):
    observed = observation(wire).model_copy(update={field: value})
    with pytest.raises(PaymentConflict, match=reason):
        verify_payment(expected, observed)


@pytest.mark.parametrize(
    "changes",
    [
        {"comissionType": 1},
        {"comissionType": None},
        {"comission": "10.25"},
        {"comission": "11.251"},
        {"comission": 0},
        {"paymentMethod": "CARD"},
        {"paymentMethod": None},
        {"paidAmount": "111.99"},
        {"paidAmount": None},
        {"pendingAmount": 1},
        {"pendingAmount": None},
    ],
)
def test_rounding_is_not_a_generic_overpayment_tolerance(expected, wire, changes):
    wire["paymentDetails"]["amount"] = 112
    fields = {
        "comission": "11.25",
        "comissionType": 0,
        "paymentMethod": "SBPQR",
        "paidAmount": 112,
        "pendingAmount": 0,
    }
    observed = observation(wire, **(fields | changes))
    with pytest.raises(PaymentConflict, match="amount"):
        verify_payment(expected, observed)


def test_fractional_kopecks_cannot_be_saved_as_a_verified_receipt(expected, wire):
    wire["paymentDetails"]["amount"] = "111.251"
    observed = observation(wire, comission="11.251", comissionType=0)
    with pytest.raises(PaymentConflict, match="amount"):
        verify_payment(expected, observed)


def test_decimal_wire_numbers_are_lossless_and_independent_of_global_precision(expected, wire):
    wire["paymentDetails"]["amount"] = 111.25
    observed = observation(wire, comission=11.25, comissionType=0)
    assert observed.amount == Decimal("111.25")
    with localcontext() as context:
        context.prec = 3
        result = verify_payment(expected, observed)
    assert result.received_amount_minor == 11125


def test_largest_sql_money_value_is_not_rounded(wire):
    wire["paymentDetails"]["amount"] = "92233720368547758.07"
    order = ExpectedPayment(
        transaction_id=TRANSACTION,
        merchant_id=MERCHANT,
        payload=PAYLOAD,
        amount_minor=9_223_372_036_854_775_807,
    )
    result = verify_payment(order, observation(wire))
    assert result.order_amount_minor == result.received_amount_minor == order.amount_minor


@pytest.mark.parametrize(
    "amount", [True, -1, "invalid", "NaN", "Infinity", "-Infinity", "1" * 65, "1e9999"]
)
def test_invalid_money_is_a_redacted_protocol_error(wire, amount):
    wire["paymentDetails"]["amount"] = amount
    with pytest.raises(PlategaError, match="protocol_error"):
        observation(wire)


@pytest.mark.parametrize(
    "change",
    [
        {"id": "../../other"},
        {"id": "aaaaaaa-abbbb-4ccc-8ddd-eeeeeeeeeee1"},
        {"mechantId": None},
        {"merchantId": OTHER},
        {"payload": ""},
        {"payload": "x" * 257},
        {"payload": "line\nbreak"},
        {"status": None},
        {"paymentDetails": []},
        {"paymentDetails": {"currency": "RUB", "amount": None}},
        {"comissionType": False},
        {"comissionType": "0"},
        {"comissionType": 2},
    ],
)
def test_malformed_provider_data_never_produces_an_observation(wire, change):
    with pytest.raises(PlategaError, match="protocol_error"):
        observation(wire, **change)


def test_documented_merchant_typo_and_corrected_alias_are_both_unambiguous(wire):
    legacy = observation(wire)
    wire["merchantId"] = wire.pop("mechantId")
    corrected = observation(wire)
    wire["mechantId"] = MERCHANT
    both = observation(wire)
    assert legacy == corrected == both


def test_uuid_case_normalizes_before_identity_and_merchant_alias_checks(expected, wire):
    wire["id"] = TRANSACTION.upper()
    wire["merchantId"] = MERCHANT.upper()
    proof = verify_payment(expected, observation(wire))
    assert str(proof.transaction_id) == TRANSACTION
    assert str(proof.merchant_id) == MERCHANT


@pytest.mark.parametrize(
    "content",
    [
        b"null",
        b"[]",
        b"{}",
        b"not json",
        b"\xff",
        b'{"id":1,"id":2}',
        b'{"amount":NaN}',
        b'{"amount":Infinity}',
        b"[" * 1100,
    ],
)
def test_broken_or_ambiguous_json_is_not_an_order_receipt(content):
    with pytest.raises(PlategaError, match="protocol_error"):
        decode_transaction(content)


def test_response_budget_is_enforced_before_parsing():
    content = b" " * (MAX_RESPONSE_BYTES + 1)
    with pytest.raises(PlategaError, match="response_too_large"):
        decode_transaction(content)


def test_nested_duplicate_fields_are_also_rejected(wire):
    content = json.dumps(wire).replace('"amount": 100', '"amount": 100, "amount": 100')
    encoded = content.encode()
    with pytest.raises(PlategaError, match="protocol_error"):
        decode_transaction(encoded)


def test_unchecked_local_model_updates_cannot_bypass_validation(expected, wire):
    observed = observation(wire)
    invalid = expected.model_copy(update={"amount_minor": True})
    with pytest.raises(ValidationError):
        verify_payment(invalid, observed)


def test_direct_binary_float_inputs_are_rejected(wire):
    observed = observation(wire)
    data = observed.model_dump() | {"amount": 100.1}
    with pytest.raises(ValidationError):
        Transaction.model_validate(data)


def test_identities_and_payloads_are_absent_from_repr(expected, wire):
    observed = observation(wire)
    result = verify_payment(expected, observed)
    for model in (expected, observed, result):
        for value in (TRANSACTION, MERCHANT, PAYLOAD):
            assert value not in repr(model)

"""Deterministic method-free invoice contracts never round money or invent customer emails."""

import json
from decimal import Decimal

import pytest
from pydantic import ValidationError

from sui_bot.integrations.platega.creation import CreatedInvoice, CreateRequest, decode_invoice
from sui_bot.integrations.platega.errors import PlategaError
from sui_bot.integrations.platega.models import Value

TRANSACTION = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee1"
MERCHANT = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee2"
CHECKOUT = "https://checkout.example.test/?id=synthetic-secret"


@pytest.fixture
def request_value():
    return CreateRequest(
        merchant_id=MERCHANT,
        telegram_id=100,
        amount_minor=10001,
        payload="order:example",
        description="Rendered SQL description",
        return_url="https://bot.example.test/return",
        failed_url="https://bot.example.test/failed",
    )


@pytest.fixture
def response_value():
    return {
        "transactionId": TRANSACTION,
        "url": CHECKOUT,
        "status": "PENDING",
        "expiresIn": "00:15:00",
    }


def body(request):
    return json.loads(request.content(), parse_float=Decimal)


@pytest.mark.parametrize("minor", [1, 99, 100, 10001, 9_223_372_036_854_775_807])
def test_wire_amount_is_an_exact_unquoted_ruble_number(request_value, minor):
    request = request_value.model_copy(update={"amount_minor": minor})
    decoded = body(request)
    assert decoded["paymentDetails"] == {"amount": Decimal(minor) / 100, "currency": "RUB"}
    assert b'"amount":"' not in request.content()


def test_contract_has_no_preselected_method_or_caller_generated_transaction_id(request_value):
    decoded = body(request_value)
    assert set(decoded) == {
        "paymentDetails",
        "description",
        "return",
        "failedUrl",
        "payload",
        "metadata",
    }
    assert decoded["metadata"] == {"userId": "100", "user_email": "100@telegram.org"}


def test_identity_is_stable_across_orders_and_never_uses_a_username(request_value):
    original = body(request_value)
    another = request_value.model_copy(update={"payload": "order:another", "amount_minor": 20000})
    assert body(another)["metadata"] == original["metadata"]
    assert "userName" not in original["metadata"]
    assert "clientIp" not in original["metadata"]


def test_arbitrary_description_strings_are_encoded_not_interpolated_into_json(request_value):
    description = 'A "quoted" title\n}, "paymentMethod": 1, "other": "☃'
    request = request_value.model_copy(update={"description": description})
    decoded = body(request)
    assert decoded["description"] == description
    assert "paymentMethod" not in decoded


def test_serialization_is_deterministic_for_durable_intent_fingerprints(request_value):
    restored = CreateRequest.model_validate_json(request_value.model_dump_json())
    assert restored.content() == request_value.content()


@pytest.mark.parametrize("amount", [0, -1, True, 100.1, "100", 9_223_372_036_854_775_808])
@pytest.mark.filterwarnings("error")
def test_unchecked_request_money_cannot_reach_the_wire(request_value, amount):
    request = request_value.model_copy(update={"amount_minor": amount})
    with pytest.raises(ValidationError):
        request.content()


@pytest.mark.parametrize("description", ["", "  ", "x" * 1001, "\ud800"])
def test_description_must_be_rendered_nonempty_valid_unicode(request_value, description):
    request = request_value.model_copy(update={"description": description})
    with pytest.raises(ValidationError):
        request.content()


@pytest.mark.parametrize("field", ["return_url", "failed_url"])
@pytest.mark.parametrize(
    "url",
    [
        "http://bot.example.test/",
        "https://user:pass@bot.example.test/",
        "https://@bot.example.test/",
        "https://bot.example.test/#fragment",
        "https://[broken",
        "https://bot.example.test:0/",
        "https://bot.example.test:invalid/",
        "https://bot.example.test/line\nbreak",
        "https://bot.example.test/?text=" + "☃" * 700,
        "x" * 2049,
    ],
)
def test_return_urls_are_validated_before_preparing_a_request(request_value, field, url):
    request = request_value.model_copy(update={field: url})
    with pytest.raises(ValidationError):
        request.content()


def test_private_request_data_is_not_visible_in_its_representation(request_value):
    for field in (
        "merchant_id",
        "telegram_id",
        "payload",
        "description",
        "return_url",
        "failed_url",
    ):
        assert field + "=" not in repr(request_value)


@pytest.mark.parametrize("alias", ["url", "redirect", "both"])
def test_documented_checkout_aliases_are_accepted_only_when_unambiguous(response_value, alias):
    if alias == "redirect":
        response_value["redirect"] = response_value.pop("url")
    elif alias == "both":
        response_value["redirect"] = response_value["url"]
    invoice = decode_invoice(json.dumps(response_value).encode())
    assert str(invoice.transaction_id) == TRANSACTION
    assert invoice.checkout_url.get_secret_value() == CHECKOUT
    assert invoice.expires_in_seconds == 900
    assert "synthetic-secret" not in repr(invoice)


@pytest.mark.parametrize(
    "duration,seconds",
    [
        ("00:00:00", 0),
        ("01:02:03", 3723),
        ("99:59:59", 359999),
        ("1:00:00", 3600),
        ("0.00:15:00", 900),
        ("1.00:15:00", 87300),
        ("00:14:59.125", 899),
        ("00:15:00.1234567", 900),
    ],
)
def test_documented_duration_is_preserved_including_an_already_expired_link(
    response_value, duration, seconds
):
    response_value["expiresIn"] = duration
    invoice = decode_invoice(json.dumps(response_value).encode())
    assert invoice.expires_in_seconds == seconds


@pytest.mark.parametrize(
    "change",
    [
        {"transactionId": "not-a-uuid"},
        {"transactionId": None},
        {"url": None},
        {"redirect": "https://other.example.test/"},
        {"url": "http://checkout.example.test/"},
        {"url": "https://checkout.example.test:0/"},
        {"url": "https://[broken"},
        {"url": "https://@checkout.example.test/"},
        {"url": "https://checkout.example.test/#secret"},
        {"url": "x" * 2049},
        {"url": "https://checkout.example.test/?text=" + "☃" * 700},
        {"status": None},
        {"status": "x" * 65},
    ],
)
def test_malformed_success_is_an_unknown_create_outcome_not_an_empty_invoice(
    response_value, change
):
    encoded = json.dumps(response_value | change).encode()
    with pytest.raises(PlategaError, match="protocol_error"):
        decode_invoice(encoded)


def test_duplicate_create_members_use_the_same_strict_json_boundary(response_value):
    text = json.dumps(response_value).replace('"PENDING"', '"PENDING", "status": "CONFIRMED"')
    encoded = text.encode()
    with pytest.raises(PlategaError, match="protocol_error"):
        decode_invoice(encoded)


def test_a_create_response_is_never_verified_money(response_value):
    response_value["status"] = "CONFIRMED"
    invoice = decode_invoice(json.dumps(response_value).encode())
    assert isinstance(invoice, Value)
    assert not hasattr(invoice, "order_amount_minor")
    assert not hasattr(invoice, "payload")


def test_typed_invoice_revalidation_retains_the_protected_checkout_url(response_value):
    original = decode_invoice(json.dumps(response_value).encode())
    restored = CreatedInvoice.model_validate(original.model_dump())
    assert restored.checkout_url.get_secret_value() == CHECKOUT


@pytest.mark.parametrize(
    "duration",
    [
        None,
        900,
        True,
        "not-a-duration",
        "00:60:00",
        "00:00:60",
        "٠٠:١٥:٠٠",
        "00:1٢:00",
        "1.24:00:00",
        "x" * 41,
    ],
)
def test_unknown_advisory_duration_does_not_discard_a_valid_invoice(response_value, duration):
    response_value["expiresIn"] = duration
    invoice = decode_invoice(json.dumps(response_value).encode())
    assert str(invoice.transaction_id) == TRANSACTION
    assert invoice.checkout_url.get_secret_value() == CHECKOUT
    assert invoice.expires_in_seconds is None


def test_missing_advisory_duration_does_not_discard_a_valid_invoice(response_value):
    del response_value["expiresIn"]
    invoice = decode_invoice(json.dumps(response_value).encode())
    assert str(invoice.transaction_id) == TRANSACTION
    assert invoice.expires_in_seconds is None

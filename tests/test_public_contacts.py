"""Explicit public contacts reject ambiguous identities and redact validation input."""

import pytest
from pydantic import ValidationError

from sui_bot.config import Settings
from sui_bot.information.contacts import PublicContacts


@pytest.mark.parametrize(
    "value", ["@example", "abc", "12345", "example user", "x" * 33, "exampleé", "exampleя"]
)
def test_invalid_telegram_public_contact(value):
    with pytest.raises(ValidationError):
        PublicContacts(telegram_username=value)


@pytest.mark.parametrize(
    "value",
    [
        "mail",
        "name@example",
        "name@@example.test",
        "name@example..test",
        "name@-example.test",
        "name@example.test\r\nOther: hidden",
        "a" * 65 + "@example.test",
    ],
)
def test_invalid_email_public_contact(value):
    with pytest.raises(ValidationError) as error:
        PublicContacts(email=value)
    assert "input_value" not in str(error.value)


def test_contacts_are_not_copied_from_admins_and_do_not_appear_in_representations():
    assert PublicContacts().telegram_username is None
    assert PublicContacts().email is None
    value = PublicContacts(telegram_username="example_contact", email="mail+tag@example.test")
    assert value.email == "mail+tag@example.test"
    assert "example_contact" not in repr(value)
    assert "example.test" not in repr(value)


def test_base_settings_accept_explicit_contacts_and_default_to_no_contact(tmp_path):
    values = {
        "telegram": {
            "token_file": tmp_path / "unused.token",
            "expected_bot_id": 123456789,
            "administrators": [1],
        },
        "database": tmp_path / "runtime.sqlite",
        "content_file": tmp_path / "copy.json",
    }
    assert Settings.model_validate(values).public_contacts == PublicContacts()
    selected = Settings.model_validate(
        {**values, "public_contacts": {"email": "public@example.test"}}
    )
    assert selected.public_contacts.email == "public@example.test"
    assert selected.telegram.administrators == (1,)

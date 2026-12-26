"""Selected addresses and personal annotations use the same verified owner."""

from sui_bot.telegram.subscriptions.labels import subscription_label
from tests.native_panel_fixtures import native_settings as native_settings
from tests.test_subscription_browser import app as app
from tests.test_subscription_browser import open_card


def check_card(bot, client, note):
    urls = [
        b.copy_text.text for row in bot.session.markup.inline_keyboard for b in row if b.copy_text
    ]
    assert len(urls) == 2
    assert [b.url for row in bot.session.markup.inline_keyboard for b in row if b.url] == [
        url.replace("?format=", "?format=import-") for url in urls
    ]
    for url, kind in zip(urls, ("clash", "happ"), strict=True):
        assert url.endswith(f"Exact%20name%20{client}?format={kind}")
        assert url in bot.card_text()
    assert note in bot.card_text()


def test_label_boundary_keeps_short_names_exact():
    short = "a" * 24
    assert subscription_label(short) == short
    assert subscription_label(short + "z") == "aaaaaaaa…aaaz"


async def test_identical_short_labels_do_not_mix_up_addresses_or_notes(app):
    bot, server, _ = app
    names = {key: "sub_abcd" + digit * 24 + "ef01" for key, digit in [(10, "1"), (11, "2")]}
    for key, name in names.items():
        server.cards[key]["name"] = name
    await open_card(bot)
    await bot.click("note")
    await bot.text("Personal")
    for action, key in [("refresh", 10), ("next", 11), ("previous", 10)]:
        await bot.click(action)
        body = bot.card_text()
        assert "sub_abcd…ef01" in body
        assert ("Personal" in body) == (key == 10)
        assert (await bot.view()).state.params["client_id"] == key
        buttons = [b for row in bot.session.markup.inline_keyboard for b in row]
        base = "https://sub.example.test/access/" + names[key] + "?format="
        assert [b.copy_text.text for b in buttons if b.copy_text] == [base + "clash", base + "happ"]
        assert [b.url for b in buttons if b.url] == [base + "import-clash", base + "import-happ"]
        assert base + "clash" in body
        assert base + "happ" in body
        assert names[11 if key == 10 else 10] not in body


async def test_independent_notes_and_addresses(app):
    bot, _, _ = app
    await open_card(bot)
    await bot.click("note")
    await bot.text("x" * 101)
    assert "100" in bot.card_text()
    await bot.text("Family")
    check_card(bot, 10, "Family")
    await bot.click("next")
    assert "Family" not in bot.card_text()
    await bot.click("note")
    await bot.text("Personal")
    check_card(bot, 11, "Personal")
    await bot.click("previous")
    check_card(bot, 10, "Family")
    assert "Personal" not in bot.card_text()
    await bot.click("note")
    await bot.text("New label")
    check_card(bot, 10, "New label")
    await bot.click("note")
    await bot.click("delete_note")
    assert "New label" not in bot.card_text()
    await bot.click("next")
    check_card(bot, 11, "Personal")


async def test_note_cancel_and_changed_owner(app):
    bot, server, _ = app
    await open_card(bot)
    await bot.click("note")
    await bot.click("cancel_note")
    await bot.click("note")
    server.cards[10]["desc"] = "TGID=200 PLAN=sample"
    await bot.text("Private")
    async with bot.database.connect() as conn:
        assert not await conn.execute_fetchall("SELECT 1 FROM subscription_notes")

"""Opt-in pytest collector for offline, synthetic screen review. No transport credentials."""

import json
import os
import re
from functools import wraps
from pathlib import Path

from catalog_roles import install_audience, operator

from sui_bot.telegram.content import document_text
from sui_bot.telegram.screens import Screen
from sui_bot.telegram.support.history import HistoryViews
from tests.support.telegram_app import LocalSession

RECORDS = {}
STORY_CARDS = []
LINK = re.compile(
    r"(?i)(?:[a-z][a-z0-9+.-]*://|www\.|(?:t|telegram)\.me/)\S*"
    r"|(?:[0-9]{6,}:[\w-]{15,}|[A-Za-z0-9+/=_-]{30,})"
    r"|[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
    r"|(?<!\w)(?:\d{1,3}\.){3}\d{1,3}(?!\w)"
    r"|(?<!\w)@[a-zA-Z0-9_]{5,32}\b|(?<!\w)\d{8,18}(?!\w)"
)
CASE = "PYTEST_CURRENT_TEST"
HISTORY = ("support.history", "admin.support.history")


def scrub(text):
    # Replacements preserve UTF-16 boundaries used by the native formatting ranges.
    def replace(match):
        # A tiny GiB value can have as many decimal places as a Telegram identifier.
        if (
            text[max(0, match.start() - 2) : match.start()] == "0,"
            and re.fullmatch(r"0{5,8}[0-9]{1,2}", match.group())
            and text[match.end() :].startswith((" ГБ", " / "))
        ):
            return match.group()
        width = len(match.group().encode("utf-16-le")) // 2
        return "•" * width

    return LINK.sub(replace, text)


def rich(value):
    return {
        "text": scrub(value.text),
        "entities": [[str(e.type), e.offset, e.length] for e in value.entities],
    }


def card(screen):
    return {
        "route": screen.state.route,
        "blocks": [rich(document_text(screen.title, screen.body))],
        "inline": screen.state.route in {"support.input", "admin.support.input"}
        and bool(screen.state.params.get("inline")),
        "rows": [
            [
                [scrub(b.label), "link" if b.url else "copy" if b.copy_text else "button"]
                for b in row
            ]
            for row in screen.buttons
        ],
    }


def record(value, *, transported=False):
    if value["route"] == "admin.example.profile":
        # A fabricated route from the transport test, outside the application.
        return
    case = os.environ.get(CASE, "").split(" (")[0].split("[")[0].split("::")
    if len(case) < 2:
        return
    case = Path(case[0]).stem + "::" + case[-1]
    if not re.fullmatch(r"test_\w+::test_\w+", case):
        return
    identity = json.dumps(value, ensure_ascii=False)
    if "test_support_journey::" in case:
        if not transported and value["route"] not in {"telegram.alert", "menu.reply"}:
            if value["route"] != "telegram.message":
                STORY_CARDS.append(value)
            return
        identity += str(len(RECORDS))
    if identity not in RECORDS:
        RECORDS[identity] = {**value, "case": case}


def install_screens():
    original = Screen.__init__

    @wraps(original)
    def capture(screen, *args, **kwargs):
        original(screen, *args, **kwargs)
        if screen.state.route not in HISTORY:
            record(card(screen))

    Screen.__init__ = capture


def install_history():
    original = HistoryViews.build

    @wraps(original)
    async def capture(self, *args, **kwargs):
        result = await original(self, *args, **kwargs)
        item = card(result.controls)
        for entry in result.entries:
            block = rich(document_text(entry.heading, entry.body))
            block["role"] = entry.source.sender_role
            if entry.attachments:
                block["media"] = entry.source.content_type
                block["count"] = len(entry.attachments)
            item["blocks"].append(block)
        record(item)
        return result

    HistoryViews.build = capture


def observe_story_keyboard(markup):
    # A history link may prepare a hidden parent view. Only include keyboards
    # actually handed to the controlled Telegram transport in the walkthrough.
    buttons = getattr(markup, "inline_keyboard", None)
    if not buttons:
        return
    labels = [[scrub(b.text) for b in row] for row in buttons]
    for item in reversed(STORY_CARDS):
        if [[pair[0] for pair in row] for row in item["rows"]] == labels:
            record(item, transported=True)
            return
    raise AssertionError("Unmatched support keyboard")


def install_transport():
    original = LocalSession.make_request

    @wraps(original)
    async def capture(self, bot, method, timeout=None):
        name = method.__api_method__
        markup = getattr(method, "reply_markup", None)
        rows = getattr(markup, "keyboard", None)
        text = getattr(method, "text", None)
        if "test_support_journey.py::" in os.environ.get(CASE, ""):
            observe_story_keyboard(markup)
        if rows or getattr(markup, "remove_keyboard", False) is True:
            rows = rows or []
            record(
                {
                    "route": "menu.reply",
                    "operator": any("админ" in b.text.casefold() for row in rows for b in row),
                    "blocks": [
                        {
                            "text": scrub(text or ""),
                            "entities": [
                                [str(e.type), e.offset, e.length]
                                for e in getattr(method, "entities", None) or ()
                            ],
                        }
                    ],
                    "rows": [[[scrub(b.text), "reply"] for b in row] for row in rows],
                }
            )
        elif text and (
            name == "answerCallbackQuery"
            or (name == "sendMessage" and not markup and len(text) <= 4096)
        ):
            record(
                {
                    "operator": operator(method),
                    "route": "telegram.alert"
                    if name == "answerCallbackQuery"
                    else "telegram.message",
                    "blocks": [
                        {
                            "text": scrub(text),
                            "entities": [
                                [str(e.type), e.offset, e.length]
                                for e in getattr(method, "entities", None) or ()
                            ],
                        }
                    ],
                    "rows": [],
                }
            )
        return await original(self, bot, method, timeout)

    LocalSession.make_request = capture


def pytest_configure(config):
    if not os.environ.get("SUI_CATALOG"):
        raise ValueError("Provide SUI_CATALOG with a private output filename")
    install_audience()
    install_screens()
    install_history()
    install_transport()


def pytest_sessionfinish(session, exitstatus):
    data = {"exit": int(exitstatus), "records": list(RECORDS.values())}
    with Path(os.environ["SUI_CATALOG"]).open("x", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, separators=(",", ":"))

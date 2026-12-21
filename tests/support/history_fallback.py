"""Simulate a page whose contents cannot be encoded as a Telegram rich card."""

from unittest.mock import patch

from sui_bot.telegram.support.history import HistoryScreen


def unsupported_card():
    return patch.object(HistoryScreen, "native", return_value=None)

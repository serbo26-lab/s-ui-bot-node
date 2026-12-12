"""Shared, isolated aiogram application fixture."""

import pytest

from tests.support.telegram_app import create_harness


@pytest.fixture
async def admin(tmp_path):
    application = await create_harness(tmp_path)
    try:
        yield application
    finally:
        await application.bot.session.close()

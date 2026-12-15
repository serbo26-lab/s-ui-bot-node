"""Shared task construction validates intervals without starting application work."""

import logging
from unittest.mock import AsyncMock

import pytest

from sui_bot.jobs.periodic import PeriodicWorker


@pytest.mark.parametrize("name,interval", [("", 1), ("example", 0), ("example", float("nan"))])
def test_invalid_periodic_parameters_fail_before_start(name, interval):
    callback = AsyncMock()
    logger = logging.getLogger(__name__)
    with pytest.raises(ValueError):
        PeriodicWorker(callback, name=name, interval=interval, logger=logger)
    callback.assert_not_called()

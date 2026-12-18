"""Run the explicit prototype configuration without production access."""

import argparse
import asyncio
from pathlib import Path

from sui_bot.prototype.runtime import run_prototype
from sui_bot.service import private_arguments, private_logging

with private_logging("Prototype stopped. Check test identity, private files and integrations."):
    parser = argparse.ArgumentParser(
        description="Dedicated Telegram interface prototype", exit_on_error=False
    )
    parser.add_argument("--config", required=True, type=Path)
    arguments = private_arguments(parser)
    asyncio.run(run_prototype(arguments.config))

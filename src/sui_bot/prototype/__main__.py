"""Run the explicit prototype configuration without production access."""

import argparse
import asyncio
from pathlib import Path

from sui_bot.prototype.runtime import run_prototype

parser = argparse.ArgumentParser(description="Dedicated Telegram interface prototype")
parser.add_argument("--config", required=True, type=Path)
arguments = parser.parse_args()
asyncio.run(run_prototype(arguments.config))

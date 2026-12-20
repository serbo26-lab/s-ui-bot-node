"""Explicit release admission and process ownership on a Linux service host."""

import argparse
import asyncio
import hashlib
import logging
import os
import socket
import stat
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path

from sui_bot.config import Settings, TelegramSettings
from sui_bot.integrations.panel.transport import PANEL_EVENTS

SERVICE_CODES = PANEL_EVENTS | {"worker_cycle", "access_evidence"}


class CustomerIntake(TelegramSettings):
    """Only serve can construct the public customer policy. Roles remain numeric."""

    def allows_customer(self, user_id: int) -> bool:
        return type(user_id) is int and 0 < user_id <= 9_223_372_036_854_775_807


def protected(path: Path) -> None:
    if not path.is_absolute() or path.is_symlink() or not path.is_file():
        raise ValueError("A protected absolute file path is required")
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077:
        raise ValueError("Service files must be private")


def release(settings: Settings, config_path: Path) -> Settings:
    if "SUI_BOT_TEST_BOT_ID" in os.environ or settings.telegram.test_users:
        raise ValueError("Test configuration cannot activate public intake")
    if settings.panel is None or settings.payments is None:
        raise ValueError("Configure both commercial integrations before service startup")
    protected(config_path)
    for path in (
        settings.telegram.token_file,
        settings.panel.token_file,
        settings.payments.provider.merchant_id_file,
        settings.payments.provider.secret_file,
    ):
        protected(path)
    if not settings.database.is_absolute() or not settings.content_file.is_absolute():
        raise ValueError("Use absolute service paths")
    if settings.database.is_symlink():
        raise ValueError("Invalid database location")
    if settings.database.exists():
        protected(settings.database)
    if settings.payments.http and not settings.payments.http.bind_host.is_loopback:
        raise ValueError("Use a loopback callback listener behind the private proxy")
    settings.telegram.token()
    settings.panel.token()
    settings.payments.provider.credentials()
    return settings.model_copy(
        update={"telegram": CustomerIntake.model_validate(settings.telegram.model_dump())}
    )


@contextmanager
def ownership(database: Path, identity: int) -> Iterator[None]:
    """Abstract local sockets disappear on exit, including an unclean shutdown."""
    family = getattr(socket, "AF_UNIX", None)
    if family is None:
        raise RuntimeError("The live service requires Linux local socket ownership")
    with ExitStack() as stack:
        for value in (str(identity), str(database.resolve())):
            holder = stack.enter_context(socket.socket(family, socket.SOCK_DGRAM))
            try:
                holder.bind(b"\0sui.bot." + hashlib.sha256(value.encode()).digest())
            except OSError:
                raise RuntimeError("Cannot acquire exclusive local intake ownership") from None
        yield


class PrivateLog(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        # External libraries may include URLs, payloads and Telegram IDs in exceptions.
        component = record.name if record.name.startswith("sui_bot.") else "dependency"
        operation = getattr(record, "service_code", None)
        code = operation if isinstance(operation, str) and operation in SERVICE_CODES else "event"
        return f"{record.levelname} {component} {code}"


@contextmanager
def private_logging(failure: str) -> Iterator[None]:
    """Protect console commands without changing logging for library callers."""
    root = logging.getLogger()
    previous, level = root.handlers, root.level
    handler = logging.StreamHandler()
    handler.setFormatter(PrivateLog())
    root.handlers = [handler]
    root.setLevel(logging.WARNING)
    try:
        yield
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except Exception, asyncio.CancelledError:
        raise SystemExit(failure) from None
    finally:
        root.handlers = previous
        root.setLevel(level)
        handler.close()


def private_arguments(parser: argparse.ArgumentParser) -> argparse.Namespace:
    """Reject malformed input without echoing unexpected values on stderr."""
    try:
        arguments, extra = parser.parse_known_args()
    except argparse.ArgumentError:
        parser.error("Invalid arguments. See --help.")
    if extra:
        parser.error("Unexpected arguments. See --help.")
    return arguments

"""Bounded authenticated callback intake acknowledges only durable local acceptance."""

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime
from uuid import UUID

import aiosqlite
from aiohttp import web

from sui_bot.integrations.platega.callbacks import CallbackKind
from sui_bot.integrations.platega.client import authenticate_callback
from sui_bot.integrations.platega.errors import PlategaError
from sui_bot.integrations.platega.wire import MAX_RESPONSE_BYTES
from sui_bot.payments.inbox.repository import CallbackInbox
from sui_bot.payments.reconciliation.service import utc_now
from sui_bot.payments.runtime.settings import CallbackHTTPSettings

LOGGER = logging.getLogger(__name__)


class CallbackHandler:
    def __init__(
        self,
        inbox: CallbackInbox,
        settings: CallbackHTTPSettings,
        wake: Callable[[UUID], None],
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.inbox, self.settings, self.wake, self.clock = inbox, settings, wake, clock
        self.inflight = 0

    def authorized(self, request: web.Request) -> tuple[str, str] | None:
        merchants = request.headers.getall("X-MerchantId", [])
        secrets = request.headers.getall("X-Secret", [])
        if len(merchants) != 1 or len(secrets) != 1:
            return None
        return (
            (merchants[0], secrets[0])
            if authenticate_callback(self.inbox.credentials, merchants[0], secrets[0])
            else None
        )

    async def __call__(self, request: web.Request) -> web.Response:
        headers = self.authorized(request)
        if headers is None:
            return web.Response(status=401)
        if request.content_type != "application/json":
            return web.Response(status=415)
        if request.headers.get("Content-Encoding", "identity").lower() != "identity":
            return web.Response(status=415)
        if self.inflight >= self.settings.max_inflight:
            return web.Response(status=503)
        self.inflight += 1
        try:
            async with asyncio.timeout(self.settings.request_timeout_seconds):
                data = bytearray()
                async for chunk in request.content.iter_chunked(8192):
                    if len(data) + len(chunk) > MAX_RESPONSE_BYTES:
                        return web.Response(status=413)
                    data.extend(chunk)
                accepted = await self.inbox.receive(*headers, data, now=self.clock())
            if accepted.event.notice.kind == CallbackKind.TRANSACTION:
                try:
                    self.wake(accepted.event.notice.subject_id)
                except Exception as error:
                    LOGGER.warning("Payment wake hint retained in SQL (%s)", type(error).__name__)
            return web.Response(status=200)
        except PlategaError as error:
            return web.Response(status=401 if error.code == "callback_unauthorized" else 400)
        except aiosqlite.Error, OSError:
            return web.Response(status=503)
        except Exception as error:
            failure_class = type(error).__name__
        finally:
            self.inflight -= 1
        LOGGER.error("Callback intake failed (%s)", failure_class)
        return web.Response(status=500)


class CallbackServer:
    def __init__(self, handler: CallbackHandler, settings: CallbackHTTPSettings) -> None:
        self.handler, self.settings = handler, settings
        self.runner: web.AppRunner | None = None

    def application(self) -> web.Application:
        app = web.Application(client_max_size=MAX_RESPONSE_BYTES)
        app.router.add_post(self.settings.path, self.handler.__call__)
        return app

    async def start(self) -> None:
        if self.runner is not None:
            raise RuntimeError("The payment callback server is already running")
        runner = web.AppRunner(self.application(), access_log=None, auto_decompress=False)
        try:
            await runner.setup()
            await web.TCPSite(
                runner, host=str(self.settings.bind_host), port=self.settings.port
            ).start()
        except BaseException:
            await runner.cleanup()
            raise
        self.runner = runner

    async def stop(self) -> None:
        if self.runner is not None:
            runner, self.runner = self.runner, None
            await runner.cleanup()

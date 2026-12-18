"""Connect administrative direct texts to existing identity, navigation and delivery services."""

from dataclasses import dataclass

from aiogram import Bot

from sui_bot.config import TelegramSettings
from sui_bot.content.repository import ContentRepository
from sui_bot.direct_messages.delivery import DirectDeliveries
from sui_bot.direct_messages.forms import DirectMessages
from sui_bot.direct_messages.recipients import Recipients
from sui_bot.direct_messages.store import FEATURE, cancel_context
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.storage.database import Database
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.direct_messages.controller import DirectMessageController
from sui_bot.telegram.direct_messages.views import DirectMessageViews
from sui_bot.telegram.direct_messages.worker import DirectMessageWorker
from sui_bot.telegram.form_input import TextFormRuntime
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.users.repository import CustomerRepository


@dataclass(frozen=True)
class DirectMessageFeature:
    controller: DirectMessageController
    worker: DirectMessageWorker


def compose_direct_messages(
    bot: Bot,
    database: Database,
    settings: TelegramSettings,
    publisher: ScreenPublisher,
    locks: ActorLocks,
    inputs: InputCoordinator,
) -> DirectMessageFeature:
    inputs.register(FEATURE, cancel_context)
    recipients = Recipients(CustomerRepository(database))
    delivery = DirectDeliveries(
        bot, database, settings.is_administrator, recipient_allowed=settings.allows_customer
    )
    runtime = TextFormRuntime(
        publisher, SqlCopy(ContentRepository(database)), inputs, locks, settings.is_administrator
    )
    controller = DirectMessageController(
        DirectMessages(inputs, recipients, delivery.queue),
        DirectMessageViews(runtime.copy, recipients, delivery.repository),
        delivery,
        runtime,
    )
    return DirectMessageFeature(controller, DirectMessageWorker(delivery))

"""One private-chat actor boundary for messages, callbacks and input middleware."""

from aiogram.types import CallbackQuery, Message, TelegramObject, User


def private_actor(event: TelegramObject) -> User | None:
    actor: User | None
    if isinstance(event, CallbackQuery):
        actor, message = event.from_user, event.message
    elif isinstance(event, Message):
        actor, message = event.from_user, event
    else:
        return None
    if (
        actor is None
        or actor.is_bot
        or not isinstance(message, Message)
        or message.chat.type != "private"
        or message.chat.id != actor.id
    ):
        return None
    return actor

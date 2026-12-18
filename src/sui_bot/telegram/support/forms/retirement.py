"""Remove obsolete private-note labels before arming public reply controls."""

from datetime import datetime

from aiogram.exceptions import TelegramAPIError, TelegramBadRequest

from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.navigation.repository import retire_context
from sui_bot.support.forms.models import Form
from sui_bot.support.models import TicketRule
from sui_bot.telegram.confirmations import known_message
from sui_bot.telegram.screens import ScreenPublisher


async def clear_keyboard(screens: ScreenPublisher, actor: int, message: int) -> bool:
    try:
        result = await screens.bot.edit_message_reply_markup(chat_id=actor, message_id=message)
    except TelegramBadRequest as exc:
        # A previous attempt may already have removed the keyboard.
        return any(
            text in exc.message for text in ("message is not modified", "message to edit not found")
        )
    except TelegramAPIError, OSError:
        return False
    return known_message(result, actor, expected=message) is not None


async def clear_before_replacement(
    screens: ScreenPublisher, actor: int, form_id: str, message: int
) -> None:
    """Keep the original binding until Telegram confirms removal of a note keyboard."""
    async with screens.navigation.database.connect() as conn:
        targets = await conn.execute_fetchall(
            "SELECT 1 FROM support_forms f JOIN support_form_ui u ON u.form_id=f.id "
            "JOIN navigation_views v ON v.token=u.prompt_token AND v.actor_id=f.actor_id "
            "JOIN navigation_messages m ON m.active_token=v.token AND m.actor_id=v.actor_id "
            "AND m.chat_id=f.actor_id AND m.message_id=v.message_id "
            "WHERE f.id=? AND f.actor_id=? AND f.kind='note' AND v.message_id=? "
            "AND v.requires_admin=1 AND v.closed_at IS NULL "
            "AND json_extract(v.state_json,'$.params.form_id')=f.id "
            "AND json_extract(v.state_json,'$.params.inline')=1",
            (form_id, actor, message),
        )
    if targets and not await clear_keyboard(screens, actor, message):
        raise NavigationUnavailable()


async def retire_notes(screens: ScreenPublisher, form: Form, now: datetime) -> None:
    """The actor lock covers lookup, fixed-message I/O and retirement, including retries."""
    db = screens.navigation.database
    async with db.connect() as conn:
        targets = await conn.execute_fetchall(
            "SELECT v.token,m.message_id FROM support_forms f "
            "JOIN support_form_ui u ON u.form_id=f.id "
            "JOIN navigation_views v ON v.token=u.prompt_token AND v.actor_id=f.actor_id "
            "JOIN navigation_messages m ON m.active_token=v.token AND m.actor_id=v.actor_id "
            "AND m.chat_id=f.actor_id AND m.message_id=v.message_id "
            "WHERE f.actor_id=? AND f.kind='note' AND f.phase IN ('cancelled','saved') "
            "AND v.requires_admin=1 AND v.closed_at IS NULL AND m.message_id<>? "
            "AND json_extract(v.state_json,'$.params.form_id')=f.id "
            "AND json_extract(v.state_json,'$.params.inline')=1 ORDER BY f.created_at DESC",
            (form.actor_id, form.after_message_id),
        )
    for token, message_id in targets:
        if not await clear_keyboard(screens, form.actor_id, message_id):
            raise TicketRule("private_controls")
        async with db.transaction() as conn:
            await retire_context(conn, token, now)

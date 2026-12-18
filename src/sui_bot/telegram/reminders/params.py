"""Owner-bound current-queue filters and presentation positions."""

from pydantic import Field

from sui_bot.reminders.models import Kind
from sui_bot.telegram.form_params import Params

HOME = "admin.reminders"
QUEUE = "admin.reminders.queue"


class QueueParams(Params):
    kind: Kind
    page: int = Field(default=0, strict=True, ge=0)
    text_page: int = Field(default=0, strict=True, ge=0)

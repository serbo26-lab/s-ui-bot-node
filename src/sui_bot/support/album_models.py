"""Private-chat source identity and explicit destination for the first album part."""

from dataclasses import dataclass, field

from sui_bot.identifiers import positive
from sui_bot.support.models import Actor
from sui_bot.support.receipts import telegram_source


@dataclass(frozen=True)
class AlbumSource:
    chat_id: int
    group_id: str = field(repr=False)
    message_id: int

    def __post_init__(self) -> None:
        positive(self.chat_id)
        positive(self.message_id)
        if (
            not self.group_id
            or len(self.group_id) > 256
            or any(ord(char) < 32 or ord(char) == 127 for char in self.group_id)
        ):
            raise ValueError("Invalid Telegram media-group reference")

    def authorize(self, actor: Actor) -> None:
        if self.chat_id != actor.user_id:
            raise ValueError("Support album input requires the actor's private chat")

    @property
    def key(self) -> str:
        return telegram_source(self.chat_id, self.message_id)

    def group_key(self, actor: Actor) -> tuple[int, int, str]:
        self.authorize(actor)
        return actor.user_id, self.chat_id, self.group_id


@dataclass(frozen=True)
class NewTicket:
    subject: str = field(repr=False)
    username: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if not self.subject.strip():
            raise ValueError("A support subject must not be empty")


@dataclass(frozen=True)
class ExistingTicket:
    ticket_id: int

    def __post_init__(self) -> None:
        positive(self.ticket_id)


AlbumTarget = NewTicket | ExistingTicket

"""User grammar and results share the administrator directory search runtime."""

from sui_bot.navigation.models import View
from sui_bot.telegram.admin.search import DirectorySearch
from sui_bot.telegram.form_input import TextFormRuntime
from sui_bot.telegram.users.controller import UserController
from sui_bot.telegram.users.params import DIRECTORY, FEATURE, PREFIX, SEARCH, DirectoryParams
from sui_bot.users.directory import Mode
from sui_bot.users.repository import search_query


class UserSearch(DirectorySearch):
    def __init__(self, browser: UserController, runtime: TextFormRuntime) -> None:
        async def present(origin: View, query: str, message_id: int) -> None:
            await browser.directory(origin, DirectoryParams(mode=Mode.ALL, query=query), message_id)

        super().__init__(
            runtime,
            directory=DIRECTORY,
            feature=FEATURE,
            search=SEARCH,
            prefix=PREFIX,
            parse=search_query,
            present=present,
            restore=browser.restore,
        )

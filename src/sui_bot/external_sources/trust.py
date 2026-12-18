"""Constrain each resolver at the composition boundary, including scheduled checks."""

from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from sui_bot.external_sources.checks import SubscriptionValidator
from sui_bot.external_sources.fetch import FetchProblem, SourceFetchError, fetch
from sui_bot.external_sources.urls import feed_url


class SourceTrust(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    local_downloads: tuple[str, ...] = Field(default=(), repr=False, max_length=64)
    native_feeds: tuple[str, ...] = Field(default=(), repr=False, max_length=64)

    @field_validator("local_downloads", "native_feeds")
    @classmethod
    def validate_feeds(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(feed_url(value) for value in values)

    async def download(self, url: str) -> bytes:
        if urlsplit(feed_url(url)).scheme == "http" and url not in self.local_downloads:
            raise SourceFetchError(FetchProblem.URL)
        return await fetch(url)

    def allows_native(self, url: str) -> bool:
        return feed_url(url) in self.native_feeds

    def validator(self, native: SubscriptionValidator | None) -> SubscriptionValidator:
        async def checked(url: str) -> int:
            if native is None or not self.allows_native(url):
                raise SourceFetchError(FetchProblem.URL)
            return await native(url)

        return checked

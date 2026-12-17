"""SQL source summaries are bounded and never render source URLs or connection keys."""

from sui_bot.content.models import RichText
from sui_bot.external_sources.edit_models import Form
from sui_bot.external_sources.models import Definition, Kind, Source
from sui_bot.telegram.copy import SqlCopy


class SourceText:
    def __init__(self, copy: SqlCopy) -> None:
        self.copy = copy

    async def options(self) -> tuple[tuple[str, str], ...]:
        async with (
            self.copy.content.database.connect() as connection,
            connection.execute(
                "SELECT key,title FROM catalog_offers ORDER BY position,key"
            ) as cursor,
        ):
            return tuple((row["key"], row["title"]) for row in await cursor.fetchall())

    async def assignments(self, value: Definition) -> str:
        labels = []
        if value.assignment.trial:
            labels.append(await self.copy.text("source.assign.trial"))
        known = dict(await self.options())
        for key in value.assignment.offer_keys[:5]:
            labels.append(
                (await self.copy.fill("source.assign.offer", title=known[key][:30])).text
                if key in known
                else (await self.copy.fill("source.assign.unknown", offer_key=key)).text
            )
        if len(value.assignment.offer_keys) > 5:
            labels.append(
                (
                    await self.copy.fill(
                        "source.assign.more", count=str(len(value.assignment.offer_keys) - 5)
                    )
                ).text
            )
        return "; ".join(labels) if labels else await self.copy.text("source.assign.none")

    async def refresh(self, value: Definition) -> str:
        key = "url" if value.kind == Kind.URL else "text"
        if value.delivery == "sub":
            key = "sub"
        return await self.copy.text("source.refresh." + key)

    async def details(self, value: Definition) -> dict[str, str]:
        return {
            "name": value.name,
            "delivery": await self.copy.text("source.delivery." + value.delivery),
            "status": await self.copy.text("source.status." + str(int(value.enabled))),
            "assignments": await self.assignments(value),
            "count": str(len(value.links)),
            "refresh": await self.refresh(value),
        }

    async def checked(self, source: Source) -> str:
        if source.checked_at is None:
            return await self.copy.text("source.check.none")
        key = "source.check." + ("ok" if source.check_ok else "failed")
        return (
            await self.copy.fill(
                key, time=await self.copy.format_time(source.checked_at, "source.time_format")
            )
        ).text

    async def prompt(self, form: Form) -> RichText:
        key = "source.prompt." + form.phase
        if form.phase == "payload":
            key += "." + (form.draft.delivery or "links")
        return await self.copy.content.get(key)

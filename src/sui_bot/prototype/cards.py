"""Small view models shared by widget and ordinary-message presentation."""

from dataclasses import dataclass
from typing import Any

from sui_bot.prototype.copy import Copy


@dataclass(frozen=True)
class Card:
    title: str
    description: str
    rows: tuple[tuple[str, str], ...]
    actions: tuple[tuple[str, str], ...]

    def widget(self, error_text: str) -> dict[str, Any]:
        return {
            "title": self.title,
            "description": self.description,
            "rows": self.rows,
            "actions": [{"label": text, "action": action} for text, action in self.actions],
            "error": error_text,
        }

    def plain(self) -> str:
        return "\n".join(
            [
                self.title,
                "",
                self.description,
                "",
                *(label + ": " + value for label, value in self.rows),
            ]
        )


async def catalog(copy: Copy) -> Card:
    title, description, devices, devices_value, traffic, traffic_value = await copy.values(
        "catalog.title",
        "catalog.description",
        "field.devices",
        "catalog.devices",
        "field.traffic",
        "catalog.traffic",
    )
    month, year = await copy.values("catalog.month", "catalog.year")
    return Card(
        title,
        description,
        ((devices, devices_value), (traffic, traffic_value)),
        ((month, "demo:invoice:month"), (year, "demo:invoice:year")),
    )


async def subscription(copy: Copy) -> Card:
    title, description, expiry, expiry_value, plan, plan_value = await copy.values(
        "subscription.title",
        "subscription.description",
        "field.expiry",
        "subscription.expiry",
        "field.plan",
        "catalog.title",
    )
    links, faq = await copy.values("button.links", "button.instructions")
    return Card(
        title,
        description,
        ((plan, plan_value), (expiry, expiry_value)),
        ((links, "demo:links"), (faq, "demo:faq:subscription")),
    )


async def invoice(copy: Copy, period: str) -> Card:
    title, description, amount_label, amount, status_label, status = await copy.values(
        "invoice.title",
        "invoice.description",
        "field.amount",
        "invoice." + period,
        "field.status",
        "invoice.status",
    )
    back = await copy.text("button.back")
    return Card(
        title,
        description,
        ((amount_label, amount), (status_label, status)),
        ((back, "demo:catalog"),),
    )

"""A scan reuses terminal uncertainty; a later real interaction may start a fresh request."""

from sui_bot.telegram.delivery.models import DeliveryUnavailable, Job
from sui_bot.telegram.menu.receipts.models import Reason


def reuse(job: Job, *, unchanged: bool, reason: Reason) -> bool:
    if job.phase == "inflight":
        if reason == Reason.EXPLICIT:
            raise DeliveryUnavailable()
        return True
    if not unchanged or reason == Reason.EXPLICIT:
        return False
    return reason == Reason.PERIODIC or job.phase not in {"failed", "ambiguous"}

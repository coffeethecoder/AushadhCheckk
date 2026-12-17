"""Point-of-sale bill check (Round 2.1 feedback).

The evaluators asked whether recalled-batch information could be linked to the
pharmacy's billing system, so a recalled product is caught at the counter rather
than after it has been sold. This is that surface.

It is deliberately thin. The verdict comes from `InventoryService.bulk_check`,
the same lookup the CSV bulk check and every scan already use — Invariant I1
says the verdict is one deterministic registry lookup, and the way to keep that
true is to have exactly one implementation of it. Nothing here decides anything;
it reshapes a bill into rows and reshapes the answers back.
"""

from datetime import datetime

from pydantic import Field

from app.schemas.inventory import DRUG_MAX, MAX_QUANTITY, BulkCheckResult
from app.schemas.types import BatchNumberOrBlank
from app.schemas.verification import CamelModel

# A bill is not a stock import. A hundred lines is already an unusually large
# counter transaction, and the lower cap keeps this endpoint from being used as
# an unmetered bulk-lookup channel.
MAX_BILL_LINES = 100


class BillLine(CamelModel):
    """One line item on a bill, as the till would have it."""

    line_number: int = Field(ge=0)
    batch_number: BatchNumberOrBlank
    drug_name: str | None = Field(default=None, max_length=DRUG_MAX)
    quantity: int | None = Field(default=None, ge=0, le=MAX_QUANTITY)


class BillCheckRequest(CamelModel):
    """The lines of one bill, ready to check before the sale completes."""

    lines: list[BillLine] = Field(min_length=1, max_length=MAX_BILL_LINES)
    # The pharmacy's own invoice number, echoed back so the result can be filed
    # against the sale. Never used as a key or looked up — it is their reference,
    # not ours.
    bill_reference: str | None = Field(default=None, max_length=64)


class BillCheckResponse(CamelModel):
    """Per-line verdicts plus the one number the counter actually acts on.

    `recalled_count` exists so the till does not have to interpret three verdict
    states under time pressure: zero means nothing on this bill has a published
    alert, anything else means stop and look.

    There is no "safe" field and no boolean (Invariant I2). `no_alert_on_record`
    lines are counted separately from `not_in_registry` ones precisely because
    they are not the same thing, and neither is a clearance.
    """

    lines: list[BulkCheckResult] = Field(default_factory=list)
    bill_reference: str | None = None

    recalled_count: int = 0
    no_alert_count: int = 0
    not_in_registry_count: int = 0

    checked_at: datetime
    # What the check was made against, so a printed slip can say when the
    # registry was last refreshed rather than implying it is live (I7).
    registry_updated_at: datetime | None = None

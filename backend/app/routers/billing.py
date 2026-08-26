"""Point-of-sale bill check (Round 2.1 feedback).

Catching a recalled batch at the counter, before the sale completes, rather than
tracing it afterwards. The pharmacist's till sends the lines of a bill; this
returns a verdict for each and a count of how many carry a published alert.

**No new verdict logic lives here.** It delegates to
`InventoryService.bulk_check`, the same lookup behind the CSV bulk check and
every scan, because Invariant I1 holds only while there is one implementation of
"is this batch recalled". This router reshapes a bill into rows, and reshapes
the answers back.

Pharmacist-only, guarded server-side (§3.2). A bill reveals what a pharmacy
stocks and sells, which is commercially sensitive, and the check is not free.
"""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_pharmacist
from app.db import get_db
from app.models.user import User
from app.schemas.billing import BillCheckRequest, BillCheckResponse
from app.schemas.inventory import BulkRow
from app.schemas.verification import VerificationVerdict
from app.services.inventory_service import InventoryService

router = APIRouter(prefix="/pharmacy/bill", tags=["billing"])


@router.post(
    "/check",
    response_model=BillCheckResponse,
    summary="Check a bill before the sale",
)
async def check_bill(
    payload: BillCheckRequest,
    _user: Annotated[User, Depends(require_pharmacist)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> BillCheckResponse:
    """Verify every line of a bill against the published alert registry.

    Writes nothing. A bill check is a question, not a transaction — the sale is
    the pharmacy's system to record, and silently taking their invoice into our
    stock table would be both surprising and wrong.
    """
    service = InventoryService(session)

    # `BulkRow` carries a `manufacturer` a till has no reason to know, and an
    # `error` field the CSV parser sets. Neither applies to a bill line, so they
    # are left unset rather than invented.
    rows = [
        BulkRow(
            row_number=line.line_number,
            batch_number=line.batch_number,
            drug_name=line.drug_name,
            quantity=line.quantity,
        )
        for line in payload.lines
    ]

    results = await service.bulk_check(rows)

    return BillCheckResponse(
        lines=results,
        bill_reference=payload.bill_reference,
        recalled_count=sum(r.verdict == VerificationVerdict.RECALLED for r in results),
        no_alert_count=sum(r.verdict == VerificationVerdict.NO_ALERT_ON_RECORD for r in results),
        not_in_registry_count=sum(
            r.verdict == VerificationVerdict.NOT_IN_REGISTRY for r in results
        ),
        checked_at=datetime.now(UTC),
        registry_updated_at=await service.sources.latest_ingested_at(),
    )

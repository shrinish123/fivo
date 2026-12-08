import logging
from datetime import date

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import local_time
from app.core.database import get_session
from app.core.exceptions import AppException, ValidationError
from app.dependencies import get_current_user
from app.models.user import User
from app.services import export_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/exports", tags=["exports"])


@router.get("/transactions.csv")
async def export_transactions_csv(
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    if date_from and date_to and date_to < date_from:
        raise ValidationError("date_to must be on or after date_from")
    body = await export_service.transactions_csv(
        session, user.id, date_from=date_from, date_to=date_to
    )
    filename = f"fivo-transactions-{local_time.local_now(user).date().isoformat()}.csv"
    return Response(
        content=body,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/summary.pdf")
async def export_summary_pdf(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    month = month or local_time.local_now(user).strftime("%Y-%m")
    try:
        body = await export_service.monthly_summary_pdf(
            session, user.id, month=month, currency=user.preferred_currency
        )
    except OSError:
        # WeasyPrint native libs missing — surface a clear 503 rather than
        # 500. The OSError names server paths, so it stays in the log.
        logger.exception("PDF renderer unavailable")
        raise AppException(
            status_code=503,
            code="PDF_RENDERER_UNAVAILABLE",
            message="PDF export isn't available right now. Try the CSV instead.",
        ) from None
    filename = f"fivo-summary-{month}.pdf"
    return Response(
        content=body,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

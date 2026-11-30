"""Dashboard analytics REST endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_active_user
from app.models.user import User
from app.schemas.finance import (
    CashflowPoint,
    CategoryBreakdownItem,
    DashboardSummaryResponse,
)
from app.services import dashboard_service

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/summary", response_model=DashboardSummaryResponse, summary="Get full dashboard summary")
async def get_summary(
    month: str | None = Query(default=None, description="Optional target month (YYYY-MM)"),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> DashboardSummaryResponse:
    return await dashboard_service.get_dashboard_summary(db, current_user.id, period_month=month)


@router.get("/cashflow", response_model=list[CashflowPoint], summary="Get 6-month cashflow history")
async def get_cashflow(
    months: int = Query(default=6, ge=1, le=24),
    month: str | None = Query(default=None, description="Optional anchor month (YYYY-MM)"),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> list[CashflowPoint]:
    return await dashboard_service.get_cashflow_history(
        db,
        current_user.id,
        months=months,
        period_month=month,
    )


@router.get(
    "/categories",
    response_model=list[CategoryBreakdownItem],
    summary="Get spending breakdown by category",
)
async def get_categories(
    month: str | None = Query(default=None, description="Optional target month (YYYY-MM)"),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> list[CategoryBreakdownItem]:
    return await dashboard_service.get_category_breakdown(db, current_user.id, period_month=month)

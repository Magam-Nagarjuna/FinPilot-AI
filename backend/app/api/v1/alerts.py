"""Smart Alerts REST endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_active_user
from app.models.user import User
from app.schemas.intelligence import (
    AlertRead,
    MarkAllAlertsReadResponse,
    UnreadAlertCountResponse,
)
from app.services import alert_service

router = APIRouter(prefix="/alerts", tags=["Smart Alerts"])


@router.get("", response_model=list[AlertRead], summary="List alerts for current user")
async def list_alerts(
    unread_only: bool = Query(default=False),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> list[AlertRead]:
    return await alert_service.list_alerts(db, current_user.id, unread_only=unread_only)


@router.get(
    "/unread-count",
    response_model=UnreadAlertCountResponse,
    summary="Get unread alert count",
)
async def get_unread_count(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> UnreadAlertCountResponse:
    count = await alert_service.get_unread_count(db, current_user.id)
    return UnreadAlertCountResponse(unread_count=count)


@router.patch("/{alert_id}/read", response_model=AlertRead, summary="Mark an alert as read")
async def mark_read(
    alert_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> AlertRead:
    return await alert_service.mark_alert_read(db, current_user.id, alert_id)


@router.post(
    "/read-all",
    response_model=MarkAllAlertsReadResponse,
    summary="Mark all alerts as read",
)
async def mark_all_read(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> MarkAllAlertsReadResponse:
    marked_count = await alert_service.mark_all_alerts_read(db, current_user.id)
    return MarkAllAlertsReadResponse(marked_count=marked_count)

"""Liveness and database readiness health check endpoints."""

import logging

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/health", tags=["Health"])


@router.get(
    "",
    status_code=status.HTTP_200_OK,
    summary="Liveness check",
)
async def liveness_check() -> dict[str, str]:
    """Verify the API process is alive without requiring PostgreSQL."""
    return {
        "status": "alive",
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment": settings.APP_ENV,
    }


@router.get(
    "/ready",
    status_code=status.HTTP_200_OK,
    summary="Database readiness check",
)
async def readiness_check(db: AsyncSession = Depends(get_db)) -> JSONResponse:
    """Verify PostgreSQL connectivity; return HTTP 503 when unavailable."""
    try:
        await db.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError, TimeoutError) as exc:
        logger.error("Readiness check failed: database unavailable (%s)", exc)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "unavailable",
                "service": settings.APP_NAME,
                "database": "disconnected",
                "detail": "Database connection unavailable.",
            },
        )

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "status": "ready",
            "service": settings.APP_NAME,
            "database": "connected",
        },
    )

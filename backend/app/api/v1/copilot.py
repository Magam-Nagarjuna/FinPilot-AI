"""AI Financial Copilot REST endpoints powered by Google Gemini."""

import uuid

from fastapi import APIRouter, Depends, Header, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_active_user, rate_limit_copilot
from app.models.user import User
from app.schemas.intelligence import (
    ChatMessageCreate,
    ChatSessionCreate,
    ChatSessionDetailRead,
    ChatSessionRead,
    ChatSessionUpdate,
    CopilotMessageRead,
    CopilotSendMessageResponse,
)
from app.services import copilot_service
from app.services.gemini_service import GeminiService, get_gemini_service

router = APIRouter(prefix="/copilot", tags=["AI Financial Copilot"])


@router.get(
    "/sessions",
    response_model=list[ChatSessionRead],
    summary="List Copilot chat sessions for the current user",
)
async def list_copilot_sessions(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> list[ChatSessionRead]:
    return await copilot_service.list_sessions(db, current_user.id)


@router.post(
    "/sessions",
    response_model=ChatSessionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new Copilot chat session",
)
async def create_copilot_session(
    payload: ChatSessionCreate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> ChatSessionRead:
    return await copilot_service.create_session(db, current_user.id, payload)


@router.get(
    "/sessions/{session_id}",
    response_model=ChatSessionDetailRead,
    summary="Get a Copilot chat session with persisted message history",
)
async def get_copilot_session(
    session_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> ChatSessionDetailRead:
    return await copilot_service.get_session_detail(db, current_user.id, session_id)


@router.patch(
    "/sessions/{session_id}",
    response_model=ChatSessionRead,
    summary="Rename a Copilot chat session",
)
async def update_copilot_session(
    session_id: uuid.UUID,
    payload: ChatSessionUpdate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> ChatSessionRead:
    return await copilot_service.update_session(db, current_user.id, session_id, payload)


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a Copilot chat session and its messages",
)
async def delete_copilot_session(
    session_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await copilot_service.delete_session(db, current_user.id, session_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/sessions/{session_id}/messages",
    response_model=list[CopilotMessageRead],
    summary="List persisted messages in a Copilot chat session",
)
async def list_copilot_messages(
    session_id: uuid.UUID,
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> list[CopilotMessageRead]:
    return await copilot_service.list_session_messages(
        db,
        current_user.id,
        session_id,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/sessions/{session_id}/messages",
    response_model=CopilotSendMessageResponse,
    summary="Send a financial question to Gemini Copilot and persist the exchange",
)
async def send_copilot_message(
    session_id: uuid.UUID,
    payload: ChatMessageCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(rate_limit_copilot),
    db: AsyncSession = Depends(get_db),
    gemini: GeminiService = Depends(get_gemini_service),
) -> CopilotSendMessageResponse:
    return await copilot_service.send_message(
        db,
        user_id=current_user.id,
        session_id=session_id,
        payload=payload,
        gemini=gemini,
        header_idempotency_key=idempotency_key,
    )

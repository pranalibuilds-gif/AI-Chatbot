from functools import lru_cache
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.core.config import get_settings
from app.core.rate_limit import limiter
from app.core.security import CurrentUser
from app.schemas.chat import MessageCreate
from app.services.chat_service import (
    ChatService,
    ChatThreadNotFoundError,
    IdempotencyConflictError,
)
from app.services.context_service import ContextAssemblyService
from app.services.gemini_service import GeminiService

router = APIRouter(prefix="/threads", tags=["chat"])


@lru_cache(maxsize=1)
def get_chat_service() -> ChatService:
    settings = get_settings()
    gemini_service = GeminiService(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
    )
    context_service = ContextAssemblyService(
        gemini_service,
        max_context_tokens=settings.max_context_tokens,
        recent_messages_to_keep=settings.recent_messages_to_keep,
    )
    return ChatService(gemini_service, context_service)


@router.post("/{thread_id}/messages", response_class=StreamingResponse)
@limiter.limit(get_settings().chat_rate_limit)
async def post_message(
    request: Request,
    thread_id: UUID,
    payload: MessageCreate,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    chat_service: Annotated[ChatService, Depends(get_chat_service)],
) -> StreamingResponse:
    try:
        prepared = await chat_service.prepare(db, current_user.id, thread_id, payload)
    except ChatThreadNotFoundError as error:
        raise HTTPException(status_code=404, detail="Thread not found") from error
    except IdempotencyConflictError as error:
        raise HTTPException(
            status_code=409,
            detail="This idempotency key was already used with different content.",
        ) from error

    return StreamingResponse(
        chat_service.stream(db, prepared),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )

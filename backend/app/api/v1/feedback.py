from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.core.security import CurrentUser
from app.schemas.feedback import FeedbackResponse, FeedbackUpsert
from app.services.feedback_service import (
    FeedbackMessageNotFoundError,
    FeedbackTargetNotAssistantError,
    delete_feedback,
    upsert_feedback,
)

router = APIRouter(prefix="/messages", tags=["feedback"])


@router.put("/{message_id}/feedback", response_model=FeedbackResponse)
async def put_feedback(
    message_id: UUID,
    payload: FeedbackUpsert,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> FeedbackResponse:
    try:
        feedback = await upsert_feedback(db, current_user.id, message_id, payload)
    except FeedbackMessageNotFoundError as error:
        raise HTTPException(status_code=404, detail="Message not found") from error
    except FeedbackTargetNotAssistantError as error:
        raise HTTPException(
            status_code=422,
            detail="Feedback can only be provided for assistant messages.",
        ) from error
    return FeedbackResponse.model_validate(feedback)


@router.delete(
    "/{message_id}/feedback",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def remove_feedback(
    message_id: UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    try:
        await delete_feedback(db, current_user.id, message_id)
    except FeedbackMessageNotFoundError as error:
        raise HTTPException(status_code=404, detail="Feedback not found") from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.message_feedback import MessageFeedback
from app.models.thread import Thread
from app.models.user_preference import UserPreference
from app.schemas.feedback import FeedbackResponse
from app.schemas.thread import (
    MessageRead,
    ThreadCreate,
    ThreadDetailResponse,
    ThreadResponse,
    ThreadUpdate,
)
from app.services.preset_service import get_owned_preset


class ThreadNotFoundError(Exception):
    pass


async def create_thread(db: AsyncSession, user_id: UUID, payload: ThreadCreate) -> Thread:
    if payload.preset_id is not None:
        await get_owned_preset(db, user_id, payload.preset_id)

    category = payload.category
    if category is None:
        preferences = await db.get(UserPreference, user_id)
        category = preferences.default_category if preferences is not None else "casual"

    thread = Thread(
        user_id=user_id,
        title=payload.title,
        category=category,
        preset_id=payload.preset_id,
    )
    db.add(thread)
    await db.commit()
    await db.refresh(thread)
    return thread


async def list_threads(
    db: AsyncSession, user_id: UUID, limit: int = 50, offset: int = 0
) -> list[Thread]:
    statement = (
        select(Thread)
        .where(Thread.user_id == user_id)
        .order_by(
            Thread.updated_at.desc(),
            Thread.created_at.desc(),
            Thread.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    )
    result = await db.scalars(statement)
    return list(result.all())


async def get_thread_detail(
    db: AsyncSession,
    user_id: UUID,
    thread_id: UUID,
) -> ThreadDetailResponse:
    statement = (
        select(Thread)
        .where(Thread.id == thread_id, Thread.user_id == user_id)
        .options(selectinload(Thread.messages))
    )
    result = await db.execute(statement)
    thread = result.scalar_one_or_none()
    if thread is None:
        raise ThreadNotFoundError

    feedback_by_message_id: dict[UUID, MessageFeedback] = {}
    if thread.messages:
        message_ids = [message.id for message in thread.messages]
        feedback_rows = await db.scalars(
            select(MessageFeedback).where(
                MessageFeedback.user_id == user_id,
                MessageFeedback.message_id.in_(message_ids),
            )
        )
        feedback_by_message_id = {feedback.message_id: feedback for feedback in feedback_rows.all()}

    thread_response = ThreadResponse.model_validate(thread)
    messages = [
        MessageRead(
            id=message.id,
            thread_id=message.thread_id,
            role=message.role,
            content=message.content,
            created_at=message.created_at,
            feedback=(
                FeedbackResponse.model_validate(feedback)
                if (feedback := feedback_by_message_id.get(message.id)) is not None
                else None
            ),
        )
        for message in thread.messages
    ]
    return ThreadDetailResponse(**thread_response.model_dump(), messages=messages)


async def update_thread(
    db: AsyncSession,
    user_id: UUID,
    thread_id: UUID,
    payload: ThreadUpdate,
) -> Thread:
    statement = select(Thread).where(
        Thread.id == thread_id,
        Thread.user_id == user_id,
    )
    result = await db.execute(statement)
    thread = result.scalar_one_or_none()
    if thread is None:
        raise ThreadNotFoundError

    if payload.preset_id is not None:
        await get_owned_preset(db, user_id, payload.preset_id)

    for field_name, value in payload.model_dump(exclude_unset=True).items():
        setattr(thread, field_name, value)
    thread.updated_at = func.now()

    await db.commit()
    await db.refresh(thread)
    return thread


async def delete_thread(db: AsyncSession, user_id: UUID, thread_id: UUID) -> None:
    statement = select(Thread).where(
        Thread.id == thread_id,
        Thread.user_id == user_id,
    )
    result = await db.execute(statement)
    thread = result.scalar_one_or_none()
    if thread is None:
        raise ThreadNotFoundError

    await db.delete(thread)
    await db.commit()

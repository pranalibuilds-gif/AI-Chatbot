import uuid
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.message import Message
from app.models.message_feedback import MessageFeedback
from app.models.thread import Thread
from app.schemas.feedback import FeedbackUpsert


class FeedbackMessageNotFoundError(Exception):
    pass


class FeedbackTargetNotAssistantError(Exception):
    pass


async def upsert_feedback(
    db: AsyncSession,
    user_id: UUID,
    message_id: UUID,
    payload: FeedbackUpsert,
) -> MessageFeedback:
    target = await db.scalar(
        select(Message.role)
        .join(Thread, Thread.id == Message.thread_id)
        .where(Message.id == message_id, Thread.user_id == user_id)
    )
    if target is None:
        raise FeedbackMessageNotFoundError
    if target != "assistant":
        raise FeedbackTargetNotAssistantError

    values = {
        "id": uuid.uuid4(),
        "user_id": user_id,
        "message_id": message_id,
        "rating": payload.rating,
        "comment": payload.comment,
    }
    update_values = {
        "rating": payload.rating,
        "comment": payload.comment,
        "updated_at": func.now(),
    }
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        statement = postgresql_insert(MessageFeedback).values(**values)
    elif dialect == "sqlite":
        statement = sqlite_insert(MessageFeedback).values(**values)
    else:
        raise RuntimeError(f"Feedback upsert is unsupported for database dialect {dialect!r}")

    statement = statement.on_conflict_do_update(
        index_elements=[MessageFeedback.user_id, MessageFeedback.message_id],
        set_=update_values,
    ).returning(MessageFeedback)
    result = await db.execute(statement)
    feedback = result.scalar_one()
    await db.commit()
    return feedback


async def delete_feedback(db: AsyncSession, user_id: UUID, message_id: UUID) -> None:
    feedback = await db.scalar(
        select(MessageFeedback)
        .join(Message, Message.id == MessageFeedback.message_id)
        .join(Thread, Thread.id == Message.thread_id)
        .where(
            MessageFeedback.message_id == message_id,
            MessageFeedback.user_id == user_id,
            Message.role == "assistant",
            Thread.user_id == user_id,
        )
    )
    if feedback is None:
        raise FeedbackMessageNotFoundError

    await db.delete(feedback)
    await db.commit()

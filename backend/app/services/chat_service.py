import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.models.message import Message
from app.models.thread import Thread
from app.schemas.chat import MessageCreate
from app.schemas.thread import MessageRead
from app.services.context_service import (
    ContextAssemblyError,
    ContextAssemblyService,
)
from app.services.gemini_service import GeminiServiceProtocol, LLMServiceError


class ChatThreadNotFoundError(Exception):
    pass


class IdempotencyConflictError(Exception):
    pass


@dataclass
class PreparedChat:
    thread: Thread
    user_message: Message
    replay_message: Message | None = None


class ChatService:
    def __init__(
        self,
        gemini_service: GeminiServiceProtocol,
        context_service: ContextAssemblyService,
    ) -> None:
        self.gemini_service = gemini_service
        self.context_service = context_service

    @staticmethod
    def _thread_statement(user_id: UUID, thread_id: UUID):
        return (
            select(Thread)
            .where(
                Thread.id == thread_id,
                Thread.user_id == user_id,
            )
            .options(joinedload(Thread.preset))
        )

    async def _reply_after(self, db: AsyncSession, user_message: Message) -> Message | None:
        return await db.scalar(
            select(Message).where(
                Message.thread_id == user_message.thread_id,
                Message.role == "assistant",
                Message.reply_to_message_id == user_message.id,
            )
        )

    async def _existing_request(
        self,
        db: AsyncSession,
        thread_id: UUID,
        payload: MessageCreate,
    ) -> Message | None:
        if payload.idempotency_key is None:
            return None
        return await db.scalar(
            select(Message).where(
                Message.thread_id == thread_id,
                Message.role == "user",
                Message.idempotency_key == payload.idempotency_key,
            )
        )

    async def prepare(
        self,
        db: AsyncSession,
        user_id: UUID,
        thread_id: UUID,
        payload: MessageCreate,
    ) -> PreparedChat:
        thread = await db.scalar(self._thread_statement(user_id, thread_id))
        if thread is None:
            raise ChatThreadNotFoundError

        existing_user = await self._existing_request(db, thread_id, payload)
        if existing_user is not None:
            if existing_user.content != payload.content:
                raise IdempotencyConflictError
            replay_message = await self._reply_after(db, existing_user)
            await db.commit()
            return PreparedChat(thread, existing_user, replay_message)

        latest_message = await db.scalar(
            select(Message)
            .where(Message.thread_id == thread_id)
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(1)
        )
        first_turn = latest_message is None
        created_at = datetime.now(UTC)
        if latest_message is not None:
            latest_created_at = latest_message.created_at
            if latest_created_at.tzinfo is None:
                latest_created_at = latest_created_at.replace(tzinfo=UTC)
            created_at = max(created_at, latest_created_at + timedelta(microseconds=1))

        user_message = Message(
            id=uuid4(),
            thread_id=thread_id,
            role="user",
            content=payload.content,
            idempotency_key=payload.idempotency_key,
            created_at=created_at,
        )
        if first_turn and thread.title == "New Chat":
            thread.title = self._title_from_prompt(payload.content)
        thread.updated_at = created_at
        db.add(user_message)

        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            if payload.idempotency_key is None:
                raise
            thread = await db.scalar(self._thread_statement(user_id, thread_id))
            existing_user = await self._existing_request(db, thread_id, payload)
            if thread is None or existing_user is None:
                raise
            if existing_user.content != payload.content:
                raise IdempotencyConflictError
            replay_message = await self._reply_after(db, existing_user)
            await db.commit()
            return PreparedChat(thread, existing_user, replay_message)

        return PreparedChat(thread, user_message)

    @staticmethod
    def _title_from_prompt(content: str, max_length: int = 50) -> str:
        normalized = " ".join(content.split())
        if len(normalized) <= max_length:
            return normalized
        candidate = normalized[:max_length]
        if " " in candidate:
            candidate = candidate.rsplit(" ", 1)[0]
        return candidate or normalized[:max_length]

    @staticmethod
    def _frame(data: dict[str, object], event: str | None = None) -> str:
        event_line = f"event: {event}\n" if event else ""
        encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        return f"{event_line}data: {encoded}\n\n"

    @staticmethod
    def _message_data(message: Message) -> dict[str, object]:
        return MessageRead.model_validate(
            {
                "id": message.id,
                "thread_id": message.thread_id,
                "role": message.role,
                "content": message.content,
                "created_at": message.created_at,
            }
        ).model_dump(mode="json")

    @classmethod
    def _error_frame(cls, code: str, message: str) -> str:
        return cls._frame(
            {"type": "error", "code": code, "message": message},
            event="error",
        )

    async def stream(self, db: AsyncSession, prepared: PreparedChat) -> AsyncIterator[str]:
        if prepared.replay_message is not None:
            yield self._frame(
                {"type": "done", "message": self._message_data(prepared.replay_message)}
            )
            return

        yield self._frame(
            {"type": "user_saved", "message": self._message_data(prepared.user_message)}
        )

        try:
            result = await db.scalars(
                select(Message)
                .where(Message.thread_id == prepared.thread.id)
                .order_by(Message.created_at.asc(), Message.id.asc())
            )
            messages = list(result.all())
            await db.commit()
            context = await self.context_service.assemble(prepared.thread, messages)
            await db.commit()
        except LLMServiceError as error:
            await db.rollback()
            yield self._error_frame(error.code, error.message)
            return
        except ContextAssemblyError as error:
            await db.rollback()
            yield self._error_frame("context_error", str(error))
            return
        except SQLAlchemyError:
            await db.rollback()
            yield self._error_frame(
                "persistence_error",
                "The conversation context could not be loaded or saved.",
            )
            return

        chunks: list[str] = []
        try:
            async for chunk in self.gemini_service.stream_reply(
                context.system_instruction,
                context.history,
            ):
                if not chunk:
                    continue
                chunks.append(chunk)
                yield self._frame({"type": "chunk", "content": chunk})
        except LLMServiceError as error:
            await db.rollback()
            yield self._error_frame(error.code, error.message)
            return

        full_response = "".join(chunks)
        if not full_response.strip():
            yield self._error_frame(
                "empty_response",
                "The AI service returned an empty response.",
            )
            return

        user_created_at = prepared.user_message.created_at
        if user_created_at.tzinfo is None:
            user_created_at = user_created_at.replace(tzinfo=UTC)
        completed_at = max(datetime.now(UTC), user_created_at + timedelta(microseconds=1))
        assistant_message = Message(
            id=uuid4(),
            thread_id=prepared.thread.id,
            role="assistant",
            content=full_response,
            reply_to_message_id=prepared.user_message.id,
            created_at=completed_at,
        )
        prepared.thread.updated_at = completed_at
        db.add(assistant_message)
        try:
            await db.commit()
        except SQLAlchemyError:
            await db.rollback()
            yield self._error_frame(
                "persistence_error",
                "The completed response could not be saved.",
            )
            return

        yield self._frame({"type": "done", "message": self._message_data(assistant_message)})

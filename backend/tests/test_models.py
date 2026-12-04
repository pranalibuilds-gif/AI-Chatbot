import uuid

import pytest
import pytest_asyncio
from sqlalchemy import event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.models import Message, MessageFeedback, Thread


@pytest_asyncio.fixture
async def session_factory() -> async_sessionmaker[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def create_message(
    session: AsyncSession,
    thread_id: uuid.UUID,
    *,
    idempotency_key: str | None = None,
) -> Message:
    message = Message(
        thread_id=thread_id,
        role="user",
        content="Hello",
        idempotency_key=idempotency_key,
    )
    session.add(message)
    await session.flush()
    return message


@pytest.mark.asyncio
async def test_thread_deletion_cascades_to_messages_and_feedback(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        thread = Thread(user_id=uuid.uuid4(), title="Cascade test")
        message = Message(role="assistant", content="Hello")
        message.feedback.append(MessageFeedback(user_id=thread.user_id, rating=1))
        thread.messages.append(message)
        session.add(thread)
        await session.commit()
        thread_id = thread.id

    async with session_factory() as session:
        thread = await session.get(Thread, thread_id)
        assert thread is not None
        await session.delete(thread)
        await session.commit()

        assert await session.scalar(select(func.count()).select_from(Message)) == 0
        assert await session.scalar(select(func.count()).select_from(MessageFeedback)) == 0


@pytest.mark.asyncio
async def test_feedback_is_unique_per_user_and_message(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        thread = Thread(user_id=uuid.uuid4())
        session.add(thread)
        await session.flush()
        message = await create_message(session, thread.id)
        user_id = uuid.uuid4()
        session.add_all(
            [
                MessageFeedback(message_id=message.id, user_id=user_id, rating=1),
                MessageFeedback(message_id=message.id, user_id=user_id, rating=-1),
            ]
        )

        with pytest.raises(IntegrityError):
            await session.flush()


@pytest.mark.asyncio
async def test_idempotency_key_is_unique_within_a_thread(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        thread = Thread(user_id=uuid.uuid4())
        session.add(thread)
        await session.flush()
        await create_message(session, thread.id, idempotency_key="request-1")
        session.add(
            Message(
                thread_id=thread.id,
                role="user",
                content="Retry",
                idempotency_key="request-1",
            )
        )

        with pytest.raises(IntegrityError):
            await session.flush()


@pytest.mark.asyncio
async def test_idempotency_key_can_be_reused_in_another_thread(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        first = Thread(user_id=uuid.uuid4())
        second = Thread(user_id=uuid.uuid4())
        session.add_all([first, second])
        await session.flush()

        await create_message(session, first.id, idempotency_key="request-1")
        await create_message(session, second.id, idempotency_key="request-1")
        await session.commit()


@pytest.mark.asyncio
async def test_user_message_can_have_only_one_assistant_reply(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        thread = Thread(user_id=uuid.uuid4())
        session.add(thread)
        await session.flush()
        user_message = await create_message(session, thread.id)
        session.add_all(
            [
                Message(
                    thread_id=thread.id,
                    role="assistant",
                    content="First response",
                    reply_to_message_id=user_message.id,
                ),
                Message(
                    thread_id=thread.id,
                    role="assistant",
                    content="Duplicate response",
                    reply_to_message_id=user_message.id,
                ),
            ]
        )

        with pytest.raises(IntegrityError):
            await session.flush()

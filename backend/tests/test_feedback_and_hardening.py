from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI, Request
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_current_user, get_db
from app.core.config import Settings
from app.core.rate_limit import limiter
from app.core.security import CurrentUser
from app.db.base import Base
from app.main import create_app
from app.models.message import Message
from app.models.message_feedback import MessageFeedback
from app.models.thread import Thread


@pytest_asyncio.fixture
async def session_factory() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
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


@pytest_asyncio.fixture
async def api_app(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[FastAPI]:
    previous_rate_limit_state = limiter.enabled
    limiter.enabled = False
    application = create_app(
        Settings(
            allowed_origins=["http://localhost:3000", "https://chat.example"],
            chat_rate_limit="20/minute",
        )
    )
    application.state.current_user = CurrentUser(id=uuid4(), email=None, role="authenticated")

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    async def override_current_user(request: Request) -> CurrentUser:
        current_user = application.state.current_user
        request.state.current_user_id = current_user.id
        return current_user

    application.dependency_overrides[get_db] = override_get_db
    application.dependency_overrides[get_current_user] = override_current_user
    yield application
    application.dependency_overrides.clear()
    limiter.enabled = previous_rate_limit_state


@pytest_asyncio.fixture
async def client(api_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=api_app),
        base_url="http://test",
    ) as test_client:
        yield test_client


async def seed_thread_messages(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: UUID,
) -> tuple[UUID, UUID, UUID, UUID]:
    async with session_factory() as session:
        thread = Thread(user_id=user_id, title="Feedback test")
        session.add(thread)
        await session.flush()
        user_message = Message(thread_id=thread.id, role="user", content="Question")
        rated_message = Message(thread_id=thread.id, role="assistant", content="Answer")
        unrated_message = Message(thread_id=thread.id, role="assistant", content="Another answer")
        session.add_all([user_message, rated_message, unrated_message])
        await session.commit()
        return thread.id, user_message.id, rated_message.id, unrated_message.id


@pytest.mark.asyncio
async def test_feedback_upserts_deletes_and_hydrates_without_n_plus_one(
    api_app: FastAPI,
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    thread_id, user_message_id, rated_message_id, unrated_message_id = await seed_thread_messages(
        session_factory,
        api_app.state.current_user.id,
    )
    url = f"/api/v1/messages/{rated_message_id}/feedback"

    created = await client.put(url, json={"rating": 1, "comment": "   "})
    updated = await client.put(url, json={"rating": -1, "comment": "  Needs work  "})

    assert created.status_code == 200
    assert created.json()["rating"] == 1
    assert created.json()["comment"] is None
    assert updated.status_code == 200
    assert updated.json()["id"] == created.json()["id"]
    assert updated.json()["rating"] == -1
    assert updated.json()["comment"] == "Needs work"
    async with session_factory() as session:
        assert await session.scalar(select(func.count()).select_from(MessageFeedback)) == 1

    engine = session_factory.kw["bind"]
    select_statements: list[str] = []

    def count_selects(_conn, _cursor, statement, _parameters, _context, _executemany) -> None:
        if statement.lstrip().upper().startswith("SELECT"):
            select_statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", count_selects)
    try:
        history = await client.get(f"/api/v1/threads/{thread_id}")
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", count_selects)

    assert history.status_code == 200
    assert len(select_statements) == 3
    messages = {message["id"]: message for message in history.json()["messages"]}
    assert messages[str(user_message_id)]["feedback"] is None
    assert messages[str(rated_message_id)]["feedback"]["rating"] == -1
    assert messages[str(rated_message_id)]["feedback"]["comment"] == "Needs work"
    assert messages[str(unrated_message_id)]["feedback"] is None

    deleted = await client.delete(url)
    repeated_delete = await client.delete(url)
    assert deleted.status_code == 204
    assert repeated_delete.status_code == 404


@pytest.mark.asyncio
async def test_feedback_rejects_user_messages_and_hides_foreign_messages(
    api_app: FastAPI,
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, user_message_id, _, _ = await seed_thread_messages(
        session_factory,
        api_app.state.current_user.id,
    )
    _, _, foreign_message_id, _ = await seed_thread_messages(session_factory, uuid4())

    user_rating = await client.put(
        f"/api/v1/messages/{user_message_id}/feedback",
        json={"rating": 1},
    )
    foreign_rating = await client.put(
        f"/api/v1/messages/{foreign_message_id}/feedback",
        json={"rating": 1},
    )

    assert user_rating.status_code == 422
    assert foreign_rating.status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        {"rating": 0},
        {"rating": 1, "comment": "x" * 1001},
        {"rating": 1, "user_id": str(uuid4())},
    ],
)
@pytest.mark.asyncio
async def test_invalid_feedback_payload_is_rejected(
    client: httpx.AsyncClient,
    payload: dict[str, object],
) -> None:
    response = await client.put(f"/api/v1/messages/{uuid4()}/feedback", json=payload)

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_chat_rate_limit_is_per_authenticated_user(
    api_app: FastAPI,
    client: httpx.AsyncClient,
) -> None:
    previous_rate_limit_state = limiter.enabled
    limiter.reset()
    limiter.enabled = True
    thread_id = uuid4()
    url = f"/api/v1/threads/{thread_id}/messages"

    try:
        for _ in range(20):
            response = await client.post(url, json={"content": "Hello"})
            assert response.status_code == 404
        limited = await client.post(url, json={"content": "Hello"})
        assert limited.status_code == 429
        assert limited.json() == {"detail": "Rate limit exceeded"}

        api_app.state.current_user = CurrentUser(id=uuid4(), email=None, role="authenticated")
        different_user = await client.post(url, json={"content": "Hello"})
        assert different_user.status_code == 404
    finally:
        limiter.enabled = previous_rate_limit_state


@pytest.mark.asyncio
async def test_cors_preflight_and_security_headers(
    client: httpx.AsyncClient,
) -> None:
    response = await client.options(
        f"/api/v1/messages/{uuid4()}/feedback",
        headers={
            "Origin": "https://chat.example",
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://chat.example"
    assert response.headers["access-control-allow-credentials"] == "true"
    assert "PUT" in response.headers["access-control-allow-methods"]
    assert "authorization" in response.headers["access-control-allow-headers"].lower()
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"


@pytest.mark.asyncio
async def test_request_body_size_limit_returns_413(
    client: httpx.AsyncClient,
) -> None:
    response = await client.post(
        "/api/v1/threads",
        content=b"x" * 65_537,
        headers={
            "Content-Type": "application/json",
            "Origin": "https://chat.example",
        },
    )

    assert response.status_code == 413, response.text
    assert response.json() == {"detail": "Request body too large"}
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["access-control-allow-origin"] == "https://chat.example"


@pytest.mark.asyncio
async def test_request_body_size_limit_catches_chunked_bodies(
    client: httpx.AsyncClient,
) -> None:
    async def oversized_chunks() -> AsyncIterator[bytes]:
        yield b"x" * 32_768
        yield b"x" * 32_769

    response = await client.post(
        "/api/v1/threads",
        content=oversized_chunks(),
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 413, response.text

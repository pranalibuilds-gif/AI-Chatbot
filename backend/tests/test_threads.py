from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_current_user, get_db
from app.api.v1.presets import router as presets_router
from app.api.v1.threads import router as threads_router
from app.core.prompts import SYSTEM_PROMPTS, get_system_prompt
from app.core.security import CurrentUser
from app.db.base import Base
from app.models.message import Message
from app.models.message_feedback import MessageFeedback
from app.models.thread import Thread
from app.models.user_preference import UserPreference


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
    application = FastAPI()
    application.include_router(presets_router, prefix="/api/v1")
    application.include_router(threads_router, prefix="/api/v1")
    application.state.current_user = CurrentUser(id=uuid4(), email=None, role="authenticated")

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    application.dependency_overrides[get_db] = override_get_db
    application.dependency_overrides[get_current_user] = lambda: application.state.current_user
    yield application
    application.dependency_overrides.clear()


@pytest_asyncio.fixture
async def client(api_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=api_app),
        base_url="http://test",
    ) as test_client:
        yield test_client


@pytest.mark.asyncio
async def test_create_thread_uses_explicit_or_preferred_category(
    api_app: FastAPI,
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    user_id = api_app.state.current_user.id
    async with session_factory() as session:
        session.add(UserPreference(user_id=user_id, default_category="professional"))
        await session.commit()

    preferred = await client.post("/api/v1/threads", json={})
    explicit = await client.post(
        "/api/v1/threads",
        json={"title": "Design", "category": "creative"},
    )

    assert preferred.status_code == 201
    assert preferred.json()["title"] == "New Chat"
    assert preferred.json()["category"] == "professional"
    assert explicit.status_code == 201
    assert explicit.json()["category"] == "creative"


@pytest.mark.asyncio
async def test_create_thread_defaults_to_casual_without_preferences(
    client: httpx.AsyncClient,
) -> None:
    response = await client.post("/api/v1/threads", json={})

    assert response.status_code == 201
    assert response.json()["category"] == "casual"


@pytest.mark.asyncio
async def test_preset_crud_normalizes_text_and_is_owner_scoped(
    api_app: FastAPI,
    client: httpx.AsyncClient,
) -> None:
    created = await client.post(
        "/api/v1/presets",
        json={"name": "  Tutor  ", "system_prompt": "  Explain clearly.  "},
    )

    assert created.status_code == 201
    preset = created.json()
    assert preset["name"] == "Tutor"
    assert preset["system_prompt"] == "Explain clearly."
    assert [item["id"] for item in (await client.get("/api/v1/presets")).json()] == [
        preset["id"]
    ]

    updated = await client.patch(
        f"/api/v1/presets/{preset['id']}",
        json={"name": "  Patient tutor "},
    )
    blank = await client.post(
        "/api/v1/presets",
        json={"name": " ", "system_prompt": "Instructions"},
    )
    empty_patch = await client.patch(f"/api/v1/presets/{preset['id']}", json={})

    assert updated.status_code == 200
    assert updated.json()["name"] == "Patient tutor"
    assert blank.status_code == 422
    assert empty_patch.status_code == 422

    api_app.state.current_user = CurrentUser(id=uuid4(), email=None, role="authenticated")
    assert (await client.get("/api/v1/presets")).json() == []
    missing_patch = await client.patch(
        f"/api/v1/presets/{preset['id']}",
        json={"name": "Other"},
    )
    assert (await client.delete(f"/api/v1/presets/{preset['id']}")).status_code == 404
    assert missing_patch.status_code == 404


@pytest.mark.asyncio
async def test_thread_preset_binding_is_owner_scoped_and_nullable(
    api_app: FastAPI,
    client: httpx.AsyncClient,
) -> None:
    created_preset = await client.post(
        "/api/v1/presets",
        json={"name": "Writer", "system_prompt": "Write concisely."},
    )
    preset_id = created_preset.json()["id"]
    thread = await client.post("/api/v1/threads", json={})
    thread_id = thread.json()["id"]

    bound = await client.patch(
        f"/api/v1/threads/{thread_id}",
        json={"preset_id": preset_id},
    )
    unbound = await client.patch(
        f"/api/v1/threads/{thread_id}",
        json={"preset_id": None},
    )
    assert bound.status_code == 200
    assert bound.json()["preset_id"] == preset_id
    assert unbound.status_code == 200
    assert unbound.json()["preset_id"] is None

    api_app.state.current_user = CurrentUser(id=uuid4(), email=None, role="authenticated")
    foreign_create = await client.post("/api/v1/threads", json={"preset_id": preset_id})
    foreign_bind = await client.patch(
        f"/api/v1/threads/{thread_id}",
        json={"preset_id": preset_id},
    )

    assert foreign_create.status_code == 404
    assert foreign_bind.status_code == 404


@pytest.mark.asyncio
async def test_thread_list_is_tenant_scoped_ordered_and_paginated(
    api_app: FastAPI,
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    thread_ids = []
    for title in ("Old", "Middle", "Newest"):
        response = await client.post("/api/v1/threads", json={"title": title})
        thread_ids.append(UUID(response.json()["id"]))
    other_user_id = uuid4()
    async with session_factory() as session:
        for thread_id, year in zip(thread_ids, (2024, 2025, 2026), strict=True):
            thread = await session.get(Thread, thread_id)
            assert thread is not None
            thread.updated_at = datetime(year, 1, 1, tzinfo=UTC)
        session.add(Thread(user_id=other_user_id, title="Other user thread"))
        await session.commit()

    response = await client.get("/api/v1/threads")
    page = await client.get("/api/v1/threads?limit=1&offset=1")

    assert response.status_code == 200
    assert [thread["title"] for thread in response.json()] == ["Newest", "Middle", "Old"]
    assert [thread["title"] for thread in page.json()] == ["Middle"]

    api_app.state.current_user = CurrentUser(
        id=other_user_id, email=None, role="authenticated"
    )
    other_user_response = await client.get("/api/v1/threads")
    assert [thread["title"] for thread in other_user_response.json()] == ["Other user thread"]


@pytest.mark.asyncio
async def test_thread_detail_returns_messages_in_stable_ascending_order(
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    created = await client.post("/api/v1/threads", json={"title": "History"})
    thread_id = UUID(created.json()["id"])
    timestamp = datetime(2026, 1, 1, tzinfo=UTC)
    message_ids = [UUID(int=2), UUID(int=1)]

    async with session_factory() as session:
        session.add_all(
            [
                Message(
                    id=message_id,
                    thread_id=thread_id,
                    role="user",
                    content=str(message_id.int),
                    created_at=timestamp,
                )
                for message_id in message_ids
            ]
        )
        await session.commit()

    response = await client.get(f"/api/v1/threads/{thread_id}")

    assert response.status_code == 200
    assert [message["id"] for message in response.json()["messages"]] == [
        str(UUID(int=1)),
        str(UUID(int=2)),
    ]


@pytest.mark.asyncio
async def test_thread_export_includes_messages_timestamps_and_feedback(
    api_app: FastAPI,
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    created = await client.post("/api/v1/threads", json={"title": "Export me"})
    thread_id = UUID(created.json()["id"])
    timestamp = datetime(2026, 1, 2, 3, 4, tzinfo=UTC)
    assistant_message = Message(
        thread_id=thread_id,
        role="assistant",
        content="An answer",
        created_at=timestamp,
    )
    async with session_factory() as session:
        session.add_all(
            [
                Message(
                    thread_id=thread_id,
                    role="user",
                    content="A question",
                    created_at=timestamp,
                ),
                assistant_message,
            ]
        )
        await session.flush()
        session.add(
            MessageFeedback(
                user_id=api_app.state.current_user.id,
                message_id=assistant_message.id,
                rating=1,
                comment="Helpful",
            )
        )
        await session.commit()

    json_response = await client.get(
        f"/api/v1/threads/{thread_id}/export?format=json"
    )
    markdown_response = await client.get(
        f"/api/v1/threads/{thread_id}/export?format=markdown"
    )
    invalid_format_response = await client.get(
        f"/api/v1/threads/{thread_id}/export?format=xml"
    )

    assert json_response.status_code == 200
    assert json_response.headers["content-type"] == "application/json"
    assert json_response.headers["content-disposition"].endswith(
        f'filename="thread-{thread_id}.json"'
    )
    json_export = json_response.json()
    assert json_export["title"] == "Export me"
    assistant_export = next(
        message for message in json_export["messages"] if message["role"] == "assistant"
    )
    exported_timestamp = assistant_export["created_at"]
    assert datetime.fromisoformat(exported_timestamp).replace(tzinfo=UTC) == timestamp
    assert assistant_export["feedback"]["rating"] == 1
    assert assistant_export["feedback"]["comment"] == "Helpful"

    assert markdown_response.status_code == 200
    assert markdown_response.headers["content-type"] == "text/markdown; charset=utf-8"
    assert f'filename="thread-{thread_id}.md"' in markdown_response.headers["content-disposition"]
    assert "# Export me" in markdown_response.text
    assert f"## Assistant - {exported_timestamp}" in markdown_response.text
    assert "Rating: +1" in markdown_response.text
    assert "Feedback: Helpful" in markdown_response.text
    assert invalid_format_response.status_code == 422


@pytest.mark.asyncio
async def test_get_patch_and_delete_hide_another_users_thread(
    api_app: FastAPI,
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    owner_id = uuid4()
    thread = Thread(user_id=owner_id, title="Private thread")
    async with session_factory() as session:
        session.add(thread)
        await session.commit()
        thread_id = thread.id

    api_app.state.current_user = CurrentUser(id=uuid4(), email=None, role="authenticated")
    read_response = await client.get(f"/api/v1/threads/{thread_id}")
    export_response = await client.get(
        f"/api/v1/threads/{thread_id}/export?format=json"
    )
    missing_response = await client.get(f"/api/v1/threads/{uuid4()}")
    patch_response = await client.patch(
        f"/api/v1/threads/{thread_id}",
        json={"title": "Attempted rename"},
    )
    delete_response = await client.delete(f"/api/v1/threads/{thread_id}")

    assert read_response.status_code == 404
    assert export_response.status_code == 404
    assert missing_response.status_code == 404
    assert patch_response.status_code == 404
    assert delete_response.status_code == 404

    async with session_factory() as session:
        stored = await session.get(Thread, thread_id)
        assert stored is not None
        assert stored.title == "Private thread"


@pytest.mark.asyncio
async def test_patch_updates_title_category_and_rejects_invalid_payloads(
    client: httpx.AsyncClient,
) -> None:
    created = await client.post("/api/v1/threads", json={})
    thread_id = created.json()["id"]

    updated = await client.patch(
        f"/api/v1/threads/{thread_id}",
        json={"title": "  Updated title  ", "category": "professional"},
    )
    empty_patch = await client.patch(f"/api/v1/threads/{thread_id}", json={})
    blank_title = await client.patch(
        f"/api/v1/threads/{thread_id}",
        json={"title": "   "},
    )
    invalid_category = await client.patch(
        f"/api/v1/threads/{thread_id}",
        json={"category": "support"},
    )
    null_category = await client.patch(
        f"/api/v1/threads/{thread_id}",
        json={"category": None},
    )

    assert updated.status_code == 200
    assert updated.json()["title"] == "Updated title"
    assert updated.json()["category"] == "professional"
    assert empty_patch.status_code == 422
    assert blank_title.status_code == 422
    assert invalid_category.status_code == 422
    assert null_category.status_code == 422


@pytest.mark.asyncio
async def test_delete_cascades_to_messages_and_feedback(
    client: httpx.AsyncClient,
    api_app: FastAPI,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    created = await client.post("/api/v1/threads", json={})
    thread_id = UUID(created.json()["id"])
    user_id = api_app.state.current_user.id
    async with session_factory() as session:
        message = Message(thread_id=thread_id, role="assistant", content="Reply")
        message.feedback.append(MessageFeedback(user_id=user_id, rating=1))
        session.add(message)
        await session.commit()

    response = await client.delete(f"/api/v1/threads/{thread_id}")

    assert response.status_code == 204
    async with session_factory() as session:
        assert await session.scalar(select(func.count()).select_from(Thread)) == 0
        assert await session.scalar(select(func.count()).select_from(Message)) == 0
        assert await session.scalar(select(func.count()).select_from(MessageFeedback)) == 0


def test_system_prompts_are_distinct_and_invalid_categories_fail() -> None:
    prompts = [get_system_prompt(category) for category in SYSTEM_PROMPTS]

    assert len(prompts) == 3
    assert all(prompt.strip() for prompt in prompts)
    assert len(set(prompts)) == 3
    with pytest.raises(ValueError, match="Unsupported thread category"):
        get_system_prompt("unknown")

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI, Request
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_current_user, get_db
from app.api.v1.chat import get_chat_service
from app.api.v1.chat import router as chat_router
from app.api.v1.presets import router as presets_router
from app.api.v1.threads import router as threads_router
from app.core.prompts import get_system_prompt
from app.core.rate_limit import limiter
from app.core.security import CurrentUser
from app.db.base import Base
from app.models.message import Message
from app.models.thread import Thread
from app.services.chat_service import ChatService
from app.services.context_service import ContextAssemblyService
from app.services.gemini_service import GeminiService, LLMServiceError


class FakeGeminiService:
    def __init__(self, *, fail_first_stream: bool = False) -> None:
        self.fail_first_stream = fail_first_stream
        self.stream_calls = 0
        self.summary_calls: list[tuple[str | None, list[UUID]]] = []
        self.histories: list[list[dict[str, str]]] = []
        self.system_instructions: list[str] = []

    async def stream_reply(
        self, system_instruction: str, history: list[dict[str, str]]
    ) -> AsyncIterator[str]:
        self.stream_calls += 1
        self.system_instructions.append(system_instruction)
        self.histories.append(history)
        yield "Hello"
        if self.fail_first_stream and self.stream_calls == 1:
            raise LLMServiceError(
                "provider_error",
                "The provider stream failed.",
                502,
            )
        yield " there"

    async def summarize_history(
        self, existing_summary: str | None, messages_to_condense: list[Message]
    ) -> str:
        self.summary_calls.append(
            (existing_summary, [message.id for message in messages_to_condense])
        )
        return f"summary-{len(self.summary_calls)}"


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
    application = FastAPI()
    application.include_router(presets_router, prefix="/api/v1")
    application.include_router(threads_router, prefix="/api/v1")
    application.include_router(chat_router, prefix="/api/v1")
    application.state.current_user = CurrentUser(id=uuid4(), email=None, role="authenticated")
    application.state.limiter = limiter

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    application.dependency_overrides[get_db] = override_get_db

    async def override_current_user(request: Request) -> CurrentUser:
        current_user = application.state.current_user
        request.state.current_user_id = current_user.id
        return current_user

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


def use_fake_gemini(
    api_app: FastAPI,
    fake: FakeGeminiService,
    *,
    max_context_tokens: int = 4000,
    recent_messages_to_keep: int = 6,
) -> ChatService:
    context_service = ContextAssemblyService(
        fake,
        max_context_tokens=max_context_tokens,
        recent_messages_to_keep=recent_messages_to_keep,
    )
    service = ChatService(fake, context_service)
    api_app.dependency_overrides[get_chat_service] = lambda: service
    return service


def parse_sse(body: str) -> list[tuple[str | None, dict[str, object]]]:
    frames: list[tuple[str | None, dict[str, object]]] = []
    for frame in body.strip().split("\n\n"):
        event: str | None = None
        data: list[str] = []
        for line in frame.splitlines():
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                data.append(line[6:])
        if data:
            frames.append((event, json.loads("\n".join(data))))
    return frames


@pytest.mark.asyncio
async def test_happy_path_stream_persists_both_messages_and_sets_sse_headers(
    api_app: FastAPI,
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    fake = FakeGeminiService()
    use_fake_gemini(api_app, fake)
    created = await client.post("/api/v1/threads", json={})
    thread_id = created.json()["id"]

    response = await client.post(
        f"/api/v1/threads/{thread_id}/messages",
        json={"content": "  Tell me something useful  ", "idempotency_key": "turn-1"},
    )
    frames = parse_sse(response.text)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"
    assert [data["type"] for _, data in frames] == [
        "user_saved",
        "chunk",
        "chunk",
        "done",
    ]
    assert [data["content"] for _, data in frames if data["type"] == "chunk"] == [
        "Hello",
        " there",
    ]
    assistant_id = frames[-1][1]["message"]["id"]

    history = await client.get(f"/api/v1/threads/{thread_id}")
    assert [message["role"] for message in history.json()["messages"]] == [
        "user",
        "assistant",
    ]
    assert history.json()["messages"][1]["id"] == assistant_id
    async with session_factory() as session:
        assert await session.scalar(select(func.count()).select_from(Message)) == 2


@pytest.mark.asyncio
async def test_custom_preset_context_falls_back_to_category_after_preset_deletion(
    api_app: FastAPI,
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    fake = FakeGeminiService()
    use_fake_gemini(api_app, fake)
    created_preset = await client.post(
        "/api/v1/presets",
        json={"name": "Concise", "system_prompt": "Answer in one short sentence."},
    )
    preset_id = created_preset.json()["id"]
    created_thread = await client.post(
        "/api/v1/threads",
        json={"category": "professional", "preset_id": preset_id},
    )
    thread_id = created_thread.json()["id"]

    await client.post(
        f"/api/v1/threads/{thread_id}/messages",
        json={"content": "First question", "idempotency_key": "custom-preset-turn"},
    )
    deleted = await client.delete(f"/api/v1/presets/{preset_id}")
    async with session_factory() as session:
        thread = await session.get(Thread, UUID(thread_id))
        assert thread is not None
        assert thread.preset_id is None

    await client.post(
        f"/api/v1/threads/{thread_id}/messages",
        json={"content": "Second question", "idempotency_key": "fallback-turn"},
    )

    assert deleted.status_code == 204
    assert fake.system_instructions[0] == "Answer in one short sentence."
    assert fake.system_instructions[1] == get_system_prompt("professional")


@pytest.mark.asyncio
async def test_first_message_auto_titles_only_threads_still_named_new_chat(
    api_app: FastAPI,
    client: httpx.AsyncClient,
) -> None:
    fake = FakeGeminiService()
    use_fake_gemini(api_app, fake)
    automatic = await client.post("/api/v1/threads", json={})
    manual = await client.post(
        "/api/v1/threads",
        json={"title": "Manually chosen title"},
    )
    prompt = "Write a concise project update for the leadership team about launch readiness."

    await client.post(
        f"/api/v1/threads/{automatic.json()['id']}/messages",
        json={"content": prompt},
    )
    await client.post(
        f"/api/v1/threads/{manual.json()['id']}/messages",
        json={"content": prompt},
    )

    automatic_detail = await client.get(f"/api/v1/threads/{automatic.json()['id']}")
    manual_detail = await client.get(f"/api/v1/threads/{manual.json()['id']}")
    title = automatic_detail.json()["title"]
    assert title.startswith("Write a concise project update")
    assert len(title) <= 50
    assert manual_detail.json()["title"] == "Manually chosen title"


@pytest.mark.asyncio
async def test_failed_stream_does_not_save_partial_assistant_and_retry_reuses_user(
    api_app: FastAPI,
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    fake = FakeGeminiService(fail_first_stream=True)
    use_fake_gemini(api_app, fake)
    created = await client.post("/api/v1/threads", json={})
    thread_id = created.json()["id"]
    request = {
        "content": "Retry this request",
        "idempotency_key": "retry-key",
    }

    failed = await client.post(
        f"/api/v1/threads/{thread_id}/messages",
        json=request,
    )
    failed_frames = parse_sse(failed.text)
    async with session_factory() as session:
        saved_after_failure = list(
            (
                await session.scalars(select(Message).where(Message.thread_id == UUID(thread_id)))
            ).all()
        )
    assert [(event, data["type"]) for event, data in failed_frames] == [
        (None, "user_saved"),
        (None, "chunk"),
        ("error", "error"),
    ]
    assert [message.role for message in saved_after_failure] == ["user"]
    user_message_id = str(saved_after_failure[0].id)

    follow_up = await client.post(
        f"/api/v1/threads/{thread_id}/messages",
        json={"content": "A separate turn", "idempotency_key": "follow-up-key"},
    )
    assert follow_up.status_code == 200
    retried = await client.post(
        f"/api/v1/threads/{thread_id}/messages",
        json=request,
    )
    retry_frames = parse_sse(retried.text)
    replayed = await client.post(
        f"/api/v1/threads/{thread_id}/messages",
        json=request,
    )
    replay_frames = parse_sse(replayed.text)

    assert follow_up.status_code == 200
    assert retry_frames[0][1]["message"]["id"] == user_message_id
    assert retry_frames[-1][1]["type"] == "done"
    assert [data["type"] for _, data in replay_frames] == ["done"]
    assert fake.stream_calls == 3
    async with session_factory() as session:
        messages = list(
            (
                await session.scalars(
                    select(Message)
                    .where(Message.thread_id == UUID(thread_id))
                    .order_by(Message.created_at, Message.id)
                )
            ).all()
        )
    user_messages = [message for message in messages if message.role == "user"]
    assistant_messages = [message for message in messages if message.role == "assistant"]
    assert len(user_messages) == 2
    assert len(assistant_messages) == 2
    assert any(message.reply_to_message_id == user_messages[0].id for message in assistant_messages)


@pytest.mark.asyncio
async def test_reusing_idempotency_key_with_different_content_returns_409(
    api_app: FastAPI,
    client: httpx.AsyncClient,
) -> None:
    use_fake_gemini(api_app, FakeGeminiService())
    created = await client.post("/api/v1/threads", json={})
    thread_id = created.json()["id"]
    first = await client.post(
        f"/api/v1/threads/{thread_id}/messages",
        json={"content": "Original", "idempotency_key": "same-key"},
    )
    conflicting = await client.post(
        f"/api/v1/threads/{thread_id}/messages",
        json={"content": "Different", "idempotency_key": "same-key"},
    )

    assert first.status_code == 200
    assert conflicting.status_code == 409


@pytest.mark.parametrize("content", ["   ", "x" * 8001])
@pytest.mark.asyncio
async def test_invalid_message_content_is_rejected_before_persistence(
    api_app: FastAPI,
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    content: str,
) -> None:
    use_fake_gemini(api_app, FakeGeminiService())
    created = await client.post("/api/v1/threads", json={})

    response = await client.post(
        f"/api/v1/threads/{created.json()['id']}/messages",
        json={"content": content},
    )

    assert response.status_code == 422
    async with session_factory() as session:
        assert await session.scalar(select(func.count()).select_from(Message)) == 0


@pytest.mark.asyncio
async def test_context_summarization_advances_watermark_without_resummarizing_old_turns(
    api_app: FastAPI,
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    fake = FakeGeminiService()
    use_fake_gemini(
        api_app,
        fake,
        max_context_tokens=100,
        recent_messages_to_keep=2,
    )
    thread_response = await client.post(
        "/api/v1/threads",
        json={"title": "Long conversation"},
    )
    thread_id = UUID(thread_response.json()["id"])
    old_message_ids: list[UUID] = []
    timestamp = datetime.now(UTC) - timedelta(days=1)

    async with session_factory() as session:
        for index in range(5):
            message_id = uuid4()
            old_message_ids.append(message_id)
            session.add(
                Message(
                    id=message_id,
                    thread_id=thread_id,
                    role="user" if index % 2 == 0 else "assistant",
                    content=("important context " * 20) if index < 3 else f"recent {index}",
                    created_at=timestamp + timedelta(seconds=index),
                )
            )
        await session.commit()

    first = await client.post(
        f"/api/v1/threads/{thread_id}/messages",
        json={"content": "continue", "idempotency_key": "summary-turn-1"},
    )
    async with session_factory() as session:
        thread = await session.get(Thread, thread_id)
        assert thread is not None
        assert thread.summary == "summary-1"
        watermark = thread.summary_until_message_id
        assert watermark == old_message_ids[3]

    second = await client.post(
        f"/api/v1/threads/{thread_id}/messages",
        json={"content": "next", "idempotency_key": "summary-turn-2"},
    )
    assert first.status_code == 200
    assert second.status_code == 200
    assert len(fake.summary_calls) == 1
    assert fake.summary_calls[0][1] == old_message_ids[:4]
    assert "summary-1" in fake.system_instructions[0]
    assert all(
        "important context" not in item["content"] and item["content"] != "recent 3"
        for item in fake.histories[1]
    )
    assert "summary-1" in fake.system_instructions[1]
    async with session_factory() as session:
        thread = await session.get(Thread, thread_id)
        assert thread is not None
        assert thread.summary_until_message_id == watermark


def test_gemini_history_maps_assistant_role_to_model() -> None:
    history = GeminiService._gemini_history(
        [
            {"role": "user", "content": "Question"},
            {"role": "assistant", "content": "Answer"},
        ]
    )

    assert [content.role for content in history] == ["user", "model"]

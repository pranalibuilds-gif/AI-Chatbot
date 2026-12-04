from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import jwt
import pytest
import pytest_asyncio
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi import FastAPI
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_db
from app.api.v1.preferences import router as preferences_router
from app.core.security import SupabaseJWTVerifier, get_token_verifier
from app.db.base import Base

SUPABASE_URL = "https://example.supabase.co"
SUPABASE_ISSUER = f"{SUPABASE_URL}/auth/v1"


class StaticJWKClient:
    def __init__(self, key: object) -> None:
        self.key = key

    def get_signing_key_from_jwt(self, token: str) -> SimpleNamespace:
        return SimpleNamespace(key=self.key)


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
    application.include_router(preferences_router, prefix="/api/v1")

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    application.dependency_overrides[get_db] = override_get_db
    yield application
    application.dependency_overrides.clear()


def build_verifier(
    *,
    public_key: object | None = None,
    jwt_secret: str | None = None,
) -> SupabaseJWTVerifier:
    jwks_client = StaticJWKClient(public_key) if public_key is not None else None
    return SupabaseJWTVerifier(
        supabase_url=SUPABASE_URL,
        audience="authenticated",
        jwt_secret=jwt_secret,
        jwks_client=jwks_client,
    )


def make_token(
    key: object,
    algorithm: str,
    *,
    user_id: UUID | None = None,
    overrides: dict[str, object] | None = None,
) -> str:
    now = datetime.now(UTC)
    claims: dict[str, object] = {
        "sub": str(user_id or uuid4()),
        "aud": "authenticated",
        "iss": SUPABASE_ISSUER,
        "exp": now + timedelta(minutes=5),
        "email": "user@example.test",
        "role": "authenticated",
    }
    if overrides:
        claims.update(overrides)
    signing_key = key if algorithm != "none" else ""
    return jwt.encode(claims, signing_key, algorithm=algorithm, headers={"kid": "test-key"})


async def send_request(
    api_app: FastAPI,
    verifier: SupabaseJWTVerifier,
    method: str,
    path: str,
    *,
    token: str | None = None,
    body: dict[str, object] | None = None,
) -> httpx.Response:
    api_app.dependency_overrides[get_token_verifier] = lambda: verifier
    headers = {"Authorization": f"Bearer {token}"} if token is not None else {}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=api_app),
        base_url="http://test",
    ) as client:
        return await client.request(method, path, headers=headers, json=body)


@pytest.mark.asyncio
async def test_missing_token_returns_401_with_bearer_challenge(
    api_app: FastAPI,
) -> None:
    response = await send_request(api_app, build_verifier(), "GET", "/api/v1/preferences")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("algorithm", ["RS256", "ES256"])
@pytest.mark.asyncio
async def test_asymmetric_token_authenticates_and_lazily_creates_defaults(
    api_app: FastAPI,
    algorithm: str,
) -> None:
    private_key = (
        rsa.generate_private_key(public_exponent=65537, key_size=2048)
        if algorithm == "RS256"
        else ec.generate_private_key(ec.SECP256R1())
    )
    verifier = build_verifier(public_key=private_key.public_key())
    token = make_token(private_key, algorithm)

    response = await send_request(api_app, verifier, "GET", "/api/v1/preferences", token=token)

    assert response.status_code == 200
    assert response.json()["bot_name"] == "Assistant"
    assert response.json()["theme"] == "system"
    assert response.json()["default_category"] == "casual"


@pytest.mark.parametrize(
    ("algorithm", "token_kind"),
    [
        ("RS256", "expired"),
        ("RS256", "audience"),
        ("RS256", "issuer"),
        ("RS256", "subject"),
        ("RS256", "signature"),
        ("none", "unsupported"),
    ],
)
@pytest.mark.asyncio
async def test_invalid_tokens_return_401(
    api_app: FastAPI,
    algorithm: str,
    token_kind: str,
) -> None:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    verifier = build_verifier(public_key=private_key.public_key())
    overrides: dict[str, object] = {}
    signing_key: object = private_key

    if token_kind == "expired":
        overrides["exp"] = datetime.now(UTC) - timedelta(minutes=1)
    elif token_kind == "audience":
        overrides["aud"] = "wrong-audience"
    elif token_kind == "issuer":
        overrides["iss"] = "https://wrong-project.supabase.co/auth/v1"
    elif token_kind == "subject":
        overrides["sub"] = "not-a-uuid"
    elif token_kind == "signature":
        signing_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    token = make_token(signing_key, algorithm, overrides=overrides)
    response = await send_request(api_app, verifier, "GET", "/api/v1/preferences", token=token)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.asyncio
async def test_hs256_requires_the_configured_legacy_secret(
    api_app: FastAPI,
) -> None:
    secret = "local-test-secret-with-at-least-32-bytes"
    token = make_token(secret, "HS256")
    response = await send_request(
        api_app,
        build_verifier(jwt_secret=secret),
        "GET",
        "/api/v1/preferences",
        token=token,
    )
    rejected = await send_request(
        api_app,
        build_verifier(),
        "GET",
        "/api/v1/preferences",
        token=token,
    )

    assert response.status_code == 200
    assert rejected.status_code == 401


@pytest.mark.asyncio
async def test_preferences_updates_are_isolated_by_authenticated_user(
    api_app: FastAPI,
) -> None:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    verifier = build_verifier(public_key=private_key.public_key())
    user_a = uuid4()
    user_b = uuid4()
    token_a = make_token(private_key, "RS256", user_id=user_a)
    token_b = make_token(private_key, "RS256", user_id=user_b)

    initial = await send_request(api_app, verifier, "GET", "/api/v1/preferences", token=token_a)
    updated = await send_request(
        api_app,
        verifier,
        "PATCH",
        "/api/v1/preferences",
        token=token_a,
        body={"bot_name": "  Atlas  ", "theme": "dark"},
    )
    other_user = await send_request(api_app, verifier, "GET", "/api/v1/preferences", token=token_b)
    reread = await send_request(api_app, verifier, "GET", "/api/v1/preferences", token=token_a)

    assert initial.json()["user_id"] == str(user_a)
    assert updated.json()["bot_name"] == "Atlas"
    assert updated.json()["theme"] == "dark"
    assert other_user.json()["user_id"] == str(user_b)
    assert other_user.json()["bot_name"] == "Assistant"
    assert reread.json()["bot_name"] == "Atlas"


@pytest.mark.parametrize(
    "body",
    [
        {"bot_name": "   "},
        {"theme": "neon"},
        {"default_category": "support"},
        {"bot_name": None},
        {"user_id": str(uuid4())},
    ],
)
@pytest.mark.asyncio
async def test_preference_patch_rejects_invalid_or_untrusted_fields(
    api_app: FastAPI,
    body: dict[str, object],
) -> None:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    verifier = build_verifier(public_key=private_key.public_key())
    token = make_token(private_key, "RS256")

    response = await send_request(
        api_app,
        verifier,
        "PATCH",
        "/api/v1/preferences",
        token=token,
        body=body,
    )

    assert response.status_code == 422

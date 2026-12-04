from collections.abc import AsyncIterator

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings


def create_database_engine(database_url: str) -> AsyncEngine:
    url = make_url(database_url)
    connect_args: dict[str, int] = {}
    if url.drivername == "postgresql+asyncpg" and url.port == 6543:
        connect_args["statement_cache_size"] = 0

    return create_async_engine(database_url, connect_args=connect_args, pool_pre_ping=True)


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


_database_url = get_settings().database_url
engine = create_database_engine(_database_url) if _database_url else None
SessionFactory = create_session_factory(engine) if engine else None


async def get_db() -> AsyncIterator[AsyncSession]:
    if SessionFactory is None:
        raise RuntimeError("DATABASE_URL must be configured before using database endpoints")

    async with SessionFactory() as session:
        yield session

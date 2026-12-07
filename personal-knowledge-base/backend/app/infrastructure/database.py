from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings, get_settings


def mysql_url(settings: Settings) -> str:
    from urllib.parse import quote_plus

    return (
        f"mysql+asyncmy://{quote_plus(settings.mysql_user)}:{quote_plus(settings.mysql_password)}"
        f"@{settings.mysql_host}:{settings.mysql_port}/{settings.mysql_database}?charset=utf8mb4"
    )


@lru_cache
def get_engine():
    settings = get_settings()
    return create_async_engine(
        mysql_url(settings), pool_size=settings.mysql_pool_size, pool_pre_ping=True
    )


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_session():
    async with get_session_factory()() as session:
        yield session


async def dispose_database() -> None:
    if get_engine.cache_info().currsize:
        await get_engine().dispose()
        get_engine.cache_clear()

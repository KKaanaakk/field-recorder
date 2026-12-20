import ssl
from collections.abc import AsyncGenerator

import certifi
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings


class Base(DeclarativeBase):
    pass


settings = get_settings()
connect_args = {}
if settings.database_requires_ssl:
    connect_args["ssl"] = ssl.create_default_context(cafile=certifi.where())

engine = create_async_engine(
    settings.async_database_url,
    pool_pre_ping=True,
    connect_args=connect_args,
)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        yield session


async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(
            text(
                "ALTER TABLE recordings "
                "ADD COLUMN IF NOT EXISTS multipart_upload_id VARCHAR(256)"
            )
        )

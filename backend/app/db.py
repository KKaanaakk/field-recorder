import ssl
from collections.abc import AsyncGenerator
from uuid import uuid4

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
if "neon.tech" in settings.async_database_url or "-pooler." in settings.async_database_url:
    # Neon pooler uses PgBouncer. Unique statement names avoid reused cached plans
    # after a schema change such as widening multipart_upload_id.
    connect_args["statement_cache_size"] = 0
    connect_args["prepared_statement_cache_size"] = 0
    connect_args["prepared_statement_name_func"] = lambda: f"__asyncpg_{uuid4()}__"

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
        current_length = await conn.scalar(
            text(
                "SELECT character_maximum_length "
                "FROM information_schema.columns "
                "WHERE table_name = 'recordings' "
                "AND column_name = 'multipart_upload_id'"
            )
        )
        if current_length is None:
            await conn.execute(
                text(
                    "ALTER TABLE recordings "
                    "ADD COLUMN IF NOT EXISTS multipart_upload_id VARCHAR(1024)"
                )
            )
        elif current_length < 1024:
            await conn.execute(
                text(
                    "ALTER TABLE recordings "
                    "ALTER COLUMN multipart_upload_id TYPE VARCHAR(1024)"
                )
            )

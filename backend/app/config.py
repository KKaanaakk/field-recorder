from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic_settings import BaseSettings, SettingsConfigDict


RESOLUTION_PRESETS = {
    "720p": {"width": 1280, "height": 720, "max_upload_bytes": 80 * 1024 * 1024},
    "1080p": {"width": 1920, "height": 1080, "max_upload_bytes": 120 * 1024 * 1024},
    "4k": {"width": 3840, "height": 2160, "max_upload_bytes": 250 * 1024 * 1024},
}

ALLOWED_FPS = (24, 30, 60)
ALLOWED_CAMERAS = ("user", "environment")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    database_url: str = "postgresql+asyncpg://recorder:recorder@localhost:5432/recorder"
    redis_url: str | None = "redis://localhost:6379/0"
    upstash_redis_rest_url: str | None = None
    upstash_redis_rest_token: str | None = None
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    public_api_url: str = "http://localhost:8000"
    storage_backend: str = "local"
    local_storage_dir: str = "./data/uploads"
    chunk_size_bytes: int = 5 * 1024 * 1024
    max_duration_ms: int = 60_000
    r2_account_id: str | None = None
    r2_access_key_id: str | None = None
    r2_secret_access_key: str | None = None
    r2_bucket: str | None = None
    r2_endpoint: str | None = None
    part_url_ttl_seconds: int = 3600
    playback_url_ttl_seconds: int = 6 * 3600

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def uses_upstash(self) -> bool:
        return bool(self.upstash_redis_rest_url and self.upstash_redis_rest_token)

    @property
    def async_database_url(self) -> str:
        url = self.database_url.strip()
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://") :]
        if url.startswith("postgresql://") and not url.startswith("postgresql+"):
            url = "postgresql+asyncpg://" + url[len("postgresql://") :]
        parts = urlsplit(url)
        netloc = parts.netloc
        # Neon pooler caches prepared plans. After ALTER TYPE, asyncpg raises
        # InvalidCachedStatementError until those pooled connections disappear.
        # This Render service is a single instance, so the direct host is safer.
        if "neon.tech" in netloc and "-pooler." in netloc:
            netloc = netloc.replace("-pooler.", ".", 1)
        query = [
            (key, value)
            for key, value in parse_qsl(parts.query, keep_blank_values=True)
            if key not in {"sslmode", "channel_binding"}
        ]
        return urlunsplit((parts.scheme, netloc, parts.path, urlencode(query), parts.fragment))

    @property
    def database_requires_ssl(self) -> bool:
        lowered = self.database_url.lower()
        return "sslmode=require" in lowered or "neon.tech" in lowered


@lru_cache
def get_settings() -> Settings:
    return Settings()

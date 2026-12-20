from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from app.config import Settings
from app.services.cache import UpstashRestCache
from app.services.storage import LocalStorage, R2Storage


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


class FakeHttpClient:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.sets: dict[str, set[str]] = {}

    async def post(self, url: str, headers: dict, json: list) -> FakeResponse:
        command = json[0]
        if command == "PING":
            return FakeResponse({"result": "PONG"})
        if command == "SET":
            self.store[json[1]] = str(json[2])
            return FakeResponse({"result": "OK"})
        if command == "GET":
            return FakeResponse({"result": self.store.get(json[1])})
        if command == "DEL":
            for key in json[1:]:
                self.store.pop(key, None)
                self.sets.pop(key, None)
            return FakeResponse({"result": len(json) - 1})
        if command == "INCR":
            value = int(self.store.get(json[1], "0")) + 1
            self.store[json[1]] = str(value)
            return FakeResponse({"result": value})
        if command == "EXPIRE":
            return FakeResponse({"result": 1})
        if command == "SADD":
            self.sets.setdefault(json[1], set()).add(str(json[2]))
            return FakeResponse({"result": 1})
        if command == "SMEMBERS":
            return FakeResponse({"result": list(self.sets.get(json[1], set()))})
        if command == "SCAN":
            prefix = json[3].rstrip("*")
            keys = [key for key in list(self.store) + list(self.sets) if key.startswith(prefix)]
            return FakeResponse({"result": ["0", keys]})
        raise AssertionError(f"Unexpected command {command}")


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    def test_database_url_rewrite_for_neon(self) -> None:
        settings = Settings(
            database_url="postgres://user:pass@ep-demo.neon.tech/recorder?sslmode=require&channel_binding=require"
        )
        self.assertEqual(
            settings.async_database_url,
            "postgresql+asyncpg://user:pass@ep-demo.neon.tech/recorder",
        )
        self.assertTrue(settings.database_requires_ssl)

    def test_neon_pooler_url_uses_direct_host(self) -> None:
        settings = Settings(
            database_url=(
                "postgresql://user:pass@ep-demo-pooler.ap-southeast-1.aws.neon.tech/"
                "recorder?sslmode=require&channel_binding=require"
            )
        )
        self.assertEqual(
            settings.async_database_url,
            "postgresql+asyncpg://user:pass@ep-demo.ap-southeast-1.aws.neon.tech/recorder",
        )

    def test_local_storage_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(local_storage_dir=tmp, public_api_url="http://localhost:8000")
            storage = LocalStorage(settings)
            key = storage.object_key("abc", "video/webm")
            storage.save_local_part(key, 1, b"hello ")
            storage.save_local_part(key, 2, b"world")
            parts = storage.list_parts(key)
            self.assertEqual([part["part_number"] for part in parts], [1, 2])
            size = storage.complete_multipart(key, None, parts)
            self.assertEqual(size, 11)
            self.assertEqual(Path(tmp, key).read_bytes(), b"hello world")

    def test_r2_multipart_uses_presigned_urls(self) -> None:
        client = MagicMock()
        client.create_multipart_upload.return_value = {"UploadId": "upload-1"}
        client.generate_presigned_url.side_effect = [
            "https://r2.example/part-1",
            "https://r2.example/play",
        ]
        client.list_parts.return_value = {
            "Parts": [{"PartNumber": 1, "ETag": '"etag-1"', "Size": 5}],
            "IsTruncated": False,
        }
        client.head_object.return_value = {"ContentLength": 5}
        settings = Settings(
            storage_backend="r2",
            r2_account_id="acct",
            r2_access_key_id="key",
            r2_secret_access_key="secret",
            r2_bucket="clips",
        )
        storage = R2Storage(settings, client=client)
        upload_id = storage.start_multipart("recordings/abc.webm", "video/webm")
        url, headers = storage.create_part_upload("recordings/abc.webm", 1, "video/webm", upload_id)
        parts = storage.list_parts("recordings/abc.webm", upload_id)
        size = storage.complete_multipart("recordings/abc.webm", upload_id, parts)
        playback = storage.playback_url("recordings/abc.webm")

        self.assertEqual(upload_id, "upload-1")
        self.assertEqual(url, "https://r2.example/part-1")
        self.assertEqual(headers, {})
        self.assertEqual(size, 5)
        self.assertEqual(playback, "https://r2.example/play")
        client.complete_multipart_upload.assert_called_once()

    async def test_upstash_cache_round_trip(self) -> None:
        cache = UpstashRestCache("https://upstash.example", "token", client=FakeHttpClient())
        await cache.ping()
        await cache.set("dashboard:recordings:page:1:20", "cached", ttl=20)
        self.assertEqual(await cache.get("dashboard:recordings:page:1:20"), "cached")
        self.assertEqual(await cache.incr_with_ttl("ratelimit:init:1", 600), 1)
        await cache.sadd("upload:1:parts", "2", ttl=900)
        await cache.sadd("upload:1:parts", "1", ttl=900)
        self.assertEqual(await cache.smembers("upload:1:parts"), ["1", "2"])
        await cache.delete_prefix("dashboard:recordings:")
        self.assertIsNone(await cache.get("dashboard:recordings:page:1:20"))


if __name__ == "__main__":
    unittest.main()

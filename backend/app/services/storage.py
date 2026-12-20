from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from app.config import Settings, get_settings


class LocalStorage:
    backend = "local"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.local_dir = Path(settings.local_storage_dir)
        if not self.local_dir.is_absolute():
            self.local_dir = (Path(__file__).resolve().parents[2] / self.local_dir).resolve()
        self.local_dir.mkdir(parents=True, exist_ok=True)

    def object_key(self, recording_id: str, mime_type: str) -> str:
        extension = "mp4" if "mp4" in mime_type else "webm"
        return f"recordings/{recording_id}.{extension}"

    def start_multipart(self, key: str, mime_type: str) -> str | None:
        return None

    def create_part_upload(
        self,
        key: str,
        part_number: int,
        mime_type: str,
        upload_id: str | None = None,
    ) -> tuple[str, dict[str, str]]:
        upload_url = (
            f"{self.settings.public_api_url.rstrip('/')}/local-upload/{key}/parts/{part_number}"
        )
        return upload_url, {"Content-Type": mime_type or "application/octet-stream"}

    def list_parts(self, key: str, upload_id: str | None = None) -> list[dict[str, Any]]:
        parts_dir = (self.local_dir / f"{key}.parts").resolve()
        if not parts_dir.exists():
            return []
        parts: list[dict[str, Any]] = []
        for child in sorted(parts_dir.iterdir()):
            if not child.is_file():
                continue
            data = child.read_bytes()
            parts.append(
                {
                    "part_number": int(child.name),
                    "etag": hashlib.md5(data).hexdigest(),
                    "size": len(data),
                }
            )
        return parts

    def complete_multipart(
        self,
        key: str,
        upload_id: str | None,
        parts: list[dict[str, Any]],
    ) -> int:
        part_numbers = [int(part["part_number"]) for part in parts]
        return self.assemble_local(key, part_numbers)

    def abort_multipart(self, key: str, upload_id: str | None = None) -> None:
        self.cleanup_parts(key)

    def playback_url(self, key: str) -> str:
        return f"{self.settings.public_api_url.rstrip('/')}/local-media/{key}"

    def save_local_part(self, key: str, part_number: int, data: bytes) -> str:
        path = self.part_path(key, part_number)
        path.write_bytes(data)
        return hashlib.md5(data).hexdigest()

    def assemble_local(self, key: str, part_numbers: list[int]) -> int:
        destination = self.local_path(key)
        total = 0
        with destination.open("wb") as output:
            for part_number in part_numbers:
                part = self.part_path(key, part_number)
                if not part.exists():
                    raise FileNotFoundError(f"Missing part {part_number}")
                data = part.read_bytes()
                output.write(data)
                total += len(data)
        return total

    def exists(self, key: str) -> bool:
        return self.local_path(key).exists()

    def local_path(self, key: str) -> Path:
        path = (self.local_dir / key).resolve()
        if not str(path).startswith(str(self.local_dir.resolve())):
            raise ValueError("Invalid storage key")
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def part_path(self, key: str, part_number: int) -> Path:
        path = (self.local_dir / f"{key}.parts" / f"{part_number:05d}").resolve()
        if not str(path).startswith(str(self.local_dir.resolve())):
            raise ValueError("Invalid storage key")
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def cleanup_parts(self, key: str) -> None:
        parts_dir = (self.local_dir / f"{key}.parts").resolve()
        if not str(parts_dir).startswith(str(self.local_dir.resolve())):
            raise ValueError("Invalid storage key")
        if parts_dir.exists():
            for child in parts_dir.iterdir():
                child.unlink()
            parts_dir.rmdir()


class R2Storage:
    backend = "r2"

    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        missing = [
            name
            for name, value in {
                "R2_ACCOUNT_ID": settings.r2_account_id,
                "R2_ACCESS_KEY_ID": settings.r2_access_key_id,
                "R2_SECRET_ACCESS_KEY": settings.r2_secret_access_key,
                "R2_BUCKET": settings.r2_bucket,
            }.items()
            if not value
        ]
        if missing:
            raise RuntimeError(f"R2 storage requires {', '.join(missing)}")

        self.settings = settings
        self.bucket = settings.r2_bucket
        if client is not None:
            self.client = client
            return

        import boto3
        from botocore.config import Config

        endpoint = settings.r2_endpoint or (
            f"https://{settings.r2_account_id}.r2.cloudflarestorage.com"
        )
        self.client = boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=settings.r2_access_key_id,
            aws_secret_access_key=settings.r2_secret_access_key,
            region_name="auto",
            config=Config(signature_version="s3v4"),
        )

    def object_key(self, recording_id: str, mime_type: str) -> str:
        extension = "mp4" if "mp4" in mime_type else "webm"
        return f"recordings/{recording_id}.{extension}"

    def start_multipart(self, key: str, mime_type: str) -> str:
        response = self.client.create_multipart_upload(
            Bucket=self.bucket,
            Key=key,
            ContentType=mime_type or "video/webm",
        )
        return str(response["UploadId"])

    def create_part_upload(
        self,
        key: str,
        part_number: int,
        mime_type: str,
        upload_id: str | None = None,
    ) -> tuple[str, dict[str, str]]:
        if not upload_id:
            raise RuntimeError("R2 part upload requires a multipart upload id")
        upload_url = self.client.generate_presigned_url(
            "upload_part",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "UploadId": upload_id,
                "PartNumber": part_number,
            },
            ExpiresIn=self.settings.part_url_ttl_seconds,
            HttpMethod="PUT",
        )
        return upload_url, {}

    def list_parts(self, key: str, upload_id: str | None = None) -> list[dict[str, Any]]:
        if not upload_id:
            raise RuntimeError("R2 list parts requires a multipart upload id")
        parts: list[dict[str, Any]] = []
        marker: int | None = None
        while True:
            kwargs: dict[str, Any] = {
                "Bucket": self.bucket,
                "Key": key,
                "UploadId": upload_id,
            }
            if marker is not None:
                kwargs["PartNumberMarker"] = marker
            response = self.client.list_parts(**kwargs)
            for part in response.get("Parts") or []:
                parts.append(
                    {
                        "part_number": int(part["PartNumber"]),
                        "etag": part["ETag"],
                        "size": int(part["Size"]),
                    }
                )
            if not response.get("IsTruncated"):
                break
            marker = response.get("NextPartNumberMarker")
        return parts

    def complete_multipart(
        self,
        key: str,
        upload_id: str | None,
        parts: list[dict[str, Any]],
    ) -> int:
        if not upload_id:
            raise RuntimeError("R2 complete requires a multipart upload id")
        ordered = sorted(parts, key=lambda part: int(part["part_number"]))
        self.client.complete_multipart_upload(
            Bucket=self.bucket,
            Key=key,
            UploadId=upload_id,
            MultipartUpload={
                "Parts": [
                    {"PartNumber": int(part["part_number"]), "ETag": part["etag"]}
                    for part in ordered
                ]
            },
        )
        head = self.client.head_object(Bucket=self.bucket, Key=key)
        return int(head["ContentLength"])

    def abort_multipart(self, key: str, upload_id: str | None = None) -> None:
        if not upload_id:
            return
        try:
            self.client.abort_multipart_upload(
                Bucket=self.bucket,
                Key=key,
                UploadId=upload_id,
            )
        except Exception as exc:
            code = getattr(exc, "response", {}).get("Error", {}).get("Code")
            if code not in {"NoSuchUpload", "404", "NoSuchKey"}:
                raise

    def playback_url(self, key: str) -> str:
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=self.settings.playback_url_ttl_seconds,
        )

    def save_local_part(self, key: str, part_number: int, data: bytes) -> str:
        raise RuntimeError("Local part receive is disabled for R2 storage")

    def assemble_local(self, key: str, part_numbers: list[int]) -> int:
        raise RuntimeError("Local assemble is disabled for R2 storage")

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except Exception:
            return False

    def local_path(self, key: str) -> Path:
        raise RuntimeError("Local media is disabled for R2 storage")

    def cleanup_parts(self, key: str) -> None:
        return None


def build_storage(settings: Settings | None = None) -> LocalStorage | R2Storage:
    settings = settings or get_settings()
    backend = settings.storage_backend.lower()
    if backend == "r2":
        return R2Storage(settings)
    if backend == "local":
        return LocalStorage(settings)
    raise RuntimeError(f"Unknown storage backend: {settings.storage_backend}")


storage_service = build_storage()

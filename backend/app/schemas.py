from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class SpecProfile(BaseModel):
    resolutions: list[str] = ["720p", "1080p", "4k"]
    default_resolution: str = "1080p"
    fps_options: list[int] = [24, 30, 60]
    default_fps: int = 30
    cameras: list[str] = ["user", "environment"]
    default_camera: str = "user"
    channels: int = 1
    sample_rate: int = 48000
    color: bool = True
    max_duration_ms: int = 60_000
    chunk_size_bytes: int = 5 * 1024 * 1024
    max_upload_bytes_by_resolution: dict[str, int] = {
        "720p": 80 * 1024 * 1024,
        "1080p": 120 * 1024 * 1024,
        "4k": 250 * 1024 * 1024,
    }


class ContributorCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=120)


class ContributorOut(BaseModel):
    id: UUID
    display_name: str
    created_at: datetime

    model_config = {"from_attributes": True}


class RecordingInitRequest(BaseModel):
    contributor_id: UUID
    mime_type: str
    resolution: Literal["720p", "1080p", "4k"] = "1080p"
    fps: Literal[24, 30, 60] = 30
    camera: Literal["user", "environment"] = "user"
    device_type: str | None = None
    user_agent: str | None = None


class RecordingInitResponse(BaseModel):
    recording_id: UUID
    storage_key: str
    chunk_size_bytes: int
    max_upload_bytes: int
    uploaded_parts: list[int] = []
    upload_id: str | None = None


class PartAckOut(BaseModel):
    recording_id: UUID
    part_number: int
    etag: str
    size: int
    status: str = "stored"


class PartUploadResponse(BaseModel):
    recording_id: UUID
    part_number: int
    upload_url: str
    upload_method: str = "PUT"
    headers: dict[str, str]


class UploadStatusOut(BaseModel):
    recording_id: UUID
    status: str
    uploaded_parts: list[int]
    chunk_size_bytes: int
    max_upload_bytes: int


class RecordingCompleteRequest(BaseModel):
    mime_type: str
    byte_size: int
    duration_ms: int
    part_count: int = Field(ge=1)
    actual_width: int | None = None
    actual_height: int | None = None
    actual_fps: int | None = None
    actual_channels: int | None = None
    actual_sample_rate: int | None = None
    device_type: str | None = None
    user_agent: str | None = None


class RecordingOut(BaseModel):
    id: UUID
    contributor_id: UUID
    contributor_name: str
    status: str
    mime_type: str | None
    byte_size: int | None
    duration_ms: int | None
    requested_resolution: str
    requested_width: int
    requested_height: int
    requested_fps: int
    requested_camera: str
    requested_channels: int
    requested_sample_rate: int
    actual_width: int | None
    actual_height: int | None
    actual_fps: int | None
    actual_channels: int | None
    actual_sample_rate: int | None
    device_type: str | None
    user_agent: str | None
    created_at: datetime
    completed_at: datetime | None
    playback_url: str | None = None
    spec_ok: bool = False
    spec_notes: list[str] = []

    model_config = {"from_attributes": True}


class RecordingListOut(BaseModel):
    items: list[RecordingOut]
    page: int
    page_size: int
    total: int

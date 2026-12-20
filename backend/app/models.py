import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Contributor(Base):
    __tablename__ = "contributors"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    display_name: Mapped[str] = mapped_column(String(120), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    recordings: Mapped[list["Recording"]] = relationship(back_populates="contributor")


class Recording(Base):
    __tablename__ = "recordings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    contributor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contributors.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    multipart_upload_id: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    mime_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    byte_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    requested_resolution: Mapped[str] = mapped_column(String(16), default="1080p")
    requested_width: Mapped[int] = mapped_column(Integer, default=1920)
    requested_height: Mapped[int] = mapped_column(Integer, default=1080)
    requested_fps: Mapped[int] = mapped_column(Integer, default=30)
    requested_camera: Mapped[str] = mapped_column(String(20), default="user")
    requested_channels: Mapped[int] = mapped_column(Integer, default=1)
    requested_sample_rate: Mapped[int] = mapped_column(Integer, default=48000)
    max_upload_bytes: Mapped[int] = mapped_column(Integer, default=120 * 1024 * 1024)
    actual_width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actual_height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actual_fps: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actual_channels: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actual_sample_rate: Mapped[int | None] = mapped_column(Integer, nullable=True)
    device_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    contributor: Mapped[Contributor] = relationship(back_populates="recordings")
    parts: Mapped[list["UploadPart"]] = relationship(
        back_populates="recording", cascade="all, delete-orphan"
    )


class UploadPart(Base):
    __tablename__ = "upload_parts"
    __table_args__ = (UniqueConstraint("recording_id", "part_number", name="uq_recording_part"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    recording_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recordings.id"), index=True)
    part_number: Mapped[int] = mapped_column(Integer)
    etag: Mapped[str] = mapped_column(String(128))
    size: Mapped[int] = mapped_column(Integer)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    recording: Mapped[Recording] = relationship(back_populates="parts")

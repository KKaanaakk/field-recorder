import asyncio
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import RESOLUTION_PRESETS, get_settings
from app.db import get_db
from app.models import Contributor, Recording, UploadPart
from app.schemas import (
    ContributorCreate,
    ContributorOut,
    PartAckOut,
    PartUploadResponse,
    RecordingCompleteRequest,
    RecordingInitRequest,
    RecordingInitResponse,
    RecordingListOut,
    RecordingOut,
    SpecProfile,
    UploadStatusOut,
)
from app.services.cache import cache_get_json, cache_kind, cache_set_json, get_cache
from app.services.storage import storage_service

router = APIRouter()
settings = get_settings()


def spec_report(recording: Recording) -> tuple[bool, list[str]]:
    notes: list[str] = []
    if recording.actual_width and recording.actual_width < recording.requested_width:
        notes.append(f"Width {recording.actual_width}px is below {recording.requested_width}px")
    if recording.actual_height and recording.actual_height < recording.requested_height:
        notes.append(f"Height {recording.actual_height}px is below {recording.requested_height}px")
    if recording.actual_fps and abs(recording.actual_fps - recording.requested_fps) > 2:
        notes.append(f"Frame rate {recording.actual_fps} fps, requested {recording.requested_fps} fps")
    if recording.actual_channels and recording.actual_channels != recording.requested_channels:
        notes.append(
            f"Audio captured as {recording.actual_channels} channel(s), requested mono"
        )
    if (
        recording.actual_sample_rate
        and abs(recording.actual_sample_rate - recording.requested_sample_rate) > 100
    ):
        notes.append(
            f"Sample rate {recording.actual_sample_rate} Hz, requested {recording.requested_sample_rate} Hz"
        )
    return (len(notes) == 0 and recording.status == "ready", notes)


def to_recording_out(recording: Recording, include_playback: bool = False) -> RecordingOut:
    spec_ok, notes = spec_report(recording)
    playback_url = None
    if include_playback and recording.storage_key and recording.status == "ready":
        playback_url = storage_service.playback_url(recording.storage_key)
    return RecordingOut(
        id=recording.id,
        contributor_id=recording.contributor_id,
        contributor_name=recording.contributor.display_name,
        status=recording.status,
        mime_type=recording.mime_type,
        byte_size=recording.byte_size,
        duration_ms=recording.duration_ms,
        requested_resolution=recording.requested_resolution,
        requested_width=recording.requested_width,
        requested_height=recording.requested_height,
        requested_fps=recording.requested_fps,
        requested_camera=recording.requested_camera,
        requested_channels=recording.requested_channels,
        requested_sample_rate=recording.requested_sample_rate,
        actual_width=recording.actual_width,
        actual_height=recording.actual_height,
        actual_fps=recording.actual_fps,
        actual_channels=recording.actual_channels,
        actual_sample_rate=recording.actual_sample_rate,
        device_type=recording.device_type,
        user_agent=recording.user_agent,
        created_at=recording.created_at,
        completed_at=recording.completed_at,
        playback_url=playback_url,
        spec_ok=spec_ok,
        spec_notes=notes,
    )


async def persist_part(
    recording: Recording,
    part_number: int,
    etag: str,
    size: int,
    db: AsyncSession,
) -> None:
    existing = await db.scalar(
        select(UploadPart).where(
            UploadPart.recording_id == recording.id,
            UploadPart.part_number == part_number,
        )
    )
    if existing:
        existing.etag = etag
        existing.size = size
    else:
        db.add(
            UploadPart(
                recording_id=recording.id,
                part_number=part_number,
                etag=etag,
                size=size,
            )
        )
    await db.commit()
    cache = await get_cache()
    await cache.sadd(f"upload:{recording.id}:parts", str(part_number), ttl=900)


async def sync_remote_parts(recording: Recording, db: AsyncSession) -> list[dict]:
    if storage_service.backend != "r2" or not recording.storage_key:
        return []
    parts = await asyncio.to_thread(
        storage_service.list_parts,
        recording.storage_key,
        recording.multipart_upload_id,
    )
    for part in parts:
        await persist_part(
            recording,
            int(part["part_number"]),
            str(part["etag"]),
            int(part["size"]),
            db,
        )
    return parts


async def uploaded_part_numbers(recording: Recording, db: AsyncSession) -> list[int]:
    if storage_service.backend == "r2" and recording.status == "pending":
        try:
            parts = await sync_remote_parts(recording, db)
            if parts:
                return sorted(int(part["part_number"]) for part in parts)
        except Exception:
            pass
    cache = await get_cache()
    cached = await cache.smembers(f"upload:{recording.id}:parts")
    if cached:
        return [int(item) for item in cached]
    rows = (
        await db.scalars(
            select(UploadPart.part_number)
            .where(UploadPart.recording_id == recording.id)
            .order_by(UploadPart.part_number)
        )
    ).all()
    return list(rows)


@router.get("/health")
async def health() -> dict[str, str]:
    await get_cache()
    return {
        "status": "ok",
        "storage": storage_service.backend,
        "cache": cache_kind(),
    }


@router.get("/specs", response_model=SpecProfile)
async def specs() -> SpecProfile:
    return SpecProfile(
        max_duration_ms=settings.max_duration_ms,
        chunk_size_bytes=settings.chunk_size_bytes,
    )


@router.post("/contributors", response_model=ContributorOut)
async def create_contributor(
    payload: ContributorCreate, db: AsyncSession = Depends(get_db)
) -> Contributor:
    name = payload.display_name.strip()
    existing = await db.scalar(select(Contributor).where(Contributor.display_name == name))
    if existing:
        return existing
    contributor = Contributor(display_name=name)
    db.add(contributor)
    await db.commit()
    await db.refresh(contributor)
    return contributor


@router.post("/recordings/init", response_model=RecordingInitResponse)
async def init_recording(
    payload: RecordingInitRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> RecordingInitResponse:
    cache = await get_cache()
    ip = request.client.host if request.client else "unknown"
    count = await cache.incr_with_ttl(f"ratelimit:init:{ip}", 600)
    if count > 20:
        raise HTTPException(status_code=429, detail="Too many upload attempts. Try again later.")

    contributor = await db.get(Contributor, payload.contributor_id)
    if not contributor:
        raise HTTPException(status_code=404, detail="Contributor not found")

    preset = RESOLUTION_PRESETS[payload.resolution]
    recording = Recording(
        contributor_id=contributor.id,
        status="pending",
        mime_type=payload.mime_type,
        requested_resolution=payload.resolution,
        requested_width=preset["width"],
        requested_height=preset["height"],
        requested_fps=payload.fps,
        requested_camera=payload.camera,
        max_upload_bytes=preset["max_upload_bytes"],
        device_type=payload.device_type,
        user_agent=payload.user_agent,
    )
    db.add(recording)
    await db.commit()
    await db.refresh(recording)

    key = storage_service.object_key(str(recording.id), payload.mime_type)
    recording.storage_key = key
    try:
        recording.multipart_upload_id = await asyncio.to_thread(
            storage_service.start_multipart, key, payload.mime_type
        )
    except Exception as exc:
        recording.status = "failed"
        await db.commit()
        raise HTTPException(status_code=502, detail="Could not start the upload session") from exc
    await db.commit()

    await cache.set(f"upload:{recording.id}", key, ttl=900)
    return RecordingInitResponse(
        recording_id=recording.id,
        storage_key=key,
        chunk_size_bytes=settings.chunk_size_bytes,
        max_upload_bytes=preset["max_upload_bytes"],
        uploaded_parts=[],
        upload_id=recording.multipart_upload_id,
    )


@router.get("/recordings/{recording_id}/upload", response_model=UploadStatusOut)
async def upload_status(recording_id: UUID, db: AsyncSession = Depends(get_db)) -> UploadStatusOut:
    recording = await db.get(Recording, recording_id)
    if not recording:
        raise HTTPException(status_code=404, detail="Recording not found")
    return UploadStatusOut(
        recording_id=recording.id,
        status=recording.status,
        uploaded_parts=await uploaded_part_numbers(recording, db),
        chunk_size_bytes=settings.chunk_size_bytes,
        max_upload_bytes=recording.max_upload_bytes,
    )


@router.post("/recordings/{recording_id}/parts/{part_number}", response_model=PartUploadResponse)
async def create_part_upload(
    recording_id: UUID,
    part_number: int,
    db: AsyncSession = Depends(get_db),
) -> PartUploadResponse:
    if part_number < 1:
        raise HTTPException(status_code=400, detail="Part number must start at 1")
    recording = await db.get(Recording, recording_id)
    if not recording or not recording.storage_key:
        raise HTTPException(status_code=404, detail="Recording not found")
    if recording.status != "pending":
        raise HTTPException(status_code=400, detail="Recording is not accepting uploads")

    try:
        upload_url, headers = await asyncio.to_thread(
            storage_service.create_part_upload,
            recording.storage_key,
            part_number,
            recording.mime_type or "application/octet-stream",
            recording.multipart_upload_id,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Could not create a part upload URL") from exc
    return PartUploadResponse(
        recording_id=recording.id,
        part_number=part_number,
        upload_url=upload_url,
        headers=headers,
    )


@router.put("/local-upload/{key:path}/parts/{part_number}")
async def local_upload_part(key: str, part_number: int, request: Request, db: AsyncSession = Depends(get_db)) -> dict[str, str | int]:
    if storage_service.backend != "local":
        raise HTTPException(status_code=404, detail="Local upload is disabled")
    if part_number < 1:
        raise HTTPException(status_code=400, detail="Part number must start at 1")

    recording = await db.scalar(select(Recording).where(Recording.storage_key == key))
    if not recording:
        raise HTTPException(status_code=404, detail="Recording not found")
    if recording.status != "pending":
        raise HTTPException(status_code=400, detail="Recording is not accepting uploads")

    body = await request.body()
    if not body:
        raise HTTPException(status_code=400, detail="Empty part")
    if len(body) > settings.chunk_size_bytes:
        raise HTTPException(status_code=413, detail="Part is larger than the chunk size")

    etag = storage_service.save_local_part(key, part_number, body)
    existing = await db.scalar(
        select(UploadPart).where(
            UploadPart.recording_id == recording.id,
            UploadPart.part_number == part_number,
        )
    )
    if existing:
        existing.etag = etag
        existing.size = len(body)
    else:
        db.add(
            UploadPart(
                recording_id=recording.id,
                part_number=part_number,
                etag=etag,
                size=len(body),
            )
        )
    await db.commit()

    cache = await get_cache()
    await cache.sadd(f"upload:{recording.id}:parts", str(part_number), ttl=900)
    return {"status": "stored", "part_number": part_number, "size": len(body), "etag": etag}


@router.post("/recordings/{recording_id}/parts/{part_number}/ack", response_model=PartAckOut)
async def ack_part(
    recording_id: UUID,
    part_number: int,
    db: AsyncSession = Depends(get_db),
) -> PartAckOut:
    if part_number < 1:
        raise HTTPException(status_code=400, detail="Part number must start at 1")
    recording = await db.get(Recording, recording_id)
    if not recording or not recording.storage_key:
        raise HTTPException(status_code=404, detail="Recording not found")
    if recording.status != "pending":
        raise HTTPException(status_code=400, detail="Recording is not accepting uploads")

    matched: dict | None = None
    for _ in range(4):
        if storage_service.backend == "r2":
            parts = await asyncio.to_thread(
                storage_service.list_parts,
                recording.storage_key,
                recording.multipart_upload_id,
            )
        else:
            parts = storage_service.list_parts(recording.storage_key)
        matched = next((part for part in parts if int(part["part_number"]) == part_number), None)
        if matched:
            break
        await asyncio.sleep(0.25)
    if not matched:
        raise HTTPException(status_code=409, detail="Chunk has not arrived yet")
    if int(matched["size"]) > settings.chunk_size_bytes:
        raise HTTPException(status_code=413, detail="Part is larger than the chunk size")

    await persist_part(
        recording,
        part_number,
        str(matched["etag"]),
        int(matched["size"]),
        db,
    )
    return PartAckOut(
        recording_id=recording.id,
        part_number=part_number,
        etag=str(matched["etag"]),
        size=int(matched["size"]),
    )


@router.get("/local-media/{key:path}")
async def local_media(key: str) -> Response:
    if storage_service.backend != "local":
        raise HTTPException(status_code=404, detail="Local media is disabled")
    path = storage_service.local_path(key)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Recording file not found")
    media_type = "video/mp4" if path.suffix == ".mp4" else "video/webm"
    return Response(content=path.read_bytes(), media_type=media_type)


@router.post("/recordings/{recording_id}/complete", response_model=RecordingOut)
async def complete_recording(
    recording_id: UUID,
    payload: RecordingCompleteRequest,
    db: AsyncSession = Depends(get_db),
) -> RecordingOut:
    recording = await db.scalar(
        select(Recording)
        .options(selectinload(Recording.contributor), selectinload(Recording.parts))
        .where(Recording.id == recording_id)
    )
    if not recording:
        raise HTTPException(status_code=404, detail="Recording not found")
    if payload.byte_size > recording.max_upload_bytes:
        raise HTTPException(status_code=413, detail="File is larger than the limit for this resolution")
    if payload.duration_ms > settings.max_duration_ms + 1500:
        raise HTTPException(status_code=400, detail="Recording is longer than 60 seconds")
    if not recording.storage_key:
        raise HTTPException(status_code=400, detail="Recording has no storage key")

    expected = list(range(1, payload.part_count + 1))
    if storage_service.backend == "r2":
        remote_parts = await sync_remote_parts(recording, db)
        uploaded = sorted(int(part["part_number"]) for part in remote_parts)
        if uploaded != expected:
            raise HTTPException(status_code=400, detail="Upload every chunk before completing")
        if any(int(part["size"]) > settings.chunk_size_bytes for part in remote_parts):
            raise HTTPException(status_code=413, detail="Part is larger than the chunk size")
        assembled_size = await asyncio.to_thread(
            storage_service.complete_multipart,
            recording.storage_key,
            recording.multipart_upload_id,
            remote_parts,
        )
    else:
        uploaded = sorted(part.part_number for part in recording.parts)
        if uploaded != expected:
            raise HTTPException(status_code=400, detail="Upload every chunk before completing")
        assembled_size = storage_service.assemble_local(recording.storage_key, expected)
    if assembled_size != payload.byte_size:
        raise HTTPException(status_code=400, detail="Assembled file size does not match the recording")

    recording.status = "ready"
    recording.mime_type = payload.mime_type
    recording.byte_size = assembled_size
    recording.duration_ms = payload.duration_ms
    recording.actual_width = payload.actual_width
    recording.actual_height = payload.actual_height
    recording.actual_fps = payload.actual_fps
    recording.actual_channels = payload.actual_channels
    recording.actual_sample_rate = payload.actual_sample_rate
    recording.device_type = payload.device_type or recording.device_type
    recording.user_agent = payload.user_agent or recording.user_agent
    recording.completed_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(recording)

    if storage_service.backend == "local":
        storage_service.cleanup_parts(recording.storage_key)
    cache = await get_cache()
    await cache.delete_prefix("dashboard:recordings:")
    await cache.delete(f"upload:{recording.id}")
    await cache.delete(f"upload:{recording.id}:parts")
    return to_recording_out(recording, include_playback=True)


@router.post("/recordings/{recording_id}/fail", response_model=RecordingOut)
async def fail_recording(recording_id: UUID, db: AsyncSession = Depends(get_db)) -> RecordingOut:
    recording = await db.scalar(
        select(Recording)
        .options(selectinload(Recording.contributor))
        .where(Recording.id == recording_id)
    )
    if not recording:
        raise HTTPException(status_code=404, detail="Recording not found")
    recording.status = "failed"
    await db.commit()
    await db.refresh(recording)
    if recording.storage_key:
        try:
            await asyncio.to_thread(
                storage_service.abort_multipart,
                recording.storage_key,
                recording.multipart_upload_id,
            )
        except Exception:
            pass
    cache = await get_cache()
    await cache.delete_prefix("dashboard:recordings:")
    return to_recording_out(recording)


@router.get("/recordings", response_model=RecordingListOut)
async def list_recordings(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
) -> RecordingListOut:
    cache_key = f"dashboard:recordings:page:{page}:{page_size}"
    cached = await cache_get_json(cache_key)
    if cached:
        items = []
        for item in cached["items"]:
            recording = await db.scalar(
                select(Recording)
                .options(selectinload(Recording.contributor))
                .where(Recording.id == item["id"])
            )
            if recording:
                items.append(to_recording_out(recording, include_playback=True))
        return RecordingListOut(
            items=items, page=page, page_size=page_size, total=cached["total"]
        )

    total = await db.scalar(select(func.count()).select_from(Recording)) or 0
    rows = (
        await db.scalars(
            select(Recording)
            .options(selectinload(Recording.contributor))
            .order_by(Recording.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    items = [to_recording_out(row, include_playback=True) for row in rows]
    payload = RecordingListOut(items=items, page=page, page_size=page_size, total=total)
    await cache_set_json(
        cache_key,
        {"items": [{"id": str(item.id)} for item in items], "total": total},
        ttl=20,
    )
    return payload


@router.get("/recordings/{recording_id}", response_model=RecordingOut)
async def get_recording(
    recording_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> RecordingOut:
    recording = await db.scalar(
        select(Recording)
        .options(selectinload(Recording.contributor))
        .where(Recording.id == recording_id)
    )
    if not recording:
        raise HTTPException(status_code=404, detail="Recording not found")
    return to_recording_out(recording, include_playback=True)

"""Media presigned upload, confirmation, EXIF stripping, and cleanup endpoints."""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.db import new_uuid7
from app.models import ListingMedia, User
from app.modules.auth.dependencies import AppSettings, DbSession, require_roles
from app.modules.auth.service import write_audit_log
from app.modules.media.processor import (
    ALLOWED_IMAGE_MIMES,
    ALLOWED_VOICE_MIMES,
    MAX_IMAGE_BYTES,
    MAX_VOICE_BYTES,
    MediaValidationError,
    process_uploaded_image,
    validate_voice_clip,
)
from app.modules.media.storage import S3Storage

router = APIRouter(prefix="/api/v1/media", tags=["media"])

SellerOrAdmin = Annotated[User, Depends(require_roles("seller", "admin"))]


def get_storage(request: Request, settings: AppSettings) -> S3Storage:
    """Return shared S3Storage instance or instantiate from settings."""
    storage: S3Storage | None = getattr(request.app.state, "s3_storage", None)
    if storage is None:
        storage = S3Storage(settings)
        request.app.state.s3_storage = storage
    return storage


StorageDep = Annotated[S3Storage, Depends(get_storage)]


class PresignUploadRequest(BaseModel):
    """Request payload for obtaining a presigned direct S3/MinIO PUT URL."""

    media_type: Literal["image", "voice"]
    content_type: str = Field(max_length=100)
    byte_size: int = Field(gt=0)


class PresignUploadResponse(BaseModel):
    """Presigned upload details returned to the browser."""

    media_id: UUID
    object_key: str
    upload_url: str
    expires_in_seconds: int


class MediaOut(BaseModel):
    """Confirmed or pending media record with URLs."""

    id: UUID
    listing_id: UUID | None
    media_type: str
    object_key: str
    mime_type: str
    byte_size: int
    width: int | None
    height: int | None
    blurhash: str | None
    variants: dict[str, Any]
    status: str
    url: str
    variant_urls: dict[str, str]
    expires_at: datetime | None


async def _serialize_media(media: ListingMedia, storage: S3Storage) -> MediaOut:
    url = await storage.generate_presigned_get(object_key=media.object_key)
    variant_urls: dict[str, str] = {}
    for name, key in media.variants.items():
        if isinstance(key, str):
            variant_urls[name] = await storage.generate_presigned_get(object_key=key)
    return MediaOut(
        id=media.id,
        listing_id=media.listing_id,
        media_type=media.media_type,
        object_key=media.object_key,
        mime_type=media.mime_type,
        byte_size=media.byte_size,
        width=media.width,
        height=media.height,
        blurhash=media.blurhash,
        variants=media.variants,
        status=media.status,
        url=url,
        variant_urls=variant_urls,
        expires_at=media.expires_at,
    )


@router.post("/presign", response_model=PresignUploadResponse, status_code=status.HTTP_201_CREATED)
async def presign_upload(
    payload: PresignUploadRequest,
    current_user: SellerOrAdmin,
    db: DbSession,
    storage: StorageDep,
    settings: AppSettings,
) -> PresignUploadResponse:
    """Issue a short-lived presigned PUT URL for direct media upload."""
    normalized_ct = payload.content_type.strip().lower()
    if payload.media_type == "image":
        if normalized_ct not in ALLOWED_IMAGE_MIMES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Unsupported image MIME type",
            )
        if payload.byte_size > MAX_IMAGE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Image exceeds 10 MB limit",
            )
        ext = normalized_ct.split("/", 1)[1]
    else:
        if normalized_ct not in ALLOWED_VOICE_MIMES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Unsupported audio MIME type",
            )
        if payload.byte_size > MAX_VOICE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Voice clip exceeds 15 MB limit",
            )
        ext = "webm" if "webm" in normalized_ct else "ogg"

    media_id = new_uuid7()
    object_key = f"uploads/{current_user.id}/{payload.media_type}/{media_id}.{ext}"

    await storage.ensure_bucket()
    expires_in = 900
    upload_url = await storage.generate_presigned_put(
        object_key=object_key,
        content_type=normalized_ct,
        expires_in=expires_in,
    )

    expires_at = (
        datetime.now(UTC) + timedelta(days=settings.voice_clip_retention_days)
        if payload.media_type == "voice"
        else None
    )
    media = ListingMedia(
        id=media_id,
        uploader_id=current_user.id,
        media_type=payload.media_type,
        object_key=object_key,
        mime_type=normalized_ct,
        byte_size=payload.byte_size,
        status="pending",
        expires_at=expires_at,
    )
    db.add(media)
    await db.commit()
    return PresignUploadResponse(
        media_id=media_id,
        object_key=object_key,
        upload_url=upload_url,
        expires_in_seconds=expires_in,
    )


@router.post("/{media_id}/confirm", response_model=MediaOut)
async def confirm_upload(
    media_id: UUID,
    current_user: SellerOrAdmin,
    db: DbSession,
    storage: StorageDep,
    settings: AppSettings,
) -> MediaOut:
    """Validate uploaded object magic bytes/dimensions, strip EXIF, and build variants."""
    media = await db.scalar(
        select(ListingMedia).where(
            ListingMedia.id == media_id,
            ListingMedia.deleted_at.is_(None),
        )
    )
    if media is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    if media.uploader_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not media owner")

    try:
        raw_bytes = await storage.get_object_bytes(media.object_key)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded object not found in storage",
        ) from exc

    try:
        if media.media_type == "image":
            processed = process_uploaded_image(raw_bytes)
            clean_key = f"processed/{media.uploader_id}/{media.id}/clean.webp"
            await storage.put_object_bytes(
                clean_key, processed.sanitized_bytes, processed.sanitized_mime
            )
            variant_map: dict[str, str] = {}
            for variant_name, (variant_bytes, variant_mime) in processed.variants.items():
                variant_key = f"processed/{media.uploader_id}/{media.id}/{variant_name}"
                await storage.put_object_bytes(variant_key, variant_bytes, variant_mime)
                variant_map[variant_name] = variant_key

            # Remove unstripped raw upload after clean EXIF-free storage
            await storage.delete_object(media.object_key)
            media.object_key = clean_key
            media.mime_type = processed.sanitized_mime
            media.byte_size = len(processed.sanitized_bytes)
            media.width = processed.width
            media.height = processed.height
            media.blurhash = processed.blurhash_str
            media.variants = variant_map
            media.status = "ready"
        else:
            detected_mime = validate_voice_clip(raw_bytes, media.mime_type)
            media.mime_type = detected_mime
            media.byte_size = len(raw_bytes)
            media.expires_at = datetime.now(UTC) + timedelta(
                days=settings.voice_clip_retention_days
            )
            media.status = "ready"
    except MediaValidationError as exc:
        media.status = "failed"
        await storage.delete_object(media.object_key)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    await write_audit_log(
        db,
        actor_id=current_user.id,
        action="media.confirmed",
        resource_type="listing_media",
        resource_id=str(media.id),
    )
    await db.commit()
    await db.refresh(media)
    return await _serialize_media(media, storage)


@router.get("/{media_id}", response_model=MediaOut)
async def get_media(
    media_id: UUID,
    db: DbSession,
    storage: StorageDep,
) -> MediaOut:
    """Retrieve media metadata and presigned read URLs."""
    media = await db.scalar(
        select(ListingMedia).where(
            ListingMedia.id == media_id,
            ListingMedia.deleted_at.is_(None),
        )
    )
    if media is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    return await _serialize_media(media, storage)


@router.delete("/{media_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_media(
    media_id: UUID,
    current_user: SellerOrAdmin,
    db: DbSession,
    storage: StorageDep,
) -> None:
    """Soft-delete media record and purge objects from S3 storage."""
    media = await db.scalar(
        select(ListingMedia).where(
            ListingMedia.id == media_id,
            ListingMedia.deleted_at.is_(None),
        )
    )
    if media is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    if media.uploader_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not media owner")

    await storage.delete_object(media.object_key)
    for key in media.variants.values():
        if isinstance(key, str):
            await storage.delete_object(key)

    media.deleted_at = datetime.now(UTC)
    await db.commit()

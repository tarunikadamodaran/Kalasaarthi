"""Tests for S3 presigned uploads, magic bytes, EXIF stripping, variants, and voice."""

from io import BytesIO

import httpx
import pytest
from app.core.config import Settings
from app.core.db import new_uuid7
from app.core.security import create_access_token
from app.models import User
from app.modules.media.processor import detect_magic_mime
from app.modules.media.storage import S3Storage
from httpx import AsyncClient
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession


def _make_jpeg_with_exif(width: int = 800, height: int = 600) -> bytes:
    img = Image.new("RGB", (width, height), (180, 90, 40))
    exif = img.getexif()
    exif[0x013B] = "Secret Artisan GPS Location"
    buf = BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


@pytest.mark.asyncio
async def test_image_presign_confirm_strips_exif_and_builds_variants(
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    seller = User(
        id=new_uuid7(),
        role="seller",
        phone="+919811111111",
        full_name="Media Artisan",
    )
    db_session.add(seller)
    await db_session.commit()

    token = create_access_token(user_id=seller.id, role="seller", settings=test_settings)
    hdrs = {"Authorization": f"Bearer {token}"}

    raw_jpeg = _make_jpeg_with_exif(800, 600)
    assert b"Secret Artisan GPS Location" in raw_jpeg

    presign = await client.post(
        "/api/v1/media/presign",
        json={"media_type": "image", "content_type": "image/jpeg", "byte_size": len(raw_jpeg)},
        headers=hdrs,
    )
    assert presign.status_code == 201
    p_data = presign.json()

    async with httpx.AsyncClient() as s3_http:
        put_resp = await s3_http.put(
            p_data["upload_url"],
            content=raw_jpeg,
            headers={"Content-Type": "image/jpeg"},
        )
        assert put_resp.status_code in (200, 204)

    confirm = await client.post(f"/api/v1/media/{p_data['media_id']}/confirm", headers=hdrs)
    assert confirm.status_code == 200
    m_data = confirm.json()
    assert m_data["status"] == "ready"
    assert m_data["width"] == 800
    assert m_data["height"] == 600
    assert m_data["blurhash"] is not None
    assert "320w.webp" in m_data["variants"]
    assert "640w.webp" in m_data["variants"]
    assert "320w.avif" in m_data["variants"]

    # Confirm EXIF bytes are gone in stored clean object
    storage = S3Storage(test_settings)
    stored = await storage.get_object_bytes(m_data["object_key"])
    assert b"Secret Artisan GPS Location" not in stored
    assert detect_magic_mime(stored) == "image/webp"

    fetched = await client.get(f"/api/v1/media/{p_data['media_id']}")
    assert fetched.status_code == 200

    deleted = await client.delete(f"/api/v1/media/{p_data['media_id']}", headers=hdrs)
    assert deleted.status_code == 204


@pytest.mark.asyncio
async def test_rejects_spoofed_magic_bytes_and_undersized_images(
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    seller = User(
        id=new_uuid7(),
        role="seller",
        phone="+919822222222",
        full_name="Bad Media Seller",
    )
    db_session.add(seller)
    await db_session.commit()

    token = create_access_token(user_id=seller.id, role="seller", settings=test_settings)
    hdrs = {"Authorization": f"Bearer {token}"}

    # 1. Spoofed payload claiming image/png
    spoof = b"<html><script>alert(1)</script></html>"
    presign1 = await client.post(
        "/api/v1/media/presign",
        json={"media_type": "image", "content_type": "image/png", "byte_size": len(spoof)},
        headers=hdrs,
    )
    assert presign1.status_code == 201
    async with httpx.AsyncClient() as s3_http:
        await s3_http.put(
            presign1.json()["upload_url"],
            content=spoof,
            headers={"Content-Type": "image/png"},
        )
    bad1 = await client.post(f"/api/v1/media/{presign1.json()['media_id']}/confirm", headers=hdrs)
    assert bad1.status_code == 422

    # 2. Too small (50x50)
    small = _make_jpeg_with_exif(50, 50)
    presign2 = await client.post(
        "/api/v1/media/presign",
        json={"media_type": "image", "content_type": "image/jpeg", "byte_size": len(small)},
        headers=hdrs,
    )
    async with httpx.AsyncClient() as s3_http:
        await s3_http.put(
            presign2.json()["upload_url"],
            content=small,
            headers={"Content-Type": "image/jpeg"},
        )
    bad2 = await client.post(f"/api/v1/media/{presign2.json()['media_id']}/confirm", headers=hdrs)
    assert bad2.status_code == 422


@pytest.mark.asyncio
async def test_voice_clip_validation_and_retention(
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    seller = User(
        id=new_uuid7(),
        role="seller",
        phone="+919833333333",
        full_name="Voice Artisan",
    )
    db_session.add(seller)
    await db_session.commit()

    token = create_access_token(user_id=seller.id, role="seller", settings=test_settings)
    hdrs = {"Authorization": f"Bearer {token}"}

    # Valid WebM EBML header + payload
    webm_bytes = b"\x1a\x45\xdf\xa3" + b"\x9f\x42\x86\x81\x01" + b"\x00" * 64
    presign = await client.post(
        "/api/v1/media/presign",
        json={
            "media_type": "voice",
            "content_type": "audio/webm;codecs=opus",
            "byte_size": len(webm_bytes),
        },
        headers=hdrs,
    )
    assert presign.status_code == 201
    async with httpx.AsyncClient() as s3_http:
        await s3_http.put(
            presign.json()["upload_url"],
            content=webm_bytes,
            headers={"Content-Type": "audio/webm;codecs=opus"},
        )

    confirm = await client.post(f"/api/v1/media/{presign.json()['media_id']}/confirm", headers=hdrs)
    assert confirm.status_code == 200
    data = confirm.json()
    assert data["status"] == "ready"
    assert data["mime_type"] == "audio/webm"
    assert data["expires_at"] is not None

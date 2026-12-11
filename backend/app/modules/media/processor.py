"""Server-side media validation, EXIF stripping, variant generation, and blurhash."""

from dataclasses import dataclass
from io import BytesIO

import blurhash
from PIL import Image, ImageOps, features

Image.MAX_IMAGE_PIXELS = 64_000_000

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_VOICE_BYTES = 15 * 1024 * 1024
MIN_IMAGE_DIM = 200
MAX_IMAGE_DIM = 8000
VARIANT_WIDTHS = (320, 640, 1200)

ALLOWED_IMAGE_MIMES = frozenset({"image/jpeg", "image/png", "image/webp"})
ALLOWED_VOICE_MIMES = frozenset({"audio/webm", "audio/webm;codecs=opus", "audio/ogg"})


class MediaValidationError(ValueError):
    """Raised when uploaded media fails magic-byte, size, or dimension checks."""


@dataclass(frozen=True)
class ProcessedImage:
    """Sanitized image output with responsive WebP/AVIF variants and blurhash."""

    width: int
    height: int
    blurhash_str: str
    sanitized_bytes: bytes
    sanitized_mime: str
    variants: dict[str, tuple[bytes, str]]


def detect_magic_mime(data: bytes) -> str | None:
    """Identify true file format from leading magic bytes."""
    if len(data) < 12:
        return None
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:4] == b"\x1a\x45\xdf\xa3":
        return "audio/webm"
    if data[:4] == b"OggS":
        return "audio/ogg"
    return None


def validate_voice_clip(data: bytes, declared_mime: str) -> str:
    """Validate voice clip size and EBML/Ogg magic bytes."""
    if len(data) == 0 or len(data) > MAX_VOICE_BYTES:
        raise MediaValidationError("Voice clip size is out of allowed bounds")
    detected = detect_magic_mime(data)
    if detected not in {"audio/webm", "audio/ogg"}:
        raise MediaValidationError("Invalid audio magic bytes; expected WebM/Opus or Ogg")
    base_declared = declared_mime.split(";", 1)[0].strip().lower()
    if base_declared not in {"audio/webm", "audio/ogg"}:
        raise MediaValidationError("Unsupported declared audio MIME type")
    return detected


def process_uploaded_image(data: bytes) -> ProcessedImage:
    """Validate magic bytes/dimensions, strip EXIF, generate WebP/AVIF variants & blurhash."""
    if len(data) == 0 or len(data) > MAX_IMAGE_BYTES:
        raise MediaValidationError("Image size must be between 1 byte and 10 MB")

    detected_mime = detect_magic_mime(data)
    if detected_mime not in ALLOWED_IMAGE_MIMES:
        raise MediaValidationError("Invalid image magic bytes; allowed: JPEG, PNG, WebP")

    try:
        with Image.open(BytesIO(data)) as raw_img:
            raw_img.verify()
        with Image.open(BytesIO(data)) as img:
            oriented = ImageOps.exif_transpose(img)
            mode = "RGBA" if oriented.mode in ("RGBA", "LA", "P") else "RGB"
            clean = Image.new(mode, oriented.size)
            clean.paste(oriented.convert(mode))
    except Exception as exc:
        raise MediaValidationError("Corrupted or unreadable image payload") from exc

    width, height = clean.size
    if width < MIN_IMAGE_DIM or height < MIN_IMAGE_DIM:
        raise MediaValidationError(
            f"Image too small ({width}x{height}); minimum is {MIN_IMAGE_DIM}x{MIN_IMAGE_DIM}"
        )
    if width > MAX_IMAGE_DIM or height > MAX_IMAGE_DIM:
        raise MediaValidationError(
            f"Image too large ({width}x{height}); maximum is {MAX_IMAGE_DIM}x{MAX_IMAGE_DIM}"
        )

    # Compute compact blurhash on small thumbnail
    thumb = clean.convert("RGB")
    thumb.thumbnail((32, 32))
    tw, th = thumb.size
    pixels = list(thumb.get_flattened_data())
    pixel_rows = [pixels[i * tw : (i + 1) * tw] for i in range(th)]
    bh_str = str(blurhash.encode(pixel_rows, components_x=4, components_y=3))

    # Strip EXIF by re-encoding clean pixel buffer as WebP
    sanitized_buf = BytesIO()
    clean.save(sanitized_buf, format="WEBP", quality=88, method=4)
    sanitized_bytes = sanitized_buf.getvalue()

    avif_supported = bool(features.check("avif"))
    variants: dict[str, tuple[bytes, str]] = {}
    for target_w in VARIANT_WIDTHS:
        if target_w >= width and target_w != VARIANT_WIDTHS[0]:
            continue
        scale_w = min(target_w, width)
        scale_h = max(1, round(height * (scale_w / width)))
        resized = clean.resize((scale_w, scale_h), Image.Resampling.LANCZOS)

        webp_buf = BytesIO()
        resized.save(webp_buf, format="WEBP", quality=82, method=4)
        variants[f"{target_w}w.webp"] = (webp_buf.getvalue(), "image/webp")

        if avif_supported:
            avif_buf = BytesIO()
            resized.save(avif_buf, format="AVIF", quality=65)
            variants[f"{target_w}w.avif"] = (avif_buf.getvalue(), "image/avif")

    return ProcessedImage(
        width=width,
        height=height,
        blurhash_str=bh_str,
        sanitized_bytes=sanitized_bytes,
        sanitized_mime="image/webp",
        variants=variants,
    )

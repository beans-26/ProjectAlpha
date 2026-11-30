"""Normalize uploaded product images: size-capped, safe, and light on slow networks."""

import io
from pathlib import Path

from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import serializers

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_SIDE_PX = 800  # product cards display at well under this size
WEBP_QUALITY = 80
# Refuse "decompression bombs" (tiny files that expand to huge images).
Image.MAX_IMAGE_PIXELS = 40_000_000


def normalize_product_image(upload):
    """Validate and re-encode an uploaded image as a compact WebP.

    Re-encoding from decoded pixels means only real image data is ever stored
    or served: no embedded scripts, no polyglot files, no metadata (GPS etc.).
    """
    if upload.size > MAX_UPLOAD_BYTES:
        raise serializers.ValidationError("Image is too large. The maximum size is 5 MB.")
    try:
        upload.seek(0)
        with Image.open(upload) as probe:
            probe.verify()
        upload.seek(0)
        with Image.open(upload) as img:
            img = ImageOps.exif_transpose(img)
            img.thumbnail((MAX_SIDE_PX, MAX_SIDE_PX))
            has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
            img = img.convert("RGBA" if has_alpha else "RGB")
            out = io.BytesIO()
            img.save(out, format="WEBP", quality=WEBP_QUALITY, method=6)
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError) as exc:
        raise serializers.ValidationError("Upload a valid image (JPG, PNG or WebP).") from exc

    stem = Path(upload.name or "image").stem[:60] or "image"
    safe_stem = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in stem)
    result = ContentFile(out.getvalue(), name=f"{safe_stem}.webp")
    result.content_type = "image/webp"
    return result

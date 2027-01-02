"""Part photos kept on this machine: the original file plus a web copy.

The web copy is a smaller JPEG with no camera metadata, so a photo never
carries the GPS location where it was taken onto the public website.
"""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageCms, ImageOps, UnidentifiedImageError

try:
    from pillow_heif import register_heif_opener
except ImportError:  # iPhone HEIC files are refused with a message instead.
    HEIC_READY = False
else:
    register_heif_opener()
    HEIC_READY = True

WEB_SIZE = 1600
WEB_QUALITY = 82
EXTENSIONS = {
    "JPEG": ".jpg",
    "MPO": ".jpg",
    "PNG": ".png",
    "WEBP": ".webp",
    "GIF": ".gif",
    "HEIF": ".heic",
}


def _to_srgb(image: Image.Image) -> Image.Image:
    profile = image.info.get("icc_profile")
    if profile and image.mode in {"RGB", "L", "CMYK"}:
        try:
            return ImageCms.profileToProfile(
                image,
                ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                ImageCms.createProfile("sRGB"),
                outputMode="RGB",
            )
        except (ImageCms.PyCMSError, OSError):
            pass
    return image


def web_copy(data: bytes) -> tuple[bytes, str]:
    """Return the JPEG to publish and the extension for the original file."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            extension = EXTENSIONS.get(image.format or "")
            if not extension:
                raise ValueError("Use a JPEG, PNG, WebP, GIF or HEIC photo.")
            image.draft(None, (WEB_SIZE, WEB_SIZE))  # Lets large JPEGs decode at a smaller size.
            image.thumbnail((WEB_SIZE, WEB_SIZE), Image.Resampling.LANCZOS)
            picture = _to_srgb(ImageOps.exif_transpose(image))
            if picture.has_transparency_data:
                picture = picture.convert("RGBA")
                backdrop = Image.new("RGBA", picture.size, "white")
                picture = Image.alpha_composite(backdrop, picture)
            picture = picture.convert("RGB")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
        hint = "" if HEIC_READY else " iPhone HEIC photos need the pillow-heif package."
        raise ValueError(f"That file could not be read as a photo.{hint}") from exc
    picture.info.clear()
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=WEB_QUALITY, optimize=True, progressive=True)
    return out.getvalue(), extension


def save(folder: Path, photo_id: int, data: bytes, web: bytes, extension: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{photo_id}_original{extension}").write_bytes(data)
    web_path(folder, photo_id).write_bytes(web)


def web_path(folder: Path, photo_id: int) -> Path:
    return folder / f"{photo_id}_web.jpg"


def delete(folder: Path, photo_id: int) -> None:
    for path in folder.glob(f"{photo_id}_*"):
        path.unlink()

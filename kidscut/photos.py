"""Подготовка неподвижных изображений и метаданные Live Photo."""

from io import BytesIO
from pathlib import Path
import shutil
from uuid import UUID

from .ffmpeg import FFmpegError, run

PHOTO_FORMATS = {
    ".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".heic": "HEIF", ".heif": "HEIF",
}
BACKGROUND = (32, 35, 43)


def live_id(value: str) -> UUID | None:
    try:
        return UUID(value.strip())
    except (ValueError, AttributeError):
        return None


def photo_live_id(path: Path) -> UUID | None:
    exiftool = shutil.which("exiftool")
    if exiftool:
        try:
            return live_id(run([exiftool, "-s3", "-Apple:ContentIdentifier", path], timeout=15))
        except FFmpegError:
            pass
    return None


def normalize_photo(source: Path, target: Path, size: tuple[int, int]) -> tuple[int, int]:
    try:
        from PIL import Image, ImageCms, ImageOps
    except ImportError as exc:
        raise FFmpegError("Установите зависимости фото через pip install -r requirements.txt.") from exc

    expected = PHOTO_FORMATS[source.suffix.lower()]
    if expected == "HEIF":
        try:
            from pillow_heif import register_heif_opener
        except ImportError as exc:
            raise FFmpegError("Для HEIC/HEIF установите pillow-heif через requirements.txt.") from exc
        register_heif_opener()

    try:
        with Image.open(source, formats=[expected]) as image:
            if image.width * image.height > 64_000_000:
                raise FFmpegError("Изображение превышает 64 Мп.")
            profile = image.info.get("icc_profile")
            nclx = image.info.get("nclx_profile") or {}
            transfer = nclx.get("transfer_characteristics")
            if transfer in {16, 18}:
                raise FFmpegError("Для HDR-фото HEIC сначала экспортируйте SDR-копию.")
            if expected == "HEIF" and (orientation := image.info.get("original_orientation")):
                # The pinned plugin clears EXIF orientation even when the file has no
                # container rotation or mirror. Restore it only in that case.
                transforms = image._heif_file[image.tell()]._c_image.transformations
                if not any(transform[0] in {"irot", "imir"} for transform in transforms):
                    image.getexif()[274] = orientation
            oriented = ImageOps.exif_transpose(image)
            alpha = None
            if "A" in oriented.getbands() or "transparency" in oriented.info:
                alpha = oriented.convert("RGBA").getchannel("A")
            primaries = nclx.get("color_primaries", 1)
            primaries = 1 if primaries in {0, 2} else primaries
            transfer = 13 if transfer in {None, 0, 2} else transfer
            if profile:
                color = oriented.convert("RGB") if oriented.mode in {"RGBA", "P", "PA"} else oriented
                rgb = ImageCms.profileToProfile(
                    color, BytesIO(profile), ImageCms.createProfile("sRGB"), outputMode="RGB",
                )
                primaries, transfer = 1, 13
            else:
                rgb = oriented.convert("RGB")
            if alpha is not None:
                rgb = Image.composite(rgb, Image.new("RGB", rgb.size, BACKGROUND), alpha)
            rgb.thumbnail(size, Image.Resampling.LANCZOS)
            rgb.info.clear()
            rgb.save(target, format="PNG")
            return primaries, transfer
    except (OSError, ValueError, SyntaxError, RuntimeError, Image.DecompressionBombError, ImageCms.PyCMSError) as exc:
        raise FFmpegError(f"Не удалось нормализовать фото: {exc}") from exc

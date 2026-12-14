import re
from pathlib import Path
from typing import Any

from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_IMAGE_PIXELS = 25_000_000  # 25 MP anti-decompression-bomb guard
ALLOWED_IMAGE_EXTENSIONS: frozenset[str] = frozenset({".jpg", ".jpeg", ".png", ".webp"})
ALLOWED_PIL_FORMATS: frozenset[str] = frozenset({"JPEG", "PNG", "WEBP"})
EXTENSION_TO_PIL_FORMAT: dict[str, str] = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
}
HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def validate_image_file(file_obj: Any) -> None:
    """
    Validate uploaded image size (<= 5 MB), extension, pixel dimensions (<= 25 MP),
    and actual binary format via Pillow (matching the declared extension).
    Does not trust client-supplied Content-Type headers.
    """
    if not file_obj:
        return

    file_size = getattr(file_obj, "size", None)
    if file_size is not None and file_size > MAX_IMAGE_SIZE_BYTES:
        raise ValidationError("Розмір зображення не може перевищувати 5 МБ.")

    name = getattr(file_obj, "name", "") or ""
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValidationError("Дозволені лише зображення у форматах JPG, PNG або WEBP.")

    try:
        file_obj.seek(0)
        with Image.open(file_obj) as img:
            img_format = (img.format or "").upper()
            width, height = img.size
            if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
                raise ValidationError(
                    "Роздільна здатність зображення перевищує допустимий ліміт (25 МП)."
                )
            img.verify()
    except ValidationError:
        raise
    except (Image.DecompressionBombError, UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValidationError("Файл пошкоджено або він не є коректним зображенням.") from exc
    finally:
        if hasattr(file_obj, "seek") and not getattr(file_obj, "closed", False):
            try:
                file_obj.seek(0)
            except (OSError, ValueError):
                pass

    if img_format not in ALLOWED_PIL_FORMATS:
        raise ValidationError("Фактичний формат файлу має бути JPEG, PNG або WEBP.")

    expected_format = EXTENSION_TO_PIL_FORMAT.get(ext)
    if expected_format and img_format != expected_format:
        raise ValidationError(
            "Розширення файлу не відповідає його фактичному формату зображення."
        )


def validate_hex_color(value: str) -> None:
    if not HEX_COLOR_RE.match(value):
        raise ValidationError("Введіть коректний HEX-колір у форматі #RRGGBB (наприклад, #f4c73f).")

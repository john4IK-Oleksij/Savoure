import re
from pathlib import Path
from typing import Any

from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_IMAGE_EXTENSIONS: frozenset[str] = frozenset({".jpg", ".jpeg", ".png", ".webp"})
ALLOWED_PIL_FORMATS: frozenset[str] = frozenset({"JPEG", "PNG", "WEBP"})
HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def validate_image_file(file_obj: Any) -> None:
    """
    Validate uploaded image size (<= 5 MB), extension, and actual binary format via Pillow.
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
            img.verify()
        file_obj.seek(0)
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValidationError("Файл пошкоджено або він не є коректним зображенням.") from exc

    if img_format not in ALLOWED_PIL_FORMATS:
        raise ValidationError("Фактичний формат файлу має бути JPEG, PNG або WEBP.")


def validate_hex_color(value: str) -> None:
    if not HEX_COLOR_RE.match(value.strip()):
        raise ValidationError("Введіть коректний HEX-колір у форматі #RRGGBB (наприклад, #f4c73f).")

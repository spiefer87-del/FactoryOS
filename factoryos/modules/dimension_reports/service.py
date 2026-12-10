from decimal import Decimal
from io import BytesIO
import re

from pdf2image import convert_from_bytes, exceptions as pdf_errors
from PIL import Image, UnidentifiedImageError

from factoryos.core.image_engine import normalize_image, resize_contain, resize_canvas

REASONS = {
    "sampling": "Musterung",
    "complaint": "Reklamation",
    "customer_request": "Nachträgliche Kundenanforderung",
    "other": "Sonstiger Anlass",
}
MEASUREMENT_FIELDS = (
    ("name", "Merkmal", 200), ("target_value", "Sollwert", 50),
    ("tolerance_minus", "Toleranz minus", 50), ("tolerance_plus", "Toleranz plus", 50),
    ("unit", "Einheit", 20),
)
DRAWING_SIZE = (1600, 1200)
MAX_DRAWING_BYTES = 16 * 1024 * 1024


def decimal_value(value, label, nonnegative=False):
    if not re.fullmatch(r"[+-]?(?:[0-9]{1,12}(?:[.,][0-9]{1,10})?|[.,][0-9]{1,10})", value):
        raise ValueError(f"{label}: Bitte eine Zahl ohne Einheit eingeben (Dezimalkomma oder Dezimalpunkt).")
    number = Decimal(value.replace(",", "."))
    if nonnegative and number < 0:
        raise ValueError(f"{label}: Bitte den Abstand zum Sollwert als positive Zahl oder 0 eingeben.")
    return number


def measurement_data(data):
    result = {}
    for key, label, limit in MEASUREMENT_FIELDS:
        value = data.get(key)
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
            raise ValueError(f"{label}: Bitte ausfüllen (höchstens {limit} Zeichen).")
        result[key] = value.strip()
        if key in ("target_value", "tolerance_minus", "tolerance_plus"):
            decimal_value(result[key], label, nonnegative=key != "target_value")
    return result


def read_readings(value):
    readings = [line.strip() for line in value.splitlines() if line.strip()]
    if len(readings) > 30:
        raise ValueError("Je Merkmal sind höchstens 30 Messwerte möglich.")
    for number, reading in enumerate(readings, 1):
        decimal_value(reading, f"Messwert {number}")
    return readings


def result_status(point):
    if not point.readings:
        return "Offen"
    target = Decimal(point.target_value.replace(",", "."))
    lower = target - Decimal(point.tolerance_minus.replace(",", "."))
    upper = target + Decimal(point.tolerance_plus.replace(",", "."))
    if all(lower <= Decimal(value.replace(",", ".")) <= upper for value in point.readings):
        return "i. O."
    return "n. i. O."


def drawing_bytes(upload):
    if upload is None or not upload.filename:
        raise ValueError("Bitte eine Zeichnung auswählen.")
    raw = upload.stream.read(MAX_DRAWING_BYTES + 1)
    if len(raw) > MAX_DRAWING_BYTES:
        raise ValueError("Die Zeichnung darf bis zu 16 MB groß sein.")
    try:
        if raw.startswith(b"%PDF-"):
            images = convert_from_bytes(raw, first_page=1, last_page=1, size=DRAWING_SIZE[0], timeout=20)
            if not images:
                raise ValueError("Das PDF enthält keine lesbare erste Seite.")
            image = images[0]
        else:
            image = Image.open(BytesIO(raw), formats=("JPEG", "PNG", "WEBP"))
            if image.width * image.height > 24_000_000:
                raise ValueError("Das Bild darf bis zu 24 Megapixel groß sein.")
        image = resize_canvas(resize_contain(normalize_image(image), DRAWING_SIZE), DRAWING_SIZE)
        buffer = BytesIO()
        image.save(buffer, "JPEG", quality=90, optimize=True)
        return buffer.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError,
            pdf_errors.PDFInfoNotInstalledError, pdf_errors.PDFPageCountError,
            pdf_errors.PDFSyntaxError, pdf_errors.PDFPopplerTimeoutError) as error:
        raise ValueError("Zeichnung nicht lesbar. Bitte ein PDF, JPEG, PNG oder WebP verwenden.") from error

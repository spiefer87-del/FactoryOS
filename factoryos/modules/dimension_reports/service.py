from decimal import Decimal
from io import BytesIO
import os
from pathlib import Path
import re
import shutil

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


def pdf_renderer_path():
    # The service can have a narrower PATH than an interactive shell on the Pi.
    tools = ("pdfinfo", "pdftoppm")
    if all(os.access(Path("/usr/bin") / tool, os.X_OK) for tool in tools):
        return "/usr/bin"
    if all(shutil.which(tool) for tool in tools):
        return None
    raise ValueError("PDF-Import nicht verfügbar. Auf dem Raspberry Pi das Paket poppler-utils installieren.")


def render_pdf_drawing(raw):
    renderer_path = pdf_renderer_path()
    options = dict(first_page=1, last_page=1, size=DRAWING_SIZE[0], timeout=20,
                   poppler_path=renderer_path)
    try:
        # PNG avoids relying on the raw PPM transport used by pdf2image by default.
        images = convert_from_bytes(raw, fmt="png", **options)
        cairo = (Path(renderer_path) / "pdftocairo") if renderer_path else shutil.which("pdftocairo")
        if not images and cairo and os.access(cairo, os.X_OK):
            images = convert_from_bytes(raw, fmt="png", use_pdftocairo=True, **options)
    except pdf_errors.PDFInfoNotInstalledError as error:
        raise ValueError("PDF-Import nicht verfügbar. Auf dem Raspberry Pi das Paket poppler-utils prüfen.") from error
    except pdf_errors.PDFPopplerTimeoutError as error:
        raise ValueError("Die erste PDF-Seite konnte nicht rechtzeitig gerendert werden.") from error
    except (pdf_errors.PDFPageCountError, pdf_errors.PDFSyntaxError) as error:
        if "password" in str(error).casefold():
            raise ValueError("Das PDF ist passwortgeschützt. Bitte eine ungeschützte Kopie hochladen.") from error
        raise ValueError("Die PDF-Datei konnte nicht gelesen werden. Bitte erneut als PDF exportieren.") from error
    except OSError as error:
        raise ValueError("Der PDF-Renderer konnte nicht gestartet werden. Bitte poppler-utils und das temporäre Verzeichnis prüfen.") from error
    if not images:
        raise ValueError("Das PDF enthält keine renderbare erste Seite. Bitte die Zeichnung erneut exportieren.")
    return images[0]


def drawing_bytes(upload):
    if upload is None or not upload.filename:
        raise ValueError("Bitte eine Zeichnung auswählen.")
    raw = upload.stream.read(MAX_DRAWING_BYTES + 1)
    if len(raw) > MAX_DRAWING_BYTES:
        raise ValueError("Die Zeichnung darf bis zu 16 MB groß sein.")
    try:
        if b"%PDF-" in raw[:1024] or Path(upload.filename).suffix.casefold() == ".pdf":
            image = render_pdf_drawing(raw)
        else:
            image = Image.open(BytesIO(raw), formats=("JPEG", "PNG", "WEBP"))
            if image.width * image.height > 24_000_000:
                raise ValueError("Das Bild darf bis zu 24 Megapixel groß sein.")
        image = resize_canvas(resize_contain(normalize_image(image), DRAWING_SIZE), DRAWING_SIZE)
        buffer = BytesIO()
        image.save(buffer, "JPEG", quality=90, optimize=True)
        return buffer.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ValueError("Zeichnung nicht lesbar. Bitte ein PDF, JPEG, PNG oder WebP verwenden.") from error

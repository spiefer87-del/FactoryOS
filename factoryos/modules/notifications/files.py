"""Small, authenticated downloads only. Filenames are never used as disk paths."""
from io import BytesIO
from pathlib import PurePath
import unicodedata

from PIL import Image
from pdf2image import pdfinfo_from_bytes
from pdf2image.exceptions import PDFPageCountError, PDFPopplerTimeoutError, PopplerNotInstalledError

MAX_BYTES = 8 * 1024 * 1024
FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}


def validate(name, data):
    suffix = PurePath(name).suffix.lower()
    if suffix == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise ValueError("Die Datei ist kein PDF.")
        try:
            pages = pdfinfo_from_bytes(data, timeout=6)["Pages"]
            if pages < 1:
                raise ValueError()
        except (ValueError, OSError, RuntimeError, PDFPageCountError, PDFPopplerTimeoutError, PopplerNotInstalledError) as exc:
            raise ValueError("PDF nicht lesbar. Bitte Dokument und PDF-Unterstützung prüfen.") from exc
    elif suffix in FORMATS:
        try:
            with Image.open(BytesIO(data), formats=[FORMATS[suffix]]) as image:
                if image.width * image.height > 25000000 or getattr(image, "is_animated", False):
                    raise ValueError()
                image.verify()
            with Image.open(BytesIO(data), formats=[FORMATS[suffix]]) as image:
                image.load()
        except (ValueError, SyntaxError, OSError, Image.DecompressionBombError) as exc:
            raise ValueError("Bild nicht lesbar, animiert oder größer als 25 Megapixel.") from exc
    else:
        raise ValueError("Bitte PDF, JPEG, PNG oder WebP wählen.")


def parse(uploads):
    uploads = [f for f in uploads if f.filename]
    if len(uploads) > 3:
        raise ValueError("Maximal drei Anhänge pro Nachricht.")
    remaining = MAX_BYTES
    result = []
    for upload in uploads:
        name = PurePath(upload.filename.replace("\\", "/")).name.strip()
        if not name or len(name) > 150 or any(unicodedata.category(c).startswith("C") for c in name):
            raise ValueError("Dateinamen prüfen und auf 150 Zeichen begrenzen.")
        data = upload.read(remaining + 1)
        if not data or len(data) > remaining:
            raise ValueError("Datei leer oder Anhänge zusammen größer als 8 MB.")
        validate(name, data)
        result.append((name, data))
        remaining -= len(data)
    return result

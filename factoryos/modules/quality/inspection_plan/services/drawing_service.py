from .change_log_service import log_change
import os
import uuid
from werkzeug.utils import secure_filename
from flask import current_app
from factoryos.extensions import db

from PIL import Image as PILImage
from pdf2image import convert_from_path

from factoryos.modules.quality.inspection_plan.models import (
    QualityInspectionDimensionSnippet
)

from factoryos.core.image_engine import save_standard_image

def upload_drawing(section, file):

    filename = secure_filename(file.filename)

    ext = filename.rsplit(".", 1)[-1].lower()

    # ==========================================
    # PDF UPLOAD
    # ==========================================

    if ext == "pdf":

        upload_folder = os.path.join(
            current_app.static_folder,
            "qm_drawings"
        )

        os.makedirs(upload_folder, exist_ok=True)

        pdf_filename = f"{uuid.uuid4()}.pdf"

        pdf_path = os.path.join(
            upload_folder,
            pdf_filename
        )

        file.save(pdf_path)

        # erste Seite rendern
        pages = convert_from_path(
            pdf_path,
            dpi=300,
            first_page=1,
            last_page=1,
            poppler_path="/usr/bin"
        )

        image = pages[0]

        image = image.convert("RGB")

        image.thumbnail(
            (1600, 1200),
            PILImage.Resampling.LANCZOS
        )

        png_filename = f"{uuid.uuid4()}.png"

        png_path = os.path.join(
            upload_folder,
            png_filename
        )

        image.save(
            png_path,
            "PNG"
        )

        section.drawing_path = (
            f"qm_drawings/{png_filename}"
        )

        section.image_width = 1600
        section.image_height = 1200

    # ==========================================
    # NORMALER BILDUPLOAD
    # ==========================================

    else:

        result = save_standard_image(
            file=file,
            subfolder="qm_drawings",
            max_size=(1600, 1200),
            create_thumb=False,
            fixed_canvas=True
        )

        section.drawing_path = result["path"]

        section.image_width = 1600
        section.image_height = 1200

    section.version.is_dirty = True
    log_change(section.version,"DRAWING",f"Zeichnung in Modul {section.title} aktualisiert")
    db.session.commit()


def upload_snippets(section, uploads, description):
    from pathlib import Path
    from factoryos.modules.article_defects.photos import prepare_photo

    if not 1 <= len(uploads) <= 5:
        raise ValueError('Bitte ein bis fünf Bilder auswählen.')
    if len(description) > 300:
        raise ValueError('Die Beschreibung darf höchstens 300 Zeichen enthalten.')
    # Validate the entire batch before writing a file or committing any row.
    photos = [prepare_photo(upload.stream) for upload in uploads]
    folder = Path(current_app.static_folder) / 'qm_snippets'
    folder.mkdir(parents=True, exist_ok=True)
    order = max((item.sort_order or 0 for item in section.snippets), default=0)
    created = []
    try:
        for index, photo in enumerate(photos, 1):
            target = folder / (uuid.uuid4().hex + '.jpg')
            with target.open('xb') as stream:
                created.append(target)
                stream.write(photo)
            db.session.add(QualityInspectionDimensionSnippet(
                section_id=section.id, image_path='qm_snippets/' + target.name,
                description=description, sort_order=order + index))
        section.version.is_dirty = True
        log_change(section.version, "ADD_SNIPPET",
                   f"{len(photos)} Ausschnitt(e) in {section.title} ergänzt: {description or 'Ohne Beschreibung'}")
        db.session.commit()
    except Exception:
        db.session.rollback()
        for target in created:
            target.unlink(missing_ok=True)
        raise


def delete_snippet(snippet):
    snippet.section.version.is_dirty=True
    log_change(snippet.section.version,"DELETE_SNIPPET",f"Zeichnungsausschnitt aus {snippet.section.title} entfernt")
    db.session.delete(snippet)


    db.session.commit()

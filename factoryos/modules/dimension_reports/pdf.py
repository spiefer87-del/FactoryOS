from io import BytesIO
from math import ceil, floor
import re
from unicodedata import normalize

from PIL import Image, ImageChops
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
from reportlab.platypus import BaseDocTemplate, Frame, Image as PdfImage, NextPageTemplate, PageBreak, PageTemplate, Spacer, TableStyle

from factoryos.modules.quality.inspection_plan.services.marker_service import render_qm_markers
from factoryos.modules.quality.inspection_plan.services.pdf_service import paragraph, table

from .service import REASONS, result_status

PARTS_PER_TABLE = 7


def report_filename(report, article_name, drawing_only=False):
    parts = ["Zeichnung" if drawing_only else "Massbericht"]
    for value, byte_limit in ((report.article_no, 55), (article_name, 130)):
        clean = re.sub(r"[^\w.-]+", "-", normalize("NFC", value or "")).strip(".-_")
        clean = clean.encode("utf-8")[:byte_limit].decode("utf-8", errors="ignore").rstrip(".-_")
        if clean:
            parts.append(clean)
    parts.append(str(report.id))
    return "-".join(parts) + ".pdf"


def measurement_tables(report, styles):
    for start in range(0, report.sample_count, PARTS_PER_TABLE):
        stop = min(start + PARTS_PER_TABLE, report.sample_count)
        if report.sample_count > PARTS_PER_TABLE:
            yield paragraph(f"Teile {start + 1} bis {stop}", styles["Heading3"])
        rows = [["Nr.", "Merkmal", "Soll / Einheit", "Tol. - / +",
                 *(f"Teil {index + 1}" for index in range(start, stop)), "Bewertung"]]
        for point in report.points:
            values = [(point.readings[index] or "-") if index < len(point.readings) else "-"
                      for index in range(start, stop)]
            rows.append([
                point.sort_order, point.name,
                f"{point.target_value} {point.unit}".strip() or "-",
                f"-{point.tolerance_minus} / +{point.tolerance_plus}" if point.tolerance_minus else "-",
                *values, result_status(point, report.sample_count),
            ])
        # Keep each part column legible. Use the spare width for the feature and tolerances.
        part_width = min(23, 84 / (stop - start))
        feature_width = 170 - 8 - 19 - 18 - 20 - part_width * (stop - start)
        protocol = table(rows, [8, feature_width, 19, 18, *([part_width] * (stop - start)), 20],
                         {"Small": styles["ProtocolCell"]})
        protocol.setStyle(TableStyle([
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ]))
        yield protocol


def export_drawing(report):
    """Provide the drawing image and marker coordinates in the same pixel space."""
    drawing = BytesIO(report.drawing)
    markers = [{"x": point.pos_x, "y": point.pos_y, "number": point.sort_order,
                "rotation": point.rotation} for point in report.points if point.pos_x is not None]
    with Image.open(drawing) as source:
        width, height = source.size
        if report.drawing_width and report.drawing_height:
            drawing.seek(0)
            return drawing, markers, width, height

        # Older uploads were centered on a fixed white 1600 × 1200 canvas.
        # Remove that padding for the export only and keep every existing stamp.
        rgb = source.convert("RGB")
        difference = ImageChops.invert(rgb).point(lambda value: 255 if value > 5 else 0)
        bounds = difference.getbbox()
        if bounds is None:
            drawing.seek(0)
            return drawing, markers, width, height
        left, top, right, bottom = bounds
        margin = 20
        left -= margin
        top -= margin
        right += margin
        bottom += margin
        marker_margin = 42
        for marker in markers:
            left = min(left, floor(marker["x"]) - marker_margin)
            top = min(top, floor(marker["y"]) - marker_margin)
            right = max(right, ceil(marker["x"]) + marker_margin)
            bottom = max(bottom, ceil(marker["y"]) + marker_margin)
        left, top = max(left, 0), max(top, 0)
        right, bottom = min(right, width), min(bottom, height)
        cropped = BytesIO()
        rgb.crop((left, top, right, bottom)).save(cropped, "PNG")
        cropped.seek(0)
    for marker in markers:
        marker["x"] -= left
        marker["y"] -= top
    return cropped, markers, right - left, bottom - top


def stamped_sheet(report, heading_space):
    drawing, markers, width, height = export_drawing(report)
    page_width, page_height = landscape(A4) if width > height else A4
    margin = 8 * mm
    frame_width, frame_height = page_width - 2 * margin, page_height - 2 * margin
    available_height = frame_height - heading_space
    scale = min(frame_width / width, available_height / height)
    image_width, image_height = width * scale, height * scale
    stamped = render_qm_markers(drawing, markers, image_width / mm, image_height / mm)
    return stamped, (page_width, page_height), (image_width, image_height), margin


def drawing_pdf(report):
    stamped, page_size, (width, height), _ = stamped_sheet(report, 0)
    output = BytesIO()
    canvas = Canvas(output, pagesize=page_size)
    canvas.setTitle(f"Gestempelte Zeichnung · Maßbericht {report.id}")
    canvas.drawImage(ImageReader(stamped), (page_size[0] - width) / 2, (page_size[1] - height) / 2,
                     width=width, height=height)
    canvas.save()
    output.seek(0)
    return output


def drawing_page(report):
    heading_space = 8 * mm
    stamped, (page_width, page_height), (image_width, image_height), margin = stamped_sheet(report, heading_space)
    frame_width, frame_height = page_width - 2 * margin, page_height - 2 * margin
    available_height = frame_height - heading_space
    image = PdfImage(stamped, width=image_width, height=image_height, hAlign="CENTER")

    def label(canvas, document):
        canvas.setFont("Helvetica", 9)
        canvas.drawString(margin, page_height - margin - 10, f"Zeichnung mit Messstempeln · Maßbericht {report.id}")

    frame = Frame(margin, margin, frame_width, frame_height,
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    template = PageTemplate(id="drawing", frames=[frame], pagesize=(page_width, page_height), onPage=label)
    # Vertically center the drawing within the sheet below the label.
    offset = heading_space + (available_height - image_height) / 2
    return template, [NextPageTemplate("drawing"), PageBreak(), Spacer(1, offset), image]


def report_pdf(report):
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="Small", fontSize=9, leading=12))
    styles.add(ParagraphStyle(name="ProtocolCell", parent=styles["Small"], fontSize=8.5, leading=11))
    output = BytesIO()
    document = BaseDocTemplate(output, pagesize=A4, rightMargin=16 * mm, leftMargin=16 * mm,
                               topMargin=16 * mm, bottomMargin=16 * mm, title=f"Maßbericht {report.id}")
    protocol_frame = Frame(document.leftMargin, document.bottomMargin, document.width, document.height)
    document.addPageTemplates(PageTemplate(id="protocol", frames=[protocol_frame], pagesize=A4))
    body = [
        paragraph(f"Maßbericht {report.id}: {report.title}", styles["Title"]),
        table([
            ["Berichtsdaten", "Angabe"],
            ["Messdatum", report.measured_on.strftime("%d.%m.%Y")],
            ["Anlass", REASONS[report.reason]],
            ["Referenz", report.reference or "-"],
            ["Artikelnummer", report.article_no or "-"],
            ["Artikelbezeichnung", report.article_name or "-"],
            ["Werkzeugnummer", report.tool_no or "-"],
        ], [43, 127], styles),
        Spacer(1, 10),
        paragraph("Messprotokoll", styles["Heading2"]),
        paragraph(f"Stichprobengröße: {report.sample_count} {'Teil' if report.sample_count == 1 else 'Teile'}",
                  styles["Normal"]),
        Spacer(1, 8),
    ]
    if report.points:
        body.extend(measurement_tables(report, styles))
        notes = [point for point in report.points if point.note]
        if notes:
            body.append(paragraph("Bemerkungen", styles["Heading3"]))
            for point in notes:
                label = f"{point.sort_order}. {point.name}" if point.name else f"Prüfmaß {point.sort_order}"
                body.append(paragraph(f"{label}: {point.note}", styles["Normal"]))
    else:
        body.append(paragraph("Noch keine Messmerkmale erfasst.", styles["Normal"]))
    if report.drawing_name:
        template, drawing_content = drawing_page(report)
        document.addPageTemplates(template)
        body.extend(drawing_content)
    document.build(body)
    output.seek(0)
    return output

from io import BytesIO
import re
from unicodedata import normalize

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, SimpleDocTemplate, Spacer, TableStyle

from factoryos.modules.quality.inspection_plan.services.marker_service import render_qm_markers
from factoryos.modules.quality.inspection_plan.services.pdf_service import fit_image, paragraph, table

from .service import REASONS, result_status

PARTS_PER_TABLE = 7


def report_filename(report, article_name):
    parts = ["Massbericht"]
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


def report_pdf(report):
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="Small", fontSize=9, leading=12))
    styles.add(ParagraphStyle(name="ProtocolCell", parent=styles["Small"], fontSize=8.5, leading=11))
    output = BytesIO()
    document = SimpleDocTemplate(output, pagesize=A4, rightMargin=16 * mm, leftMargin=16 * mm,
                                 topMargin=16 * mm, bottomMargin=16 * mm, title=f"Maßbericht {report.id}")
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
                body.append(paragraph(f"{point.sort_order}. {point.name}: {point.note}", styles["Normal"]))
    else:
        body.append(paragraph("Noch keine Messmerkmale erfasst.", styles["Normal"]))
    if report.drawing_name:
        markers = [point for point in report.points if point.pos_x is not None]
        body.extend([
            PageBreak(),
            paragraph("Zeichnung mit Messstempeln", styles["Heading2"]),
            paragraph(f"Maßbericht {report.id} · {report.article_no or report.title}", styles["Normal"]),
            Spacer(1, 10),
            fit_image(render_qm_markers(BytesIO(report.drawing), markers, 170, 135)),
        ])
    document.build(body)
    output.seek(0)
    return output

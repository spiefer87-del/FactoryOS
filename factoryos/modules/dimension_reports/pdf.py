from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Spacer

from factoryos.modules.quality.inspection_plan.services.marker_service import render_qm_markers
from factoryos.modules.quality.inspection_plan.services.pdf_service import fit_image, paragraph, table

from .service import REASONS, result_status


def report_pdf(report):
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="Small", fontSize=9, leading=12))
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
    ]
    if report.drawing_name:
        markers = [point for point in report.points if point.pos_x is not None]
        body.extend([fit_image(render_qm_markers(BytesIO(report.drawing), markers, 170, 125)), Spacer(1, 10)])
    if report.points:
        rows = [["Nr.", "Merkmal / Bemerkung", "Soll / Einheit", "Tol. - / +", "Istwerte", "Bewertung"]]
        for point in report.points:
            rows.append([point.sort_order, f"{point.name}\n{point.note}" if point.note else point.name,
                         f"{point.target_value} {point.unit}".strip() or "-",
                         f"-{point.tolerance_minus} / +{point.tolerance_plus}" if point.tolerance_minus else "-",
                         "\n".join(f"{index}. {value}" for index, value in enumerate(point.readings, 1)) or "-",
                         result_status(point)])
        body.append(table(rows, [10, 52, 23, 24, 35, 26], styles))
    else:
        body.append(paragraph("Noch keine Messmerkmale erfasst.", styles["Normal"]))
    document.build(body)
    output.seek(0)
    return output

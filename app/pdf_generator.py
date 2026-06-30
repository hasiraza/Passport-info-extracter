"""
pdf_generator.py
----------------
Generates a clean, professional "Passport Details Report" PDF after
successful validation. Layout: passport details on the LEFT, passport
photo on the RIGHT.

Uses ReportLab (pure Python, no external binary dependency) for PDF
generation.
"""

import os
import uuid
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.colors import HexColor
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader

from .models import PassportData

PDF_OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "generated_pdfs")
os.makedirs(PDF_OUTPUT_DIR, exist_ok=True)

PRIMARY_COLOR = HexColor("#1A237E")   # dark indigo for headings
TEXT_COLOR = HexColor("#212121")
LABEL_COLOR = HexColor("#555555")
LINE_COLOR = HexColor("#CCCCCC")


def generate_passport_pdf(data: PassportData) -> str:
    """
    Build the PDF report and return the absolute file path of the generated
    document.
    """
    filename = f"passport_report_{uuid.uuid4().hex}.pdf"
    output_path = os.path.join(PDF_OUTPUT_DIR, filename)

    page_width, page_height = A4
    c = canvas.Canvas(output_path, pagesize=A4)

    # ---------------------------------------------------------------
    # Header
    # ---------------------------------------------------------------
    c.setFillColor(PRIMARY_COLOR)
    c.rect(0, page_height - 30 * mm, page_width, 30 * mm, fill=True, stroke=False)

    c.setFillColor(HexColor("#FFFFFF"))
    c.setFont("Helvetica-Bold", 20)
    c.drawString(20 * mm, page_height - 19 * mm, "Passport Details Report")

    c.setFont("Helvetica", 9)
    c.drawRightString(page_width - 20 * mm, page_height - 24 * mm,
                       "Generated automatically — verified document")

    # ---------------------------------------------------------------
    # Layout regions
    # ---------------------------------------------------------------
    content_top = page_height - 45 * mm
    left_x = 20 * mm
    right_x = page_width - 70 * mm   # photo column starts here
    line_height = 10 * mm

    # ---------------------------------------------------------------
    # RIGHT side: passport photo
    # ---------------------------------------------------------------
    photo_w, photo_h = 45 * mm, 55 * mm
    photo_y = content_top - photo_h

    c.setStrokeColor(LINE_COLOR)
    c.setLineWidth(1)
    c.rect(right_x, photo_y, photo_w, photo_h, fill=False, stroke=True)

    if data.photo_path and os.path.exists(data.photo_path):
        try:
            img = ImageReader(data.photo_path)
            c.drawImage(img, right_x, photo_y, width=photo_w, height=photo_h,
                        preserveAspectRatio=True, anchor='c', mask='auto')
        except Exception:
            c.setFont("Helvetica-Oblique", 9)
            c.setFillColor(LABEL_COLOR)
            c.drawCentredString(right_x + photo_w / 2, photo_y + photo_h / 2, "Photo unavailable")
    else:
        c.setFont("Helvetica-Oblique", 9)
        c.setFillColor(LABEL_COLOR)
        c.drawCentredString(right_x + photo_w / 2, photo_y + photo_h / 2, "No Photo")

    c.setFont("Helvetica", 8)
    c.setFillColor(LABEL_COLOR)
    c.drawCentredString(right_x + photo_w / 2, photo_y - 6 * mm, "Passport Photo")

    # ---------------------------------------------------------------
    # LEFT side: passport details
    # ---------------------------------------------------------------
    fields = [
        ("Name", data.name),
        ("Surname", data.surname),
        ("Passport No.", data.passport_number),
        ("Nationality", data.nationality),
        ("Date of Birth", data.date_of_birth.isoformat()),
        ("Gender", data.gender),
        ("Issue Date", data.issue_date.isoformat() if data.issue_date else "N/A"),
        ("Expiry Date", data.expiry_date.isoformat()),
    ]

    y = content_top - 8 * mm
    label_x = left_x
    value_x = left_x + 38 * mm

    for label, value in fields:
        c.setFont("Helvetica-Bold", 11)
        c.setFillColor(LABEL_COLOR)
        c.drawString(label_x, y, f"{label}:")

        c.setFont("Helvetica", 11)
        c.setFillColor(TEXT_COLOR)
        c.drawString(value_x, y, str(value))

        y -= line_height

    # ---------------------------------------------------------------
    # Divider + footer
    # ---------------------------------------------------------------
    divider_y = min(photo_y, y) - 10 * mm
    c.setStrokeColor(LINE_COLOR)
    c.line(left_x, divider_y, page_width - 20 * mm, divider_y)

    c.setFont("Helvetica-Oblique", 8)
    c.setFillColor(LABEL_COLOR)
    c.drawString(left_x, divider_y - 8 * mm,
                 "This report was generated automatically by the Passport Scanning System.")

    c.showPage()
    c.save()

    return output_path

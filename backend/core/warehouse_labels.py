"""One A4 sheet per warehouse QR print job."""
from io import BytesIO

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from .maintenance_pdf import _font


def label_pdf(item, organization_name):
    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=A4)
    canvas.setTitle('QR-наклейка — ' + item.name)
    font = _font()
    center = 38 * mm
    top = A4[1] - 13 * mm

    def caption(text, offset, size):
        width = stringWidth(text, font, size)
        if width > 58 * mm:
            size *= 58 * mm / width
        canvas.setFont(font, size)
        canvas.drawCentredString(center, top - offset * mm, text)

    qr_size = 40 * mm
    qr = Drawing(qr_size, qr_size)
    qr.add(QrCodeWidget(f'LCW1:{item.code}', barWidth=qr_size, barHeight=qr_size, barBorder=4))
    caption(item.name, 0, 10)
    caption(item.article, 5, 8)
    renderPDF.draw(qr, canvas, center - qr_size / 2, top - 48 * mm)
    caption(organization_name, 51, 8)
    caption(str(item.code), 55, 6)
    canvas.setLineWidth(0.5)
    canvas.rect(center - 30 * mm, top - 59 * mm, 60 * mm, 64 * mm)
    canvas.showPage()
    canvas.save()
    buffer.seek(0)
    return buffer

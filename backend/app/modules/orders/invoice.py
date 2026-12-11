"""Invoice PDF generator using ReportLab."""

from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.models import Order, OrderItem
from app.modules.orders.pincode import get_postal_zone


def render_invoice_pdf(order: Order, items: list[OrderItem]) -> bytes:
    """Render an invoice PDF for an order and its line items."""
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4

    y = height - 50
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, y, "KalaSaarthi Artisan Marketplace - Tax Invoice")
    y -= 28

    c.setFont("Helvetica", 10)
    c.drawString(50, y, f"Order Number: {order.order_number}")
    c.drawString(320, y, f"Status: {order.status.upper()}")
    y -= 16
    c.drawString(50, y, f"Date (UTC): {order.created_at.strftime('%Y-%m-%d %H:%M')}")
    y -= 24

    c.setFont("Helvetica-Bold", 11)
    c.drawString(50, y, "Ship To:")
    y -= 15
    c.setFont("Helvetica", 10)
    c.drawString(50, y, f"{order.shipping_name} ({order.shipping_phone})")
    y -= 14
    c.drawString(50, y, order.shipping_address[:90])
    y -= 14
    zone = get_postal_zone(order.shipping_pincode)
    c.drawString(50, y, f"PIN: {order.shipping_pincode} ({zone})")
    y -= 28

    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, y, "Listing ID")
    c.drawString(290, y, "Qty")
    c.drawString(350, y, "Unit (INR)")
    c.drawString(450, y, "Total (INR)")
    y -= 8
    c.line(50, y, width - 50, y)
    y -= 16

    c.setFont("Helvetica", 10)
    for item in items:
        c.drawString(50, y, str(item.listing_id))
        c.drawString(290, y, str(item.quantity))
        c.drawString(350, y, f"{item.unit_price_paise / 100:.2f}")
        c.drawString(450, y, f"{item.line_total_paise / 100:.2f}")
        y -= 16

    y -= 10
    c.line(50, y, width - 50, y)
    y -= 20
    c.setFont("Helvetica-Bold", 12)
    c.drawString(350, y, f"Grand Total: INR {order.total_paise / 100:.2f}")

    c.showPage()
    c.save()
    return buf.getvalue()

"""
orders/pdf_utils.py

Lightweight, dependency-free PDF 1.4 invoice generator.
Writes real, valid, printable GST Tax Invoices per FulfillmentShipment into MEDIA_ROOT
without revealing internal warehouse codes, warehouse IDs, or shelf bins!
"""

from pathlib import Path
from django.conf import settings


def _escape_pdf_text(text):
    return str(text).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_simple_pdf_bytes(lines):
    """Generates a valid single-page PDF 1.4 byte stream containing the given lines."""
    stream_commands = ["BT", "/F1 11 Tf", "50 760 Td", "15 TL"]
    for idx, line in enumerate(lines):
        escaped = _escape_pdf_text(line)
        if idx == 0:
            stream_commands.append(f"({escaped}) Tj")
        else:
            stream_commands.append(f"T* ({escaped}) Tj")
    stream_commands.append("ET")
    stream_content = "\n".join(stream_commands).encode("latin-1", errors="replace")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        f"4 0 obj\n<< /Length {len(stream_content)} >>\nstream\n".encode("latin-1")
        + stream_content
        + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)

    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("latin-1"))

    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode("latin-1")
    )
    return bytes(pdf)


def generate_shipment_invoice_pdf(shipment):
    """
    Renders and saves a GST Tax Invoice PDF for one FulfillmentShipment.
    Strictly hides internal warehouse names/IDs/bin locations (BR-02 & BR-15).
    """
    order = shipment.order
    business = shipment.business
    buyer = order.customer
    ship_addr = order.shipping_address_snapshot or {}
    bill_addr = order.billing_address_snapshot or ship_addr

    lines = [
        f"TAX INVOICE: {shipment.invoice_number}",
        f"Order Ref: {order.order_number}   |   Shipment: {shipment.shipment_number}",
        f"Seller: {business.name}   |   GSTIN: {business.gstin or 'Unregistered'}",
        f"Dispatch State: {shipment.dispatch_state}   |   Place of Supply: {order.delivery_state}",
        "-" * 75,
        f"Customer: {buyer.get_full_name() or buyer.username} ({buyer.email})",
    ]
    if order.customer_tax_id:
        lines.append(f"Buyer GST / Tax ID: {order.customer_tax_id}")
    lines.extend([
        f"Shipping To: {ship_addr.get('street', '')}, {ship_addr.get('city', '')}, {ship_addr.get('state', '')} - {order.delivery_pincode}",
        f"Billing To:  {bill_addr.get('street', '')}, {bill_addr.get('city', '')}, {bill_addr.get('state', '')} - {bill_addr.get('pincode', '')}",
        "-" * 75,
        "Items:",
    ])

    for item in shipment.items.select_related("product").all():
        lines.append(
            f"  {item.product.name} ({item.product.sku}) x{item.quantity} @ INR {item.locked_unit_price} | GST {item.locked_gst_rate}% = INR {item.line_total}"
        )

    lines.extend([
        "-" * 75,
        f"Subtotal (Excl. Tax): INR {shipment.subtotal_amount}",
        f"CGST: INR {shipment.cgst_total}   |   SGST: INR {shipment.sgst_total}   |   IGST: INR {shipment.igst_total}",
        f"Total Tax Added: INR {shipment.tax_amount}   |   Tax-Incl Total: INR {shipment.subtotal_amount + shipment.tax_amount}",
    ])
    if getattr(shipment, "discount_amount", 0) > 0:
        lines.append(f"B2B GST Rebate / Exemption (GSTIN Verified): -INR {shipment.discount_amount}")
    lines.append(f"GRAND SHIPMENT PAYABLE: INR {shipment.total_amount}")

    invoices_dir = Path(settings.MEDIA_ROOT) / "invoices"
    invoices_dir.mkdir(parents=True, exist_ok=True)
    file_name = f"{shipment.shipment_number}.pdf"
    file_path = invoices_dir / file_name
    file_path.write_bytes(build_simple_pdf_bytes(lines))

    return f"{settings.MEDIA_URL}invoices/{file_name}", "\n".join(lines)

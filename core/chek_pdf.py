"""The receipt's HTML as an 80 mm PDF, as tall as its text. Drawn with Qt, which
the app already has, so a receipt needs no extra package."""
from __future__ import annotations

import os
from pathlib import Path

_WIDTH_MM = 80.0
_MARGIN_MM = 4.0
_PT = 72.0 / 25.4          # points in a millimetre


def make_document(html: str, width_pt: float):
    from PyQt6.QtGui import QFont, QTextDocument

    doc = QTextDocument()
    font = QFont("Segoe UI")
    font.setPixelSize(10)          # document units are points here
    doc.setDefaultFont(font)
    doc.setDocumentMargin(0)
    # Qt turns "pt" into screen pixels (96 per inch); the page counts points.
    import re
    doc.setHtml(re.sub(r"font-size:(\d+)pt", r"font-size:\1px", html))
    doc.setTextWidth(width_pt)
    return doc


def write_pdf(html: str, path: Path) -> None:
    """Write to a temp file and swap it in, so a half-written receipt never stays."""
    from PyQt6.QtCore import QMarginsF, QSizeF
    from PyQt6.QtGui import QPageSize, QPainter, QPdfWriter

    inner = (_WIDTH_MM - 2 * _MARGIN_MM) * _PT
    doc = make_document(html, inner)
    height_mm = doc.size().height() / _PT + 2 * _MARGIN_MM + 2

    tmp = path.with_name(path.stem + ".tmp")
    writer = QPdfWriter(str(tmp))
    writer.setResolution(300)
    writer.setPageSize(QPageSize(QSizeF(_WIDTH_MM, height_mm), QPageSize.Unit.Millimeter,
                                 "chek", QPageSize.SizeMatchPolicy.ExactMatch))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0))
    painter = QPainter()
    if not painter.begin(writer):
        raise OSError(f"{tmp} faylini yozib bo'lmadi")
    try:
        k = 300 / 72.0
        painter.scale(k, k)
        painter.translate(_MARGIN_MM * _PT, _MARGIN_MM * _PT)
        doc.drawContents(painter)
    finally:
        painter.end()
    del writer                      # Windows: release the file before the swap
    try:
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def print_html(html: str, printer) -> None:
    """Draw the receipt at the top of the printer's page, 72 mm wide at most
    (the whole width of a receipt printer, a narrow column on A4)."""
    from PyQt6.QtGui import QPainter

    k = printer.resolution() / 72.0
    page = printer.pageRect(printer.Unit.Point)
    width = min(page.width(), (_WIDTH_MM - 2 * _MARGIN_MM) * _PT)
    doc = make_document(html, width)
    painter = QPainter()
    if not painter.begin(printer):
        raise OSError("Printer javob bermadi")
    try:
        painter.scale(k, k)
        from PyQt6.QtCore import QRectF
        y, total, high = 0.0, doc.size().height(), max(page.height(), 72.0)
        while True:
            painter.save()
            painter.translate(0, -y)
            doc.drawContents(painter, QRectF(0, y, width, high))
            painter.restore()
            y += high
            if y >= total:
                break
            printer.newPage()
    finally:
        painter.end()

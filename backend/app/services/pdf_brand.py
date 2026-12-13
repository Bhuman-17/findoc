"""FinDoc brand header for exported PDFs (P2): logo Option 3 "f + trend" and the Fin/Doc wordmark.

Drawn with ReportLab vector primitives from the same 64-unit drawing as the web logo, so no image file
ships with the app. Use as `onFirstPage` / `onLaterPages` with a top margin of at least HEADER_SPACE.
"""
from __future__ import annotations

HEADER_SPACE = 64
TEAL_LIGHT = "#0F766E"      # "Doc" on a light page (the web uses #5EEAD4 on dark)
INK = "#0F1B2D"


def draw_mark(c, x: float, y: float, size: float) -> None:
    """The 64x64 logo with its bottom-left corner at (x, y), scaled to `size` points."""
    from reportlab.lib.colors import HexColor
    s = size / 64.0
    fy = lambda v: y + (64 - v) * s           # SVG y grows down; PDF y grows up
    fx = lambda v: x + v * s
    c.saveState()
    c.setFillColor(HexColor("#0B1424"))
    c.roundRect(x, y, size, size, 16 * s, stroke=0, fill=1)
    c.setLineCap(1)
    c.setLineJoin(1)
    # The f: a stem with a rounded hook (M27 52 V24 C27 17 31 13 38 13 H42).
    c.setStrokeColor(HexColor("#FFFFFF"))
    c.setLineWidth(7 * s)
    p = c.beginPath()
    p.moveTo(fx(27), fy(52)); p.lineTo(fx(27), fy(24))
    p.curveTo(fx(27), fy(17), fx(31), fy(13), fx(38), fy(13)); p.lineTo(fx(42), fy(13))
    c.drawPath(p, stroke=1, fill=0)
    # The crossbar is a rising trend line with an arrow head.
    c.setStrokeColor(HexColor("#2DD4BF"))
    c.setLineWidth(4.5 * s)
    p = c.beginPath()
    p.moveTo(fx(15), fy(38)); p.lineTo(fx(25), fy(33)); p.lineTo(fx(33), fy(36)); p.lineTo(fx(47), fy(25))
    c.drawPath(p, stroke=1, fill=0)
    p = c.beginPath()
    p.moveTo(fx(40), fy(24)); p.lineTo(fx(48), fy(24)); p.lineTo(fx(48), fy(32))
    c.drawPath(p, stroke=1, fill=0)
    c.restoreState()


def draw_header(c, doc, subtitle: str = "") -> None:
    """Logo + wordmark at the top left of each page, with an optional right-aligned subtitle."""
    from reportlab.lib.colors import HexColor
    width, height = doc.pagesize
    left, top = doc.leftMargin, height - 22
    c.saveState()
    draw_mark(c, left, top - 22, 22)
    c.setFont("Helvetica-Bold", 14)
    c.setFillColor(HexColor(INK))
    c.drawString(left + 30, top - 16, "Fin")
    c.setFillColor(HexColor(TEAL_LIGHT))
    c.drawString(left + 30 + c.stringWidth("Fin", "Helvetica-Bold", 14), top - 16, "Doc")
    if subtitle:
        c.setFont("Helvetica", 8.5)
        c.setFillColor(HexColor("#5B6B82"))
        c.drawRightString(width - doc.rightMargin, top - 15, subtitle[:90])
    c.setStrokeColor(HexColor("#E2E8F0"))
    c.setLineWidth(0.6)
    c.line(left, top - 30, width - doc.rightMargin, top - 30)
    c.restoreState()


def header(subtitle: str = ""):
    """A page callback for SimpleDocTemplate.build(onFirstPage=..., onLaterPages=...)."""
    return lambda c, doc: draw_header(c, doc, subtitle)

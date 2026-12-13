"""Phase 3 gate fixtures (MASTER RUN 4): three small synthetic PDFs, clearly marked as synthetic test data.

(a) Northwind_Foods_Q2_FY27_results.pdf — quarterly results with a segment revenue table (two periods) and EBITDA lines.
(b) Northwind_Investment_Policy.pdf — a short investment policy with numeric caps and minimums.
(c) Northwind_Revenue_Chart.pdf — one page whose data is only a bar-chart image with value labels.
Written to evaluation/ui/v1/phase3/fixtures/.
"""
from __future__ import annotations

import io
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "evaluation" / "ui" / "v1" / "phase3" / "fixtures"
NOTE = "Synthetic test document for FinDoc QA. Not a real company. Not investment advice."


def _table(page, x, y, rows, widths, fs=10):
    import pymupdf
    h = 20
    for r, row in enumerate(rows):
        cx = x
        for c, cell in enumerate(row):
            rect = pymupdf.Rect(cx, y + r * h, cx + widths[c], y + (r + 1) * h)
            page.draw_rect(rect, color=(0.6, 0.6, 0.6), width=0.6)
            text = str(cell)
            tx = cx + 5 if c == 0 else cx + widths[c] - 5 - pymupdf.get_text_length(text, fontname="helv", fontsize=fs)
            page.insert_text((tx, y + r * h + 14), text, fontsize=fs, fontname="hebo" if r == 0 else "helv")
            cx += widths[c]
    return y + len(rows) * h


def results(path: Path):
    import pymupdf
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((50, 60), "Northwind Foods Limited", fontsize=18, fontname="hebo")
    p.insert_text((50, 84), "Unaudited results for the quarter ended 30 September 2026 (Q2 FY27)", fontsize=11)
    p.insert_text((50, 102), NOTE, fontsize=8, color=(0.4, 0.4, 0.4))
    p.insert_text((50, 140), "Highlights", fontsize=13, fontname="hebo")
    p.insert_text((50, 160), "Revenue from operations rose 13.1% to Rs 2,860 crore. EBITDA was Rs 486 crore and the EBITDA", fontsize=10)
    p.insert_text((50, 174), "margin was 17.0% (Q2 FY26: 16.2%). Net profit was Rs 301 crore.", fontsize=10)
    p.insert_text((50, 212), "Consolidated summary (Rs crore)", fontsize=12, fontname="hebo")
    _table(p, 50, 222, [["Particulars", "Q2 FY27", "Q2 FY26"], ["Revenue from operations", "2,860", "2,528"], ["EBITDA", "486", "410"],
                        ["EBITDA margin (%)", "17.0", "16.2"], ["Net profit", "301", "262"]], [240, 110, 110])
    p2 = doc.new_page()
    p2.insert_text((50, 60), "Segment revenue (Rs crore)", fontsize=12, fontname="hebo")
    _table(p2, 50, 72, [["Segment", "Q2 FY27", "Q2 FY26"], ["Packaged foods", "1,240", "1,060"], ["Beverages", "820", "760"],
                        ["Dairy", "540", "468"], ["Exports", "260", "240"], ["Total", "2,860", "2,528"]], [240, 110, 110])
    p2.insert_text((50, 230), "Packaged foods grew fastest, helped by new product launches.", fontsize=10)
    p2.insert_text((50, 260), NOTE, fontsize=8, color=(0.4, 0.4, 0.4))
    doc.save(str(path))


def policy(path: Path):
    import pymupdf
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((50, 60), "Northwind Family Office - Investment Policy", fontsize=16, fontname="hebo")
    p.insert_text((50, 80), NOTE, fontsize=8, color=(0.4, 0.4, 0.4))
    p.insert_text((50, 116), "1. Portfolio limits", fontsize=12, fontname="hebo")
    lines = ["- Single stock limit: no single stock may exceed 8% of the portfolio.",
             "- Sector limit: exposure to any one sector must not exceed 25% of the portfolio.",
             "- Small-cap cap: small-cap companies are capped at 15% of the portfolio.",
             "- International cap: overseas assets must not exceed 20% of the portfolio.",
             "- Cash buffer: keep at least 5% of the portfolio in cash or liquid funds.",
             "- Debt floor: a minimum of 30% of the portfolio must be in high-grade debt.",
             "2. Review",
             "- The portfolio is reviewed every quarter by the investment committee.",
             "- Any breach must be reported within 2 business days and corrected within 30 days."]
    y = 136
    for line in lines:
        p.insert_text((50, y), line, fontsize=11 if not line[0].isdigit() else 12, fontname="hebo" if line[0].isdigit() else "helv")
        y += 22
    doc.save(str(path))


def chart(path: Path):
    import pymupdf
    from PIL import Image, ImageDraw, ImageFont
    vals = [("Q3 FY26", 2410), ("Q4 FY26", 2575), ("Q1 FY27", 2690), ("Q2 FY27", 2860)]
    img = Image.new("RGB", (1200, 760), "white")
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 30); small = ImageFont.truetype("arial.ttf", 26)
    except OSError:
        font = small = ImageFont.load_default()
    d.text((60, 30), "Northwind Foods — Revenue by quarter (Rs crore)", fill="black", font=font)
    base, top = 660, 140
    for i, (label, v) in enumerate(vals):
        h = int((v - 2000) / 1000 * (base - top))
        x = 130 + i * 260
        d.rectangle([x, base - h, x + 150, base], fill=(46, 112, 210))
        d.text((x + 20, base - h - 40), f"{v:,}", fill="black", font=small)
        d.text((x + 10, base + 15), label, fill="black", font=small)
    d.line([100, base, 1150, base], fill="black", width=3)
    buf = io.BytesIO(); img.save(buf, format="PNG")
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((50, 60), "Northwind Foods - investor presentation extract", fontsize=14, fontname="hebo")
    p.insert_text((50, 78), NOTE, fontsize=8, color=(0.4, 0.4, 0.4))
    p.insert_image(pymupdf.Rect(50, 100, 545, 413), stream=buf.getvalue())
    p.insert_text((50, 440), "Quarterly revenue trend, as shown in the chart above.", fontsize=10)
    doc.save(str(path))


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    results(OUT / "Northwind_Foods_Q2_FY27_results.pdf")
    policy(OUT / "Northwind_Investment_Policy.pdf")
    chart(OUT / "Northwind_Revenue_Chart.pdf")
    print("wrote", sorted(p.name for p in OUT.glob("*.pdf")))

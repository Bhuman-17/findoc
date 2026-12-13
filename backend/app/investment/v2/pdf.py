"""Board v2 memo as a PDF (P5.4): the same memo contract the screen renders, with the FinDoc brand header."""
from __future__ import annotations

from io import BytesIO
from xml.sax.saxutils import escape


def render(memo: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from app.services.pdf_brand import HEADER_SPACE, header
    from app.investment.v2.memo import rupees

    st = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=st["BodyText"], fontSize=9.5, leading=13)
    small = ParagraphStyle("s", parent=body, fontSize=8, leading=10.5, textColor=colors.HexColor("#4A5B73"))
    h2 = ParagraphStyle("h2", parent=st["Heading2"], fontSize=12.5, spaceBefore=10, spaceAfter=4)
    P = lambda t, s=body: Paragraph(escape(str(t)), s)
    story = [Paragraph(escape(memo.get("title") or "Investment Board memo"), st["Title"]),
             P(memo.get("subtitle") or "", small), Spacer(1, 8),
             Paragraph(f"<b>{escape(memo.get('view_label') or '')}</b>", body), P(memo.get("answer") or ""), Spacer(1, 6)]

    def table(rows, widths=None):
        t = Table(rows, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "Helvetica", 8.5), ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8.5),
                               ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF3FA")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#DCE3EE"))]))
        return t

    if memo.get("mix"):
        story += [Paragraph("Suggested mix", h2),
                  table([["Holding", "Share", "Amount"]] + [[m["label"], f"{m['pct']:.1f}%", f"₹{m['inr']:,.0f}" if m.get("inr") is not None else "—"] for m in memo["mix"]])]
    if memo.get("kpis"):
        story += [Paragraph("Key numbers", h2), table([["Measure", "Value", "Note"]] + [[k["label"], k["value"], k.get("sub") or ""] for k in memo["kpis"]])]
    o = memo.get("outcome_range")
    if o:
        story += [Paragraph(f"What could {rupees(o['amount'])} become in {o['years']:g} years?", h2),
                  table([["Bad case", "Typical", "Good case"], [rupees(o["bad"]), rupees(o["typical"]), rupees(o["good"])]]),
                  P("Not a forecast. " + o.get("method", ""), small)]
    if memo.get("scorecard"):
        heads = ["Company", "Growth", "Profitability", "Valuation", "Momentum", "Risk"]
        rows = [heads] + [[r["company"]] + [Paragraph(f"<b>{c['rating']}</b><br/>{escape(c['number'])}", small)
                                            for c in (r["cells"][k] for k in ("growth", "profitability", "valuation", "momentum", "risk"))]
                          for r in memo["scorecard"]]
        story += [Paragraph("Scorecard", h2), table(rows)]
    for title, key in (("Why this view", "why"), ("Main risks", "risks"), ("What would change the view", "would_change")):
        if memo.get(key):
            story += [Paragraph(title, h2)] + [P("• " + t) for t in memo[key]]
    if memo.get("checks"):
        story += [Paragraph("Checks", h2)] + [P(("Passed: " if c["passed"] else "Flag: ") + f"{c['rule']} — {c['value']}") for c in memo["checks"]]
    if memo.get("news"):
        story += [Paragraph("News that matters", h2)] + [P(f"{n.get('date') or 'undated'} · {n.get('publisher') or ''} · {n['headline']}"
                                                          + (f" — {n['why_it_matters']}" if n.get("why_it_matters") else "")) for n in memo["news"]]
    if memo.get("report_facts"):
        story += [Paragraph("From your report", h2)] + [P(f"{f['text']} (p. {f['page']})") for f in memo["report_facts"]]
    story += [Paragraph("Who worked on this", h2), P(", ".join(a["name"] for a in memo.get("agents_used") or [])),
              P("Skills used: " + ", ".join(memo.get("skills_used") or []), small)]
    if memo.get("sources"):
        story += [Paragraph("Sources", h2)] + [P(f"{s.get('title')} {('· ' + str(s['as_of'])) if s.get('as_of') else ''} {s.get('url') or ''}", small) for s in memo["sources"]]
    if memo.get("limits"):
        story += [Paragraph("Limits", h2)] + [P("• " + l, small) for l in memo["limits"]]
    story += [Spacer(1, 10), P(memo.get("disclaimer") or "", small)]
    buf = BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=HEADER_SPACE, bottomMargin=36,
                      title="FinDoc Investment Board memo").build(story, onFirstPage=header("Investment Board memo"),
                                                                    onLaterPages=header("Investment Board memo"))
    return buf.getvalue()

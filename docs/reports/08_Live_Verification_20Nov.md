# Live verification — 20 November 2026

What was checked on the live site after the v1.0.1 deployment (API and web at `8c0a536`), how, and what it does and does not prove. Full defect table: [09_Audit_and_Final_Report_20Nov](09_Audit_and_Final_Report_20Nov.md).

## Method

- Production: web `findoc-sooty.vercel.app`, API `findoc-api-vjie.onrender.com` (`/api/live` → `"commit":"8c0a536"` at 11:18 IST).
- Accounts: Analyst (user A), Reviewer (user B), Admin — test accounts referenced only by environment-variable name; no credential is in any document.
- Questions and **expected answers were written from the PDF text before testing**. Physical PDF pages are cited.
- Questions were asked through the same API the website uses (`/api/query/stream`), with "Selected only" scope unless stated; the dashboards were checked in Chrome at 1440 px and 390 px.
- Paid spend for all live runs that day: about USD 0.13 (token estimate at gpt-5-mini list prices).

## Results

| Set | Before the fixes (v1.0 API, `e857c2a`) | After (v1.0.1, `8c0a536`) |
|---|---|---|
| Tata Consumer Products Q1 FY27 + Q2 FY26, policy 02, cross-report (26 questions) | 7 / 26 | **25 / 26** (one PARTIAL: absent dividend refused with different wording) |
| Reliance Industries Q2 FY25 media release, 44 pages (15 questions) | 1 / 15 | **13 / 15** (net margin returned the reported 7.4% instead of the calculated ≈7.5% — PARTIAL; RIL vs Tata growth compare — FAIL, A-16) |
| Policy questions (3) | 0 / 3 (boundary refusal) | **3 / 3** |

Examples verified with the right page: Tata MD & CEO Sunil D'Souza (p.3); Starbucks 498 stores (p.3); 14 new launches (p.2); consolidated turnover ₹20,290 cr (p.4); RIL gross revenue ₹258,027 cr, +0.8% (p.1); EBITDA ₹43,934 cr, margin 17.0%; net debt ₹116,438 cr, 0.66x; Jio ARPU ₹195.1, +7.4%; why O2C EBITDA fell (−23.7%, weaker fuel cracks, p.13/p.2).

**Ask, memory and Board**

| Check | Result |
|---|---|
| Greeting | PASS |
| SIP chain: SIP → elaborate → ₹5,000 → 10 years → 10% step-up, greeting in between | PASS (follow-ups stay on SIP; state is server-side) |
| "How did Tata Consumer Products perform in Q1 FY27?" and "what about its margins?" | PASS — answered from the report, not a share-price chart |
| Two facts in one memory sentence; new chat reuses the saved profile; forget | PASS |
| Past-chat recall lists only the user's own chats | PASS |
| User B: empty memory, cannot read user A's profile or chats | PASS |
| "I want to invest in Jio Platforms" → unlisted, parent RIL, cites the owned RIL report | PASS |
| Live quote (Reliance) via MCP | PASS |
| Investment Board run | qualified ("limited") memo in 47 s |
| Report dashboards (Tata ×2, RIL) at 1440 / 390 px | render with page chips, 0 console errors, no horizontal scroll; authenticated reload 0.97–1.34 s |

## Honest scope statement

Verified live: **text-based results releases, investor presentations and policy documents up to 150 pages / 25 MB**, for factual questions with page citations (people, dates, counts, brands, quotes, headline financials with stated growth, segment figures, reasons, simple cross-report changes).

**Not yet validated live:** scanned (image-only) PDFs, spreadsheets and image uploads (unit-tested only), full annual reports (above the 150-page limit; upload the statements section), non-INR filings, documents covering several companies, and comparisons between companies when one report has no stored growth metric (A-16). The retrieval precision effect of the 20 Nov single-report change (A-12) has not been re-measured. See [11_Known_Limitations_and_Roadmap](../11_Known_Limitations_and_Roadmap.md).

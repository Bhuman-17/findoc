# Phase 3 gate answers (local)

## Northwind_Foods_Q2_FY27_results.pdf
Parser: LlamaParse · tables found: 2 · chart images read: 0 · table rows stored: 9

**Q: Rank the segments by revenue** — route SQL, 0.68 s, pages [2], cards ['exact'] EXACT · calculated from table rows

> Packaged foods is the largest at 1,240 ₹ cr (43.4% of the total), followed by Beverages, Dairy.
> 
> 1. Packaged foods: 1,240 ₹ cr (43.4%)
> 2. Beverages: 820 ₹ cr (28.7%)
> 3. Dairy: 540 ₹ cr (18.9%)
> 4. Exports: 260 ₹ cr (9.1%)
> 
> Source: "Segment revenue (Rs crore)", page 2 [table-ba5f38fb6bcc0972cb75-p2-t1].

**Q: What was EBITDA margin?** — route SQL, 1.49 s, pages [1], cards [] 

> The structured database returned: **Q2 FY2026 EBITDA = Rs 410 crore**; **Q2 FY2026 EBITDA Margin = 16.20%**; **Q2 FY2027 EBITDA = Rs 486 crore**; **Q2 FY2027 EBITDA Margin = 17.00%**.

**Q: Give me a visual that explains growth** — route SQL, 0.37 s, pages [2], cards ['chart'] 

> Packaged foods grew fastest (+17.0%, Q2 FY26 → Q2 FY27).
> 
> Values (Q2 FY27): Packaged foods: 1,240 ₹ cr; Beverages: 820 ₹ cr; Dairy: 540 ₹ cr; Exports: 260 ₹ cr.
> 
> Chart: "Segment revenue (Rs crore)", page 2 [table-ba5f38fb6bcc0972cb75-p2-t1].

## Northwind_Investment_Policy.pdf
Parser: LlamaParse · tables found: 0 · chart images read: 0 · table rows stored: 0

**Q: List the limits from strictest to loosest** — route RAG, 2.21 s, pages [1], cards ['exact'] QUOTED · sorted from the policy pages

> The policy's limits, strictest first (a lower cap or a higher minimum is stricter):
> 
> 1. Single stock limit: no single stock may exceed 8% of the portfolio. [S1] — Do not go above 8% here; more than that breaks the policy.
> 2. Small-cap cap: small-cap companies are capped at 15% of the portfolio. [S1] — Do not go above 15% here; more than that breaks the policy.
> 3. International cap: overseas assets must not exceed 20% of the portfolio. [S1] — Do not go above 20% here; more than that breaks the policy.
> 4. Sector limit: exposure to any one sector must not exceed 25% of the portfolio. [S1] — Do not go above 25% here; more than that breaks the policy.
> 5. Debt floor: a minimum of 30% of the portfolio must be in high-grade debt. [S1] — Keep at least 30% for this; less than that breaks the policy.
> 6. Cash buffer: keep at least 5% of the portfolio in cash or liquid funds. [S1] — Keep at least 5% for this; less than that breaks the policy.

## Northwind_Revenue_Chart.pdf
Parser: LlamaParse · tables found: 2 · chart images read: 1 · table rows stored: 4

**Q: What revenue values does the chart show for each quarter?** — route SQL, 0.36 s, pages [1], cards ['chart'] 

> Q2 FY27 is the largest (2,860 ₹ cr).
> 
> Values (Revenue (Rs crore)): Q3 FY26: 2,410 ₹ cr; Q4 FY26: 2,575 ₹ cr; Q1 FY27: 2,690 ₹ cr; Q2 FY27: 2,860 ₹ cr.
> 
> Chart: "Northwind Foods — Revenue by quarter (Rs crore)", page 1 [table-68165f75199d9b0b26f7-p1-t1].

**Q: Show a chart of revenue by quarter** — route SQL, 0.38 s, pages [1], cards ['chart'] 

> Q2 FY27 is the largest (2,860 ₹ cr).
> 
> Values (Revenue (Rs crore)): Q3 FY26: 2,410 ₹ cr; Q4 FY26: 2,575 ₹ cr; Q1 FY27: 2,690 ₹ cr; Q2 FY27: 2,860 ₹ cr.
> 
> Chart: "Northwind Foods — Revenue by quarter (Rs crore)", page 1 [table-68165f75199d9b0b26f7-p1-t1].


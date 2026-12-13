# v1 screens vs the approved designs (Phase 1 gate, MASTER RUN 4)

Screenshots: `*-1440.png` and `*-390.png` in this folder, taken locally (local sign-in, local PostgreSQL + pgvector) with
`scripts/e2e/v1_shots.mjs`; results per screen in `results.json`. All 26 screens: 0 page errors, 0 px sideways overflow.
Design reference: the v1 design screens (not included in this submission).

## Intentional differences

| Screen | Difference | Why |
|---|---|---|
| All | Fin assistant button stays in the bottom-right corner. | Existing feature; not in the mockups. |
| All | Placeholders `[x]` show real values, or are hidden when the value is unknown (never 0). | Design rule. |
| Ask FinDoc | Without a selected report, a small scope picker (Smart Context / Selected Only / Compare / All) replaces the "Using: … ✕" chip. | The chip needs one document; the picker keeps the other scopes. |
| Ask FinDoc | The chart answer card appears only when the backend returns a chart. | The chart builder skill is Phase 3.1. |
| Investment Board | "Advanced setup" (collapsed) under the question box. | Keeps the existing choose-reports / holdings / risk options. |
| Investment Board | Key numbers are past yearly return, worst past fall, policy checks passed, value after N years. | The memo has no forecast return range; it shows only its own figures. |
| Investment Board | Second card says "What would change the view" when the memo has no next steps. | It shows what the memo actually contains. |
| Investment Board | The existing outcome range, scorecard, charts, checks and news remain below the risks. | Kept the existing analysis. |
| Portfolio check-up | Health card keeps the existing four tiles (diversification, risk fit, policy check, vs Nifty), plus a "vs last check" chip. | "Visuals as they exist now". |
| Compare companies | Each slot uses chips (From My reports / Paste PDF link / Use public data / Upload report) instead of one drop-down. | The existing three input modes, plus the design's actions. |
| Compare companies | Scorecard (radar) and face-off are stacked full width. | Values were clipped side by side inside the 70 % column. |
| My reports | "Tables found" and "charts read from images" counts are hidden. | They come from Phase 2.1 / 2.2; unknown is never shown as 0. |
| My reports | "Reading n %" shows only for the upload started from the old upload flow; the add-document dialog's uploads appear when ready. | Known gap, recorded in QA_STATUS. |
| My reports | No Pinned charts, Segments ranked, Revenue trend, Choose metrics or "vs last year" toggle yet. | Phase 3.1 / 3.2 make these dynamic. |
| My reports (policy) | Key limits are listed as written in the policy, not sorted strictest first; no "What it means for you" yet. | Phase 3.2. |
| Admin console | No "Open in Langfuse" or "Re-run (cached)" buttons. | Re-run is done by `slo_report.py`; the scorecard reads only its JSON. |

## Accessibility basics

- Every visible control has an accessible name, except three buttons that the checker flags inside the collapsed Board "Advanced setup" ("Use company", "Start the analysis", "Delete all inactive plans"). They have visible text labels; the checker reads no text while the section is collapsed, so these are false positives.
- Keyboard (history panel, checked on Compare): search → Tab → item → Enter opens it → Tab → ⋯ (aria-label "More actions for …") → Enter opens the menu (Rename / Pin to top / Download PDF / Delete) → Tab moves inside the menu → Escape closes it.
- Focus is visible (2 px outline on v1 controls). Tabs use arrow keys. The phone history sheet closes with Escape.
- No motion when "reduce motion" is on (CSS and chart defaults).

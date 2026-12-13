"""Judge set v2 (MASTER RUN 4, 2.8): 50 dev cases + 10 held-out cases for the live LLM judge.

- dev: the 25 policy / hybrid cases of capstone_50.v1 unchanged, plus 25 new single-page policy questions that cover
  sections the first 25 never touched (29 policy pages; the first 25 cited only 10 of them).
- heldout: 10 more questions on other sections. They are never used while changing the app; the SLO report runs them
  only with --heldout and shows them in their own column, so tuning to the dev set shows up as a dev / held-out gap.
Each new reference answer is copied from the cited page, and each reference pins (policy, physical page) with the page
text, verified against the policy hashes. Writes evaluation/datasets/judge_set.v2.json.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
TARGET = ROOT / "evaluation" / "datasets" / "judge_set.v2.json"
BASE = ROOT / "evaluation" / "datasets" / "capstone_50.v1.json"

# (policy, page, question, reference answer copied from the page)
DEV = [
    (1, 1, "What is the maximum share of total portfolio value that any single asset class may hold?", "No single asset class may exceed 40% of total portfolio value."),
    (1, 1, "What combined cap applies to real estate, commodities and hedge funds?", "Combined alternatives are capped at 15% of total portfolio value."),
    (1, 1, "When is an explicit FX hedging policy required for non-base currency exposure?", "Non-base currency exposure should not exceed 30% without an explicit FX hedging policy."),
    (1, 1, "What equity and fixed income ranges does the Balanced Growth strategy target?", "Balanced Growth: 55–65% equity, 25–35% fixed income, 10% alternatives, 0–5% cash; Medium-High risk."),
    (1, 3, "What maximum allocation, risk flag score and monitoring frequency apply to the Technology sector?", "Technology: max 25%, risk flag at risk score > 65, monitored monthly."),
    (1, 3, "What Sharpe ratio targets apply to low, medium and high risk portfolios?", "Sharpe ratio targets: ≥ 0.6 low, ≥ 0.8 medium, ≥ 1.0 high."),
    (1, 4, "What happens when the VIX rises above 30 or a drawdown exceeds 10%?", "Market event trigger: emergency rebalance review, CIO approval, within 24 hours."),
    (1, 4, "What liquidity requirement applies to a long-term investment horizon of 5–15 years?", "Long-term (5–15 years): equity and real assets, lower liquidity (T+30), aggressive growth strategy."),
    (1, 5, "What approval authority does the Investment Committee have?", "The Investment Committee approves decisions below $50M and reports to the Board."),
    (2, 1, "How is equity risk measured in the market risk definitions?", "Equity risk: beta and volatility, measured with historical VaR (95%, 1-day), scored 0–100."),
    (2, 2, "What is the minimum Liquidity Coverage Ratio and what happens if it is breached?", "LCR must stay above 100% at all times; a breach triggers immediate notification."),
    (2, 2, "What VaR limit applies to a medium risk portfolio and when does it escalate?", "Medium risk VaR (95%, 1-day) limit 1.0%; escalates when exceeded 2 days in a row."),
    (2, 3, "What shocks does the GFC 2008 replay stress scenario apply?", "GFC 2008 replay: equity −40%, credit +500bps, rates −200bps; monthly; breach action reduce equity 10%."),
    (2, 3, "What immediate action and SLA apply when escalation_flag is TRUE in the database?", "Severity High: halt new investment decisions, escalate to Risk Manager + CRO within 24 hours."),
    (2, 4, "How often is the Portfolio Risk Summary produced and who receives it?", "Weekly, owned by the Risk Manager, sent to the Investment Committee (all exposure limits vs actuals)."),
    (3, 1, "Which regulation applies to India-domiciled portfolios and how often is it reviewed?", "SEBI Regulations: disclosure norms and insider trading prevention, reviewed monthly."),
    (3, 2, "At what equity holding level do public disclosure obligations start?", "Equity holdings reaching or exceeding 5% in any listed company trigger public disclosure."),
    (3, 3, "Who must approve investment decisions between $10M and $50M, and within what SLA?", "Senior level: PM + Risk Manager + Investment Committee, full investment memo, 48 hours."),
    (3, 3, "How quickly must an AML/KYC failure be notified to the regulator?", "AML/KYC failure is Critical: freeze account, suspend trading, regulator notified within 2 hours."),
    (3, 4, "How often is the System Integrity Review of AI query routing carried out, and by whom?", "Quarterly, by Technology + Risk, producing a technical compliance report."),
    (4, 1, "What VIX levels mark the risk-on and risk-off volatility regimes?", "VIX < 20 is risk-on (bullish); VIX > 30 is risk-off (bearish)."),
    (4, 3, "What probability and recommended action does the guide give for the Stagflation scenario?", "Stagflation: 20% probability; equity −15%, bonds −10%; add real assets and commodities."),
    (5, 2, "What tracking error limit applies to a Balanced Fund benchmark?", "Balanced Fund (Medium): 60/40 MSCI World / Barclays benchmark, tracking error < 5%."),
    (5, 3, "What are the drawdown warning and breach thresholds for Medium Risk portfolios?", "Medium Risk: warning 5%, breach 8%, recovery within 120 days; rebalance, risk review, committee notified."),
    (6, 3, "What minimum leverage ratio does the Basel III summary list?", "Leverage Ratio ≥ 3% (Tier 1 capital / total exposure), monitored quarterly."),
]
HELDOUT = [
    (2, 2, "What per-issuer limit and portfolio cap apply to lower investment grade (BBB) credit?", "Tier 2 lower IG (BBB+ to BBB-): 4% per issuer, up to 25% of the portfolio, monitored monthly."),
    (3, 2, "How long must Regulatory Capital Reports be retained?", "Regulatory Capital Report: quarterly, structured XML/XBRL, retained 10 years."),
    (4, 4, "What minimum Governance pillar ESG score is required?", "Governance (G) minimum 50/100."),
    (5, 1, "What Calmar ratio target applies to high risk portfolios?", "Calmar ratio target ≥ 1.0 for high risk portfolios, reviewed quarterly."),
    (5, 3, "What happens after a Volatility Spike alert?", "30-day vol 50% above average: risk score auto-adjusted upward; PM notified within 2 hours."),
    (6, 2, "What output floor does Basel IV set for internal model RWA?", "Internal model RWA must be at least 72.5% of standardised approach RWA (Basel IV, 2025)."),
    (6, 1, "What capital conservation buffer does Basel III require?", "Conservation buffer: an additional 2.5% of CET1 above the minimum."),
    (7, 1, "What weight does market volatility carry in the composite risk score?", "Market volatility weight 30% (max score 30)."),
    (7, 3, "What daily score change triggers enhanced due diligence?", "Two consecutive daily risk score increases of more than 10 points."),
    (1, 4, "Who handles a risk breach rebalance and within what SLA?", "Risk breach: reduce exposure to the limit; Risk Manager; 48 hours."),
]


def build() -> dict:
    from app.data.capstone import POLICY_HASHES
    import pymupdf
    policies = sorted((ROOT / "data" / "capstone" / "policies").glob("*.pdf"))
    pages = {}
    for n, (path, sha) in enumerate(zip(policies, POLICY_HASHES, strict=True), 1):
        if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            raise ValueError("Policy source changed")
        with pymupdf.open(path) as pdf:
            for no, page in enumerate(pdf, 1):
                pages[n, no] = page.get_text()
    base = json.loads(BASE.read_text(encoding="utf-8"))
    dev = [{**c, "split": "dev", "origin": "capstone_50.v1"} for c in base["items"] if c["category"] in ("policy", "hybrid")]

    def item(prefix, i, split, doc, page, question, reference):
        if not pages.get((doc, page)):
            raise ValueError(f"No page {doc}/{page}")
        return {"id": f"{prefix}{i:02d}", "category": "policy", "split": split, "question": question, "query_type": "policy",
                "risk_level": "Standard", "requested_mode": "RAG", "expected_retrieval_mode": "RAG", "expected_escalation": False,
                "multi_agent_required": False, "reference_answer": reference, "origin": "judge_set.v2",
                "references": [{"document_id": f"capstone-policy-{doc:02d}", "physical_page": page, "source_excerpt": pages[doc, page][:5000]}]}
    dev += [item("J", i, "dev", *row) for i, row in enumerate(DEV, 1)]
    held = [item("X", i, "heldout", *row) for i, row in enumerate(HELDOUT, 1)]
    questions = [c["question"].lower() for c in dev + held]
    if len(set(questions)) != len(questions):
        raise ValueError("Duplicate question")
    return {"version": "judge-set/2.0.0", "dev_cases": len(dev), "heldout_cases": len(held),
            "rule": "Held-out cases are never used while changing the app; report them separately.",
            "items": dev + held}


if __name__ == "__main__":
    data = build()
    TARGET.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {TARGET.relative_to(ROOT)}: {data['dev_cases']} dev + {data['heldout_cases']} held-out")

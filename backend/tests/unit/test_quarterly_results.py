"""Company results (design v2 p6): quarters only from the user's own filings, cited (offline)."""
from types import SimpleNamespace as Row

from app.data import quarterly_results as qr


def _row(name, value, period, unit="INR", page=1, scope="consolidated", segment="company-level"):
    return Row(metric_name=name, raw_value=value, unit=unit, source_page=page,
               metadata_json={"period": period, "scope": scope, "segment": segment})


def test_quarters_from_reported_rows_in_crore_with_pages():
    rows = [_row("Total Revenue", 2_580_270_000_000, "Q2 FY2025", page=1),
            _row("Total Revenue", 2_578_230_000_000, "Q1 FY2025", page=1),
            _row("Total Revenue", 2_559_960_000_000, "Q2 FY2024", page=2),
            _row("Net Income and Share of Profit/(Loss) of Associates & JVs", 193_230_000_000, "Q2 FY2025", page=3),
            _row("EBITDA Margin", 17.0, "Q2 FY2025", unit="%"),
            _row("Total Revenue", 5_158_500_000_000, "1H FY2025"),        # half-year: not a quarter
            _row("Total Revenue", 10_001_220_000_000, "FY2024"),          # full year: not a quarter
            _row("Total Revenue", 1.0, "Q2 FY2025", scope="standalone"),   # standalone: left out
            _row("Total Revenue", 1.0, "Q2 FY2025", segment="O2C")]        # segment: left out
    out = qr.build_quarters(rows, "Reliance Industries")
    assert out["available"] and out["unit"] == "₹ crore"
    assert [q["period"] for q in out["quarters"]] == ["Q2 FY2024", "Q1 FY2025", "Q2 FY2025"]
    last = out["quarters"][-1]
    assert last["revenue_cr"] == 258027.0 and last["net_profit_cr"] == 19323.0 and last["ebitda_margin"] == 17.0
    assert last["pages"] == {"revenue": 1, "net_profit": 3, "ebitda_margin": 1}
    assert "net_profit_cr" not in out["quarters"][0]                     # missing values stay missing


def test_no_quarterly_rows_means_no_chart_and_an_upload_hint():
    out = qr.build_quarters([_row("Total Revenue", 1e12, "FY2024")])
    assert out == {"available": False, "reason": qr.UPLOAD_HINT}
    assert "quarterly results filing" in qr.UPLOAD_HINT


def test_only_signed_in_owner_and_documents_given():
    assert qr.quarterly_results(["doc"], None) == []
    assert qr.quarterly_results([], "auth0|a") == []

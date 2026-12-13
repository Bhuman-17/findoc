"""Governed personal-finance calculators (deterministic Python, no model arithmetic).

Every result carries its formula and inputs so the answer, the critic and the
evidence panel can show exactly how a number was produced.

    sip        future value of a monthly SIP (payments at the start of each month,
               the convention used by Indian AMC calculators), optional yearly step-up
    lumpsum    future value of a one-time investment, compounded yearly
    emi        monthly loan instalment (reducing balance)
    cagr       compound annual growth rate between two values
    goal_sip   monthly SIP needed to reach a target
    real_value today's purchasing power of a future amount after inflation
    fd / rd    bank fixed / recurring deposit maturity (quarterly compounding)
    ppf        PPF maturity from yearly deposits at the rate the user gives
    capital_gains  India capital gains tax (rules dated 23 July 2024)
"""
from __future__ import annotations

import math
import re
from typing import Optional

KINDS = ("sip", "lumpsum", "emi", "cagr", "goal_sip", "real_value", "fd", "rd", "ppf", "capital_gains", "xirr")
_UNITS = {"k": 1e3, "thousand": 1e3, "l": 1e5, "lac": 1e5, "lacs": 1e5, "lakh": 1e5, "lakhs": 1e5,
          "cr": 1e7, "crore": 1e7, "crores": 1e7, "mn": 1e6, "million": 1e6, "m": 1e6, "bn": 1e9, "billion": 1e9}


class CalculatorError(ValueError):
    pass


def inr(value: float) -> str:
    """Indian digit grouping: 5045760 -> '50,45,760'."""
    negative = value < 0
    whole = f"{abs(value):.0f}"
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        head = ",".join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1])
        whole = head + "," + tail
    return ("-" if negative else "") + whole


def _num(params: dict, key: str, *, required: bool = True, low: float = 0.0, high: float = 1e13) -> Optional[float]:
    value = params.get(key)
    if value in (None, ""):
        if required:
            raise CalculatorError(f"missing {key}")
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise CalculatorError(f"{key} is not a number") from None
    if not math.isfinite(value) or not (low <= value <= high):
        raise CalculatorError(f"{key} out of range")
    return value


def sip(monthly: float, rate_pct: float, years: float, step_up_pct: float = 0.0) -> dict:
    months = int(round(years * 12))
    r = rate_pct / 100 / 12
    value, invested, payment = 0.0, 0.0, monthly
    for m in range(months):
        if m and m % 12 == 0:
            payment *= 1 + step_up_pct / 100
        value = (value + payment) * (1 + r)
        invested += payment
    formula = ("FV = P × ((1+r)^n − 1) / r × (1+r), r = annual rate/12, n = months (payment at start of month)"
               if not step_up_pct else "Month by month: balance = (balance + payment) × (1+r); payment rises by the step-up each year")
    return {"kind": "sip", "value": value, "invested": invested, "gains": value - invested, "formula": formula,
            "schedule": _sip_schedule(monthly, rate_pct, months, step_up_pct),
            "inputs": {"monthly": monthly, "rate_pct": rate_pct, "years": years, "step_up_pct": step_up_pct, "months": months}}


def _sip_schedule(monthly: float, rate_pct: float, months: int, step_up_pct: float) -> list[dict]:
    """Year-end invested vs value, for the growth chart (at most 100 points)."""
    r = rate_pct / 100 / 12
    value = invested = 0.0
    payment, rows = monthly, []
    for m in range(months):
        if m and m % 12 == 0:
            payment *= 1 + step_up_pct / 100
        value = (value + payment) * (1 + r)
        invested += payment
        if (m + 1) % 12 == 0 or m == months - 1:
            rows.append({"year": round((m + 1) / 12, 2), "invested": round(invested), "value": round(value)})
    return rows[:100]


def lumpsum(amount: float, rate_pct: float, years: float) -> dict:
    value = amount * (1 + rate_pct / 100) ** years
    schedule = [{"year": y, "invested": round(amount), "value": round(amount * (1 + rate_pct / 100) ** y)}
                for y in range(1, int(math.ceil(years)) + 1)][:100]
    return {"kind": "lumpsum", "value": value, "invested": amount, "gains": value - amount, "schedule": schedule,
            "formula": "FV = P × (1+r)^t", "inputs": {"amount": amount, "rate_pct": rate_pct, "years": years}}


def emi(principal: float, rate_pct: float, years: float) -> dict:
    n = int(round(years * 12))
    r = rate_pct / 100 / 12
    payment = principal / n if r == 0 else principal * r * (1 + r) ** n / ((1 + r) ** n - 1)
    total = payment * n
    # Interest and principal repaid in each loan year (standard amortisation of the same EMI).
    yearly, balance = [], principal
    for month in range(1, n + 1):
        interest = balance * r
        repaid = payment - interest
        balance -= repaid
        if (month - 1) % 12 == 0:
            yearly.append({"year": (month - 1) // 12 + 1, "interest": 0.0, "principal": 0.0})
        yearly[-1]["interest"] += interest
        yearly[-1]["principal"] += repaid
    yearly = [{"year": y["year"], "interest": round(y["interest"]), "principal": round(y["principal"])} for y in yearly]
    return {"kind": "emi", "value": payment, "total_payment": total, "total_interest": total - principal,
            "formula": "EMI = P × r × (1+r)^n / ((1+r)^n − 1), r = annual rate/12, n = months",
            "inputs": {"principal": principal, "rate_pct": rate_pct, "years": years, "months": n}, "yearly": yearly}


def cagr(start: float, end: float, years: float) -> dict:
    if start <= 0 or years <= 0:
        raise CalculatorError("start value and years must be positive")
    rate = ((end / start) ** (1 / years) - 1) * 100
    return {"kind": "cagr", "value": rate, "formula": "CAGR = (end/start)^(1/years) − 1",
            "inputs": {"start": start, "end": end, "years": years}}


# XIRR example values used when the user asks for "an example" without numbers (B-19). Always labelled illustrative.
XIRR_EXAMPLE = {"amount": 5000.0, "months": 36, "end_value": 220000.0}


def xirr(monthly: float, months: float, end_value: float) -> dict:
    """XIRR of a monthly SIP: equal instalments at the start of each month, valued at end_value after `months`.
    Solves sum(monthly * (1+r)^(months-k)) = end_value for the monthly rate r by bisection; XIRR = (1+r)^12 - 1."""
    months = int(round(months))
    if monthly <= 0 or months < 1 or end_value <= 0:
        raise CalculatorError("instalment, months and final value must be positive")

    if months > 600:
        raise CalculatorError("months must be at most 600 (50 years)")

    def fv(r):
        return sum(monthly * (1 + r) ** (months - k) for k in range(months))
    lo, hi = -0.99, 0.2                      # monthly rates: -99% .. +20% (about +790% a year)
    try:
        solvable = fv(lo) <= end_value <= fv(hi)
    except OverflowError:
        raise CalculatorError("inputs are outside the solvable range") from None
    if not solvable:
        raise CalculatorError("final value is outside the solvable range")
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if fv(mid) < end_value else (lo, mid)
    r = (lo + hi) / 2
    invested = monthly * months
    return {"kind": "xirr", "value": ((1 + r) ** 12 - 1) * 100, "monthly_rate_pct": r * 100,
            "invested": invested, "gains": end_value - invested,
            "formula": "Solve sum(instalment x (1+r)^(n-k)) = final value for monthly r; XIRR = (1+r)^12 - 1",
            "inputs": {"monthly": monthly, "months": months, "end_value": end_value}}


def goal_sip(target: float, rate_pct: float, years: float) -> dict:
    n = int(round(years * 12))
    r = rate_pct / 100 / 12
    factor = n if r == 0 else ((1 + r) ** n - 1) / r * (1 + r)
    monthly = target / factor
    return {"kind": "goal_sip", "value": monthly, "invested": monthly * n, "target": target,
            "formula": "P = FV / (((1+r)^n − 1) / r × (1+r))", "inputs": {"target": target, "rate_pct": rate_pct, "years": years, "months": n}}


def real_value(amount: float, inflation_pct: float, years: float) -> dict:
    value = amount / (1 + inflation_pct / 100) ** years
    return {"kind": "real_value", "value": value, "formula": "Today's value = FV / (1+inflation)^t",
            "inputs": {"amount": amount, "inflation_pct": inflation_pct, "years": years}}


# ---- Step 2 calculators: FD, RD, PPF, India capital gains tax ----------------------------------

def fd(principal: float, rate_pct: float, years: float, per_year: int = 4) -> dict:
    """Bank fixed deposit, compounded quarterly (the usual Indian bank convention)."""
    value = principal * (1 + rate_pct / 100 / per_year) ** (per_year * years)
    return {"kind": "fd", "value": value, "invested": principal, "gains": value - principal,
            "formula": "Maturity = P × (1 + r/4)^(4t), compounded quarterly",
            "inputs": {"amount": principal, "rate_pct": rate_pct, "years": years}}


def rd(monthly: float, rate_pct: float, years: float) -> dict:
    """Recurring deposit: each monthly instalment compounds quarterly until maturity (Indian bank method)."""
    n = int(round(years * 12))
    q = rate_pct / 100 / 4
    value = sum(monthly * (1 + q) ** (4 * (n - i) / 12) for i in range(n))
    return {"kind": "rd", "value": value, "invested": monthly * n, "gains": value - monthly * n,
            "formula": "Maturity = Σ P × (1 + r/4)^(4 × months left / 12), one term per instalment",
            "inputs": {"monthly": monthly, "rate_pct": rate_pct, "years": years, "months": n}}


def ppf(yearly: float, rate_pct: float, years: float = 15) -> dict:
    """PPF: one deposit at the start of each year, compounded yearly. The rate is the one the user gives
    (the government notifies it every quarter); the yearly limit is ₹1.5 lakh."""
    r = rate_pct / 100
    n = int(round(years))
    value, schedule = 0.0, []
    for y in range(1, n + 1):
        value = (value + yearly) * (1 + r)
        schedule.append({"year": y, "invested": round(yearly * y), "value": round(value)})
    return {"kind": "ppf", "value": value, "invested": yearly * n, "gains": value - yearly * n, "schedule": schedule,
            "formula": "Balance each year = (balance + deposit) × (1 + r); deposit at the start of the year",
            "inputs": {"yearly": yearly, "rate_pct": rate_pct, "years": n},
            "notes": (["PPF deposits are capped at ₹1.5 lakh a year; the amount above the cap would not earn PPF interest."]
                      if yearly > 150000 else [])}


# Rules for transfers on or after 23 July 2024 (Finance (No. 2) Act, 2024). Surcharge and the 4% health
# and education cess are not included; the LTCG exemption is per financial year across all such gains.
CG_RULE_DATE = "2024-07-23"
CG_RULES = {
    "equity": {"label": "Listed shares / equity mutual funds", "long_after_months": 12, "stcg_pct": 20.0,
               "ltcg_pct": 12.5, "ltcg_exempt": 125000.0},
    "property": {"label": "Property (land or building)", "long_after_months": 24, "stcg_pct": None,
                 "ltcg_pct": 12.5, "ltcg_exempt": 0.0},
    "gold": {"label": "Physical gold / gold jewellery", "long_after_months": 24, "stcg_pct": None,
             "ltcg_pct": 12.5, "ltcg_exempt": 0.0},
}


def capital_gains(buy: float, sell: float, months: float, asset: str = "equity") -> dict:
    rule = CG_RULES.get(asset) or CG_RULES["equity"]
    gain = sell - buy
    long_term = months > rule["long_after_months"]
    if long_term:
        taxable = max(0.0, gain - rule["ltcg_exempt"])
        rate = rule["ltcg_pct"]
        tax = taxable * rate / 100 if gain > 0 else 0.0
        kind_label = "Long-term"
    else:
        taxable = max(0.0, gain)
        rate = rule["stcg_pct"]
        tax = taxable * rate / 100 if (rate is not None and gain > 0) else None
        kind_label = "Short-term"
    notes = [f"Rules for sales on or after 23 July 2024 (Finance (No. 2) Act, 2024).",
             "Surcharge and 4% health and education cess are not included."]
    if long_term and rule["ltcg_exempt"]:
        notes.append(f"The ₹{inr(rule['ltcg_exempt'])} exemption is per financial year across all your listed-equity long-term gains.")
    if not long_term and rule["stcg_pct"] is None:
        notes.append("Short-term gains on this asset are added to your income and taxed at your slab rate.")
    if gain < 0:
        notes.append("This is a capital loss: no tax, and it can be set off against eligible gains.")
    return {"kind": "capital_gains", "value": tax if tax is not None else 0.0, "tax_known": tax is not None,
            "gain": gain, "taxable": taxable, "rate_pct": rate, "term": kind_label, "rule_date": CG_RULE_DATE,
            "formula": (f"Tax = (gain − ₹{inr(rule['ltcg_exempt'])} exemption) × {rate:g}%" if long_term and rule["ltcg_exempt"]
                        else f"Tax = gain × {rate:g}%" if rate is not None else "Short-term gain taxed at your income-tax slab"),
            "inputs": {"buy": buy, "sell": sell, "months": months, "asset": asset, "asset_label": rule["label"]},
            "notes": notes}


def run(params: dict) -> dict:
    """Validated entry point for the calculator agent. Returns {'available', ...}."""
    kind = str((params or {}).get("kind") or "").lower()
    try:
        if kind not in KINDS:
            raise CalculatorError("unknown calculation")
        if kind == "capital_gains":
            asset = str(params.get("asset") or "equity").lower()
            months = _num(params, "months", required=False, low=0, high=1200)
            if months is None:
                months = _num(params, "years", low=0, high=100) * 12
            return {"available": True, **capital_gains(_num(params, "amount", low=0), _num(params, "end_value", low=0),
                                                       months, asset if asset in CG_RULES else "equity")}
        if kind == "xirr":
            months = _num(params, "months", required=False, low=1, high=600)
            if months is None:
                months = _num(params, "years", low=0.09, high=100) * 12
            out = xirr(_num(params, "amount", low=1), months, _num(params, "end_value", low=1))
            if params.get("example"):
                out["example"] = True
            return {"available": True, **out}
        years = _num(params, "years", low=0.01, high=100)
        if kind == "sip":
            out = sip(_num(params, "amount", low=1), _num(params, "rate_pct", low=0, high=100), years,
                      _num(params, "step_up_pct", required=False, high=100) or 0.0)
        elif kind == "lumpsum":
            out = lumpsum(_num(params, "amount", low=1), _num(params, "rate_pct", low=-100, high=100), years)
        elif kind == "emi":
            out = emi(_num(params, "amount", low=1), _num(params, "rate_pct", low=0, high=60), years)
        elif kind == "cagr":
            out = cagr(_num(params, "amount", low=0.0001), _num(params, "end_value", low=0), years)
            if params.get("absolute_return"):
                out["absolute_return"] = True
                out["formula"] = "Return = (end/start - 1) * 100%"
        elif kind == "goal_sip":
            out = goal_sip(_num(params, "target", low=1), _num(params, "rate_pct", low=0, high=100), years)
        elif kind == "fd":
            out = fd(_num(params, "amount", low=1), _num(params, "rate_pct", low=0, high=30), years)
        elif kind == "rd":
            out = rd(_num(params, "amount", low=1), _num(params, "rate_pct", low=0, high=30), years)
        elif kind == "ppf":
            out = ppf(_num(params, "amount", low=1), _num(params, "rate_pct", low=0, high=20), years)
        else:
            out = real_value(_num(params, "amount", low=1), _num(params, "rate_pct", low=0, high=100), years)
    except CalculatorError as exc:
        return {"available": False, "reason": f"Calculator input problem: {exc}."}
    return {"available": True, **out}


def words(value: float) -> str:
    """'50,45,760' -> '₹50,45,760 (₹50.46 lakh)': both forms, so either is grounded."""
    if abs(value) >= 1e7:
        return f"₹{inr(value)} (₹{value / 1e7:.2f} crore)"
    if abs(value) >= 1e5:
        return f"₹{inr(value)} (₹{value / 1e5:.2f} lakh)"
    return f"₹{inr(value)}"


def summary(result: dict) -> str:
    """One plain sentence for the evidence panel and the composer."""
    k, i = result["kind"], result["inputs"]
    if k == "sip":
        step = f", stepping up {i['step_up_pct']:g}% a year" if i.get("step_up_pct") else ""
        return (f"SIP of ₹{inr(i['monthly'])} a month for {i['years']:g} years at {i['rate_pct']:g}% a year{step}: "
                f"value {words(result['value'])}, invested {words(result['invested'])}, gains {words(result['gains'])}.")
    if k == "lumpsum":
        return (f"₹{inr(i['amount'])} invested once for {i['years']:g} years at {i['rate_pct']:g}% a year grows to "
                f"{words(result['value'])}, gains {words(result['gains'])}.")
    if k == "emi":
        return (f"Loan of ₹{inr(i['principal'])} at {i['rate_pct']:g}% for {i['years']:g} years: EMI ₹{inr(result['value'])} a month, "
                f"total interest {words(result['total_interest'])}, total paid {words(result['total_payment'])}.")
    if k == "xirr":
        tag = "Illustrative example: " if result.get("example") else ""
        return (f"{tag}a SIP of ₹{inr(i['monthly'])} a month for {i['months']} months (invested {words(result['invested'])}) "
                f"that is worth {words(i['end_value'])} at the end has an XIRR of {result['value']:.2f}% a year "
                f"(gains {words(result['gains'])}). XIRR is the yearly rate that makes all dated instalments grow to the final value.")
    if k == "cagr" and result.get("absolute_return"):
        return f"Growth / absolute return from {i['start']:,.2f} to {i['end']:,.2f} is {result['value']:.2f}%."
    if k == "cagr":
        return f"Growth from {i['start']:,.2f} to {i['end']:,.2f} over {i['years']:g} years is a CAGR of {result['value']:.2f}%."
    if k == "goal_sip":
        return (f"To reach ₹{inr(i['target'])} in {i['years']:g} years at {i['rate_pct']:g}% a year, invest about "
                f"₹{inr(result['value'])} a month (total invested {words(result['invested'])}).")
    if k in ("fd", "rd", "ppf"):
        each = {"fd": f"₹{inr(i.get('amount', 0))} once", "rd": f"₹{inr(i.get('monthly', 0))} a month",
                "ppf": f"₹{inr(i.get('yearly', 0))} a year"}[k]
        return (f"{k.upper()} of {each} for {i['years']:g} years at {i['rate_pct']:g}% a year: maturity {words(result['value'])}, "
                f"invested {words(result['invested'])}, interest {words(result['gains'])}.")
    if k == "capital_gains":
        tax = (f"tax {words(result['value'])} at {result['rate_pct']:g}%" if result.get("tax_known")
               else "taxed at your income-tax slab rate")
        return (f"{result['term']} capital gain of {words(result['gain'])} on {i['asset_label'].lower()} "
                f"(bought for ₹{inr(i['buy'])}, sold for ₹{inr(i['sell'])}, held {i['months']:g} months): {tax}. "
                f"Rules dated {result['rule_date']}; surcharge and cess not included.")
    return (f"₹{inr(i['amount'])} in {i['years']:g} years is worth about {words(result['value'])} in today's money "
            f"at {i['inflation_pct']:g}% inflation.")


def compare_prices(items: list[dict], *, unit: str | None = None) -> dict:
    """Ratio, difference and % gap of each quote against the first (same unit only; caller checks)."""
    base = items[0]
    rows, lines = [], []
    for other in items[1:]:
        a, b = float(other["price"]), float(base["price"])
        if b == 0:
            continue
        diff, ratio, pct = a - b, a / b, (a - b) / b * 100
        pair = f"{other['name']} vs {base['name']}"
        inputs = [f"{other['name']}={a:g} [{other.get('citation_id')}]", f"{base['name']}={b:g} [{base.get('citation_id')}]"]
        rows += [{"metric": f"{pair}: price difference", "value": round(diff, 2), "display": f"{diff:,.2f} {unit or ''}".strip(),
                  "unit": unit, "formula": "difference = A − B", "inputs": inputs},
                 {"metric": f"{pair}: price ratio", "value": round(ratio, 4), "display": f"{ratio:.2f}×", "unit": "x",
                  "formula": "ratio = A ÷ B", "inputs": inputs},
                 {"metric": f"{pair}: % higher/lower", "value": round(pct, 2), "display": f"{pct:+.2f}%", "unit": "%",
                  "formula": "gap = (A − B) ÷ B × 100", "inputs": inputs}]
        lines.append(f"{other['name']} ({a:,.2f}) vs {base['name']} ({b:,.2f}): difference {diff:,.2f} {unit or ''}, "
                     f"ratio {ratio:.2f}×, {pct:+.2f}%.".replace(" ,", ","))
    dates = {i.get("as_of") for i in items if i.get("as_of")}
    note = " Quotes are from different observation dates (" + ", ".join(sorted(dates)) + "); compare with care." if len(dates) > 1 else ""
    return {"rows": rows, "summary": " ".join(lines) + " Share prices alone do not say which company is cheaper; "
            "valuation needs earnings or book value." + note}


_TITLES = {"sip": "SIP maturity value", "lumpsum": "Lump-sum growth", "emi": "Monthly EMI", "cagr": "CAGR",
           "goal_sip": "Monthly SIP needed", "real_value": "Value in today's money", "fd": "FD maturity value",
           "rd": "RD maturity value", "ppf": "PPF maturity value", "capital_gains": "Capital gains tax", "xirr": "XIRR (yearly return)"}


def card(result: dict, citation_id: str) -> dict:
    """UI card: headline, breakdown rows and (for SIP/lump sum) a yearly growth series."""
    k, i = result["kind"], result["inputs"]
    headline = f"{result['value']:.2f}%" if k in ("cagr", "xirr") else words(result["value"])
    rows: list[list[str]] = []
    if k in ("fd", "rd", "ppf"):
        rows = [["Invested", words(result["invested"])], ["Interest earned", words(result["gains"])],
                ["Rate", f"{i['rate_pct']:g}% a year"], ["Period", f"{i['years']:g} years"]]
    elif k == "capital_gains":
        rows = [["Gain", words(result["gain"])], ["Type", result["term"]], ["Taxable", words(result["taxable"])],
                ["Rate", f"{result['rate_pct']:g}%" if result.get("rate_pct") is not None else "Your slab rate"]]
        headline = words(result["value"]) if result.get("tax_known") else "Slab rate"
    elif k in ("sip", "lumpsum"):
        rows = [["Invested", words(result["invested"])], ["Gains", words(result["gains"])],
                ["Assumed return", f"{i['rate_pct']:g}% a year"], ["Period", f"{i['years']:g} years"]]
    elif k == "emi":
        rows = [["Loan", words(i["principal"])], ["Total interest", words(result["total_interest"])],
                ["Total paid", words(result["total_payment"])], ["Rate · tenure", f"{i['rate_pct']:g}% · {i['years']:g} years"]]
    elif k == "goal_sip":
        rows = [["Goal", words(i["target"])], ["Total invested", words(result["invested"])], ["Assumed return", f"{i['rate_pct']:g}% a year"]]
    elif k == "xirr":
        rows = [["Monthly instalment", words(i["monthly"])], ["Months", f"{i['months']}"], ["Invested", words(result["invested"])],
                ["Final value", words(i["end_value"])], ["Gains", words(result["gains"])]]
        if result.get("example"):
            rows.append(["Note", "Illustrative example values"])
    elif k == "real_value":
        rows = [["Future amount", words(i["amount"])], ["Inflation", f"{i['inflation_pct']:g}% a year"], ["Years", f"{i['years']:g}"]]
    else:
        rows = [["Start", f"{i['start']:,.2f}"], ["End", f"{i['end']:,.2f}"], ["Years", f"{i['years']:g}"]]
    if result.get("absolute_return"):
        rows = rows[:2]
    return {"type": "calc", "citation_id": citation_id, "kind": k, "title": "Growth / absolute return" if result.get("absolute_return") else _TITLES[k], "headline": headline, "rows": rows,
            "formula": result["formula"], "series": result.get("schedule") or [],
            "split": ([{"name": "Principal", "value": round(i["principal"])}, {"name": "Interest", "value": round(result["total_interest"])}]
                      if k == "emi" else []),
            "yearly": result.get("yearly") or [], "notes": result.get("notes") or []}


# ---- deterministic extraction (safety net when the planner does not call the calculator)

_AMOUNT = r"(?:rs\.?|inr|₹)?\s*(\d[\d,]*(?:\.\d+)?)\s*(k|thousand|lakhs?|lacs?|l|crores?|cr|mn|million|m|bn|billion)?\b"
_RATE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|percent|per cent)", re.I)
_YEARS = re.compile(r"(\d+(?:\.\d+)?)\s*(?:years?|yrs?|y)\b", re.I)


def money(text: str) -> Optional[float]:
    m = re.search(_AMOUNT, text or "", re.I)
    if not m:
        return None
    value = float(m.group(1).replace(",", ""))
    return value * _UNITS.get((m.group(2) or "").lower(), 1)


def document_question(message: str) -> bool:
    return bool(re.search(r"\b(?:pdf|attached|uploaded|document|report|filing|page|revenue|sales|profit|company|FY\s*\d)\w*|\baccording to\b", message or "", re.I))


def from_text(message: str) -> Optional[dict]:
    """Params for an explicit calculation request, e.g. 'EMI on 50 lakh at 8.5% for 20 years'."""
    text = message or ""
    if document_question(text):
        return None
    if not re.search(r"\b(?:cagr|calculate|compute|how much|growth rate|emi|sip|fd|rd|ppf|return|capital gains?|ltcg|stcg|lump ?sum|invest|grow|xirr)\b", text, re.I):
        return None
    if re.search(r"\bxirr\b", text, re.I) and re.search(r"\b(?:calculate|compute|example|work out|show|what is my|find)\b", text, re.I):
        return _xirr_params(text)
    rate, years = _RATE.search(text), _YEARS.search(text)
    # "Capital gains tax on shares bought for 5 lakh, sold for 9 lakh after 2 years" (two amounts, no rate).
    if re.search(r"\bcapital gains?\b|\b(?:ltcg|stcg)\b", text, re.I):
        held = re.search(r"(\d+(?:\.\d+)?)\s*(months?|years?|yrs?)\b", text, re.I)
        amounts = [float(m.group(1).replace(",", "")) * _UNITS.get((m.group(2) or "").lower(), 1)
                   for m in re.finditer(_AMOUNT, _YEARS.sub(" ", re.sub(r"\d+\s*months?", " ", text, flags=re.I)), re.I)]
        amounts = [a for a in amounts if a >= 100]
        if held and len(amounts) >= 2:
            months = float(held.group(1)) * (1 if held.group(2).lower().startswith("month") else 12)
            asset = ("property" if re.search(r"\b(?:property|flat|house|land|plot)\b", text, re.I)
                     else "gold" if re.search(r"\bgold\b", text, re.I) else "equity")
            return {"kind": "capital_gains", "amount": amounts[0], "end_value": amounts[1], "months": months, "asset": asset}
    pair = re.search(r"(?:from\s+|return on\s+)?" + _AMOUNT + r"\s*(?:to|became|that is now)\s*" + _AMOUNT, text, re.I)
    doubled = re.search(r"\bdoubled\s+(?:in|over)\s+", text, re.I)
    if (pair or doubled) and (years or re.search(r"growth rate|return on", text, re.I)):
        start = money(pair.group(0)) if pair else 1.0
        end = (float(pair.group(3).replace(',', '')) * _UNITS.get((pair.group(4) or '').lower(), 1)) if pair else 2.0
        absolute = not years or (bool(re.search(r"growth rate|return on", text, re.I)) and not re.search(r"cagr|annual", text, re.I))
        return {"kind": "cagr", "amount": start, "end_value": end,
                "years": 1.0 if absolute else float(years.group(1)), "absolute_return": bool(absolute)}
    months = re.search(r"(\d+(?:\.\d+)?)\s*months?\b", text, re.I)
    if not rate or not (years or months):
        return None
    stripped = re.sub(r"\d+(?:\.\d+)?\s*months?\b", " ", _YEARS.sub(" ", _RATE.sub(" ", text)), flags=re.I)
    amount = money(stripped)
    if not amount:
        return None
    params = {"amount": amount, "rate_pct": float(rate.group(1)), "years": float(years.group(1)) if years else float(months.group(1)) / 12}
    if re.search(r"\bppf\b", text, re.I):
        return {"kind": "ppf", **params}
    if re.search(r"\b(?:rd|recurring deposits?)\b", text, re.I):
        return {"kind": "rd", **params}
    if re.search(r"\b(?:fd|fixed deposits?|term deposits?)\b", text, re.I):
        return {"kind": "fd", **params}
    if re.search(r"\b(?:emi|loan|mortgage|instal+ments?)\b", text, re.I):
        return {"kind": "emi", **params}
    if re.search(r"\b(?:sip|per month|a month|monthly|every month)\b", text, re.I):
        return {"kind": "sip", **params}
    if re.search(r"\b(?:lump ?sum|one[- ]time|invest(?:ed)?|grow)\b", text, re.I):
        return {"kind": "lumpsum", **params}
    return None



def _xirr_params(text: str) -> dict:
    """'XIRR of ₹5,000 a month for 3 years now worth ₹2.2 lakh' -> params; no numbers -> labelled example (B-19)."""
    first = (text or "").split("\n")[0]
    months = re.search(r"(\d+(?:\.\d+)?)\s*months?\b", first, re.I)
    years = _YEARS.search(first)
    end = re.search(r"(?:worth|valued? (?:of|at)|became|grew to|grown to|now|final value(?: of)?|corpus(?: of)?)\s*" + _AMOUNT, first, re.I)
    head = first[:end.start()] if end else first
    monthly = money(_YEARS.sub(" ", re.sub(r"\d+\s*months?", " ", head, flags=re.I)))
    if monthly and (months or years) and end:
        value = float(end.group(1).replace(",", "")) * _UNITS.get((end.group(2) or "").lower(), 1)
        n = float(months.group(1)) if months else float(years.group(1)) * 12
        return {"kind": "xirr", "amount": monthly, "months": n, "end_value": value}
    # Example values only when an example was asked for, or no numbers were given (Codex review #6); partial personal
    # inputs are left to the planner, which asks for what is missing instead of substituting other numbers.
    if re.search(r"\bexample\b", first, re.I) or not re.search(r"\d", first):
        return {"kind": "xirr", **XIRR_EXAMPLE, "example": True}
    return None

"""Gold and silver as an asset class for the Investment Board (B-31/B-36).

"Shall I invest in gold?" used to fall through to the stock universe and came back as a 100% Reliance plan.
A commodity question is answered with a commodity view instead: one year of public price history, an
allocation view bounded by FinDoc's own profile caps, the usual drivers, and no prediction. Deterministic:
no model call; the price history comes from the existing public instrument source.
"""
from __future__ import annotations

import re
from typing import Callable

_COMMODITY = re.compile(r"\b(gold|silver)\b(?!\s+(?:loan|card|member|medal|plan\b))", re.I)
_SYMBOL = {"gold": "GC=F", "silver": "SI=F"}


def commodity_subject(text: str) -> str | None:
    """'gold' | 'silver' when the question is about the commodity and names no listed company."""
    match = _COMMODITY.search(text or "")
    if not match:
        return None
    from app.services.chat_agent import named_companies
    try:
        if named_companies(text):
            return None          # "Gold vs Titan": a company is named, the stock path handles it
    except Exception:
        pass
    return match.group(1).lower()


def _history_lines(name: str, history_fn: Callable[..., dict]) -> list[str]:
    try:
        hist = history_fn(_SYMBOL[name], 366) or {}
    except Exception:
        hist = {}
    series = [p for p in (hist.get("series") or []) if isinstance(p.get("close"), (int, float))]
    if not hist.get("available") or len(series) < 2:
        return [f"- Price history: {name.title()} history is unavailable from the public source right now, so no figures are shown."]
    first, last = series[0], series[-1]
    closes = [p["close"] for p in series]
    change = (last["close"] / first["close"] - 1) * 100 if first["close"] else None
    unit = hist.get("unit") or "USD per troy ounce"
    lines = [f"- Price history ({hist.get('source') or 'public market data'}, {unit}, daily closes): "
             f"{first['close']:,.2f} on {first['date']} → {last['close']:,.2f} on {last['date']}"
             + (f" ({change:+.1f}% over the period)" if change is not None else "") + ".",
             f"- One-year range: low {min(closes):,.2f}, high {max(closes):,.2f}. Past moves do not tell us the next move."]
    return lines


def commodity_view(name: str, *, risk: str = "balanced", history_fn: Callable[..., dict] | None = None,
                   forecast: bool = False) -> str:
    """A research view of gold/silver as part of a portfolio. Never a forecast or a buy/sell instruction."""
    from app.finance.portfolio import POLICIES
    if history_fn is None:
        from app.data.instruments import history as history_fn
    policy = POLICIES.get(risk) or POLICIES["balanced"]
    label = name.title()
    lines = [f"**{label} as part of your portfolio — a research view, not a prediction**", ""]
    if forecast:
        # B-39: a "will it go up or down?" question gets the trend, the drivers and an honest no-prediction answer.
        lines = [f"Nobody can reliably predict whether {name} will go up or down, so I won't make a forecast. "
                 "Here is the recent trend and what usually moves it.", "",
                 f"**{label}: recent trend and drivers**", ""]
    lines += _history_lines(name, history_fn)
    lines += [
        f"- Allocation view: {label} is usually held as a diversifier, not as the whole portfolio. FinDoc's {risk} profile "
        f"caps any single holding at {policy['issuer_cap']:g}% and keeps at least {policy['cash']:g}% in cash, so putting "
        f"all of your money into {name} breaks the Board's own limits and is never proposed.",
        f"- In India you can hold {name} through {'gold ETFs, gold mutual funds, Sovereign Gold Bonds (when issued) or physical gold' if name == 'gold' else 'silver ETFs, silver funds or physical silver'}; "
        "costs, tax treatment and liquidity differ between them.",
        f"- What usually moves {name}: the US dollar and interest rates, inflation, the rupee exchange rate, "
        "central-bank buying and periods of market stress.",
        ("- " if forecast else f"- I can't tell you whether {name} will go up or down; nobody can reliably. ")
        + f"Ask \"Fetch top 5 news on {name}\" for the latest news, or tell me your amount, period and risk profile "
        "and the Board can look at a diversified mix.",
        "",
        "_Research view only, not personalised investment advice. Past prices do not guarantee future returns._",
    ]
    return "\n".join(lines)

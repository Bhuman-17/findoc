"""Answer cards and follow-up suggestions for the chat UI (ChatGPT-style).

Built only from the labelled sources/evidence the specialists returned, so a card
never shows a number the answer's sources do not contain. Pure functions.

Card types (each carries the citation label it came from):
    quote       one listed security: price, listing, as-of date
    comparison  two or more quotes side by side
    fund        mutual fund NAV + 1/3/5-year returns (bar chart)
    calc        calculator result: headline, breakdown rows, growth series (area chart)
    news        dated headlines with publisher and link
"""
from __future__ import annotations

import re
from typing import Any

MAX_CARDS = 4


def _quote(src: dict) -> dict | None:
    card = src.get("card") or {}
    return card if card.get("type") == "quote" and card.get("display") else None


def _comparison(quotes: list[dict], sources: list[dict]) -> dict:
    """Side-by-side KPI tiles plus the gap of the second quote against the first, from the same
    deterministic calculator the answer cites ([C#]); no gap when units differ."""
    rows = [{k: q.get(k) for k in ("name", "symbol", "exchange", "display", "unit", "as_of", "citation_id", "price")}
            for q in quotes[:4]]
    card: dict = {"type": "comparison", "title": "Side by side", "rows": rows}
    priced = [q for q in quotes[:4] if isinstance(q.get("price"), (int, float)) and q["price"] > 0]
    if len(priced) >= 2 and priced[0].get("unit") == priced[1].get("unit"):
        from app.finance import calculators
        base, other = priced[0], priced[1]
        # Lead with the higher price so the gap reads "A is 1.97x B", as in the approved mockup.
        hi, lo = (other, base) if other["price"] >= base["price"] else (base, other)
        calc = calculators.compare_prices([{"name": lo.get("name"), "price": lo["price"]},
                                           {"name": hi.get("name"), "price": hi["price"]}], unit=lo.get("unit"))
        vals = {r["formula"].split(" =")[0]: r["value"] for r in calc["rows"]}
        cid = next((s.get("citation_id") for s in sources if s.get("source_type") == "CALCULATION"
                    and "PRICE COMPARISON" in str(s.get("title") or "")), None)
        if {"difference", "ratio", "gap"} <= set(vals):
            card["gap"] = {"higher": hi.get("name"), "lower": lo.get("name"), "ratio": vals["ratio"],
                           "difference": vals["difference"], "pct": vals["gap"], "unit": lo.get("unit"),
                           "citation_id": cid,
                           "formula": (f"Ratio = {hi['price']:,.2f} ÷ {lo['price']:,.2f} = {vals['ratio']:.2f} · "
                                       f"Difference = {hi['price']:,.2f} − {lo['price']:,.2f} = {vals['difference']:,.2f}")}
        dates = {str(q.get("as_of") or "")[:10] for q in priced[:2] if q.get("as_of")}
        if len(dates) > 1:
            card["note"] = "The two prices are from different days, so part of the gap may be market movement in between."
    return card


_CHART_INTENT = re.compile(r"\b(?:chart|graph|plot|trend|ups and downs|movement|moved|history|historical|performance|performed|"
                           r"over the (?:last|past)|52[- ]?week|1[- ]?year|one year|rall(?:y|ied)|fell|crash\w*)\b", re.I)


def _history_card(result: Any, question: str) -> dict | None:
    """Chart without a quote: the user asked for a chart/trend, or the live quote failed. Uses the tickers the
    planner asked tools for; the frontend fetches validated closes and shows nothing it cannot verify."""
    symbols: list[str] = []
    failed_quote = False
    for row in getattr(result, "tool_log", []) or []:
        if row.get("tool") not in ("market_data", "company_research", "news"):
            continue
        if row.get("tool") == "market_data" and (row.get("ok") is False or not row.get("items")):
            failed_quote = True
        named = list(row.get("symbols") or []) or re.findall(r"\b[A-Z][A-Z0-9&]{2,11}\b", str(row.get("query") or ""))
        for sym in named:
            sym = str(sym or "").strip().upper()
            if re.fullmatch(r"[A-Z0-9&_.-]{1,24}", sym) and sym not in symbols:
                symbols.append(sym)
    if not symbols or not (failed_quote or _CHART_INTENT.search(question or "")):
        return None
    return {"type": "history", "title": "Price history", "items": [{"name": s, "symbol": s} for s in symbols[:3]]}


def build_cards(result: Any, question: str = "") -> list[dict]:
    if result is None:
        return []
    sources = list(getattr(result, "sources", []) or [])
    cards: list[dict] = []
    quotes = [q for q in (_quote(s) for s in sources) if q]
    if len(quotes) >= 2:
        cards.append(_comparison(quotes, sources))
    else:
        cards += quotes
    if not quotes:
        history = _history_card(result, question)
        if history:
            cards.append(history)
    for s in sources:
        card = s.get("card") or {}
        if card.get("type") in ("fund", "calc", "portfolio"):
            cards.append(card)
    news = [s for s in sources if s.get("source_type") == "WEB" and s.get("source_ref")]
    if news:
        cards.append({"type": "news", "title": "Sources" if any(c["type"] != "news" for c in cards) else "Latest coverage",
                      "items": [{"citation_id": s["citation_id"], "title": str(s.get("title") or "")[:160],
                                 "publisher": s.get("publisher"), "date": s.get("publication_date"), "url": s.get("source_ref")}
                                for s in news[:5]]})
    return cards[:MAX_CARDS]


_STARTERS = ["How is Reliance doing this quarter?", "Compare HDFC Bank and ICICI Bank share prices",
             "What will a ₹10,000 monthly SIP be worth in 15 years at 12%?"]


def followups(question: str, result: Any, *, route: str = "general", small_talk: bool = False) -> list[str]:
    """Up to three next questions, phrased so the front door can route them."""
    if small_talk:
        return list(_STARTERS)
    out: list[str] = []
    sources = list(getattr(result, "sources", []) or []) if result is not None else []
    q = (question or "").lower()
    quotes = [s.get("card") for s in sources if (s.get("card") or {}).get("type") == "quote" and (s.get("card") or {}).get("name")]
    if len(quotes) >= 2:
        a, b = quotes[0]["name"], quotes[1]["name"]
        out += [f"Which is cheaper on P/E, {a} or {b}?", f"Latest news on {a}", f"How did {a} and {b} do over the last year?"]
    for s in ([] if len(quotes) >= 2 else sources):
        card = s.get("card") or {}
        kind = card.get("type")
        if kind == "quote" and card.get("name"):
            name = card["name"]
            out += [f"Latest news on {name}", f"How has {name} performed over the last year?"]
        elif kind == "fund" and card.get("name"):
            short = re.sub(r"\s*-\s*(direct|regular).*$", "", card["name"], flags=re.I)
            if "expense" not in q:
                out.append(f"What's the expense ratio of {short}?")
            out.append(f"How much would a ₹10,000 monthly SIP in {short} grow to in 10 years at 12%?")
        elif kind == "calc":
            k = card.get("kind")
            if k == "sip":
                out += ["What if I increase my SIP by 10% every year?", "How much SIP do I need for ₹1 crore in 15 years at 12%?"]
            elif k == "emi":
                out += ["What would the EMI be over 15 years instead?", "How does a home loan EMI work?"]
            elif k == "lumpsum":
                out.append("What is that amount worth in today's money at 6% inflation?")
    if not out and any(s.get("source_type") == "WEB" for s in sources):
        out.append("What does this mean for investors?")
    if not out and route == "general":
        out += ["Can you give me a simple example?", "How does this apply to Indian markets?"]
    seen, final = set(), []
    for item in out:
        if item.lower() not in seen and item.lower().rstrip("?") != q.rstrip("?"):
            seen.add(item.lower())
            final.append(item)
    return final[:3]

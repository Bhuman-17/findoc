"""Fast, fixed-code answers to "what is X trading at?" (P1.3, golden-50 M01 / M05 / X01).

Live 2026-11-13: "What is Infosys trading at?" took 6.9 s, the text quoted a BSE reference price
(₹1,147.90, "provider was unavailable") while the chart's last close was NSE (₹1,151.20). A plain price
question needs no planning or writing model: one validated NSE price (BSE if NSE fails) feeds the text,
the tile and the chart's last point. An index level uses the latest daily close. A group name ("Tata")
is never guessed: the user picks the company.
"""
from __future__ import annotations

import re
from typing import Optional

_PRICE_CUE = re.compile(
    r"\b(?:trading at|trade at|share price|stock price|price of|price today|price now|current price|quote for|"
    r"(?:what|where)(?:'s| is| are)\b.*\b(?:at|now|today|trading)\b|how much is)\b", re.I)
_LEVEL_CUE = re.compile(r"\b(?:where is|where's|what is|what's|level|at|today|now|right now|currently|trading)\b", re.I)
_NOT_SIMPLE = re.compile(
    r"\b(?:why|how (?:did|has|have|does|is .* doing)|should|compare|vs\.?|versus|better|worse|news|history|chart|trend|"
    r"over the|last \d|since|past|week|month|year|buy|sell|target|forecast|outlook|valuation|p/?e|dividend|results?|"
    r"and (?:the|its)|explain|mean)\b", re.I)
GROUPS = {"tata": "Tata", "adani": "Adani", "bajaj": "Bajaj", "mahindra": "Mahindra", "birla": "Birla",
          "hdfc": "HDFC", "icici": "ICICI", "jsw": "JSW", "godrej": "Godrej", "hero": "Hero"}


def _simple(message: str) -> bool:
    text = (message or "").strip()
    return bool(text) and len(text) <= 90 and not _NOT_SIMPLE.search(text)


def group_clarification(message: str) -> Optional[dict]:
    """'What is Tata trading at?' -> which Tata company? (chips), never a guessed ticker."""
    if not _simple(message) or not _PRICE_CUE.search(message):
        return None
    from app.services.chat_agent import named_companies
    if named_companies(message):
        return None
    word = next((w for w in GROUPS if re.search(r"(?<!\w)" + w + r"(?!\w)", message, re.I)), None)
    if not word:
        return None
    from app.investment.universe import UNIVERSE
    names = sorted({row["name"] for row in UNIVERSE.values() if str(row.get("name", "")).lower().startswith(word)},
                   key=lambda n: (len(n), n))[:5]
    if len(names) < 2:
        return None
    label = GROUPS[word]
    listing = ", ".join(names[:-1]) + " or " + names[-1]
    answer = (f"Which {label} company do you mean? {label} is a group of separately listed companies with different "
              f"share prices, for example {listing}. Pick one below.")
    return {"answer": answer, "followups": [f"What is {n} trading at?" for n in names[:4]], "group": label}


def stock_quote(message: str) -> Optional[dict]:
    """One named listed company + a plain price question -> validated last traded price, or None."""
    if not _simple(message) or not _PRICE_CUE.search(message):
        return None
    from app.services.chat_agent import named_companies
    names = named_companies(message)
    if not names:
        # A lowercase ticker or short name ("infy share price?", golden X02): what is left once the price words go.
        subject = re.sub(r"\b(?:what(?:'s| is)?|where(?:'s| is)?|the|current|latest|live|today|now|share|stock|price|"
                         r"quote|trading|at|for|of|is|nse|bse)\b|[?!.,]", " ", message, flags=re.I)
        subject = " ".join(subject.split())
        from app.data import nse_catalog
        entry = nse_catalog.resolve(subject) if 2 <= len(subject) <= 40 else None
        if entry and entry["asset_type"] == "Stock":
            names = [entry["name"]]
    if len(names) != 1:
        return None
    from app.data.securities import quote_query
    _q, listing = quote_query(f"share price of {names[0]}")
    if not listing:
        return None
    from app.data.public_history import live_quote
    data = live_quote(listing["quote_symbol"])
    if not data.get("available"):
        return None
    name = listing.get("name") or data["entity"]
    prev = data.get("previous_close")
    change = ""
    if isinstance(prev, (int, float)) and prev > 0:
        pct = (data["price"] - prev) / prev * 100
        change = (f", {'up' if pct >= 0 else 'down'} {abs(pct):.2f}% from the previous close of ₹{prev:,.2f}"
                  if abs(pct) >= 0.005 else ", unchanged from the previous close")
    answer = f"**{name}** ({data['exchange']}: {data['symbol']}) is trading at **₹{data['price']:,.2f}**{change} [M1]."
    card = {"type": "quote", "citation_id": "M1", "name": name, "symbol": data["provider_symbol"], "exchange": data["exchange"],
            "price": data["price"], "display": f"{data['price']:,.2f}", "unit": "INR",
            "as_of": data["as_of"][:16].replace("T", " "), "source": data["source"], "metric": name + " share price"}
    citation = {"citation_id": "M1", "source_type": "MCP", "title": f"{name} ({data['exchange']}: {data['symbol']}) · {data['source']}",
                "excerpt": f"Last traded price ₹{data['price']:,.2f} at {card['as_of']} IST.", "source_ref": data["url"]}
    return {"ok": True, "answer": answer, "cards": [card], "citations": [citation],
            "followups": [f"How has {name} done over the last year?", f"Latest news on {name}", f"Compare {name} with Nifty 50"]}


def index_level(message: str) -> Optional[dict]:
    """'Where is the Nifty 50 today?' -> latest daily close, change on the day, and a chart."""
    if not _simple(message) or not _LEVEL_CUE.search(message):
        return None
    from app.data import instruments
    syms = [s for s in instruments.resolve(message) if instruments.describe(s)]
    if len(syms) != 1:
        return None
    sym = syms[0]
    info = instruments.describe(sym)
    # Gold / silver "in India", "per 10 grams", "in rupees" -> ₹ per 10 g / per kg, the same converted figure as the
    # Markets today ticker (golden M08 answered in USD per troy ounce).
    if sym in ("GC=F", "SI=F") and re.search(r"\b(?:india|indian|inr|rupees?|rs\.?|grams?|gm|10\s?g|kg|kilo)\b|₹", message, re.I):
        try:
            from app.services.markets_today import metal_inr
            t = metal_inr(sym)
        except Exception:
            t = None
        if t and t.get("value"):
            metal, per = ("Gold", "10 grams") if sym == "GC=F" else ("Silver", "kg")
            pct = t.get("change_pct") or 0.0
            answer = (f"**{metal}** is about **₹{t['value']:,.0f} per {per}** today, {'up' if pct >= 0 else 'down'} "
                      f"{abs(pct):.2f}% on the day [M1]. This is the international price converted to rupees "
                      f"(${t['usd_per_oz']:,.2f} per troy ounce × ₹{t['usd_inr']:.2f} per US$ ÷ 31.10 g × "
                      f"{'10' if sym == 'GC=F' else '1,000'}, 24-carat purity); shop prices in India add import duty and 3% GST, "
                      "so jewellers quote more.")
            card = {"type": "quote", "citation_id": "M1", "name": f"{metal} (₹ per {per})", "symbol": sym, "exchange": None,
                    "price": t["value"], "display": f"₹{t['value']:,.0f}", "unit": f"INR per {per}",
                    "as_of": t.get("as_of"), "source": "COMEX futures × USD/INR (Yahoo Finance public data)",
                    "metric": f"{metal} price in India"}
            citation = {"citation_id": "M1", "source_type": "MCP", "title": f"{metal} · COMEX futures and USD/INR, converted",
                        "excerpt": f"{t['formula']} = ₹{t['value']:,.0f}", "source_ref": "https://finance.yahoo.com/quote/" + sym + "/"}
            return {"ok": True, "answer": answer, "cards": [card], "citations": [citation],
                    "followups": [f"{metal} price chart for the last 6 months", "What is driving gold?" if sym == "GC=F" else "Gold price in India today",
                                  "How is the market today?"]}
    # The Markets today ticker's own snapshot first, so the page and the chat show one number (MASTER RUN 2, step 4).
    try:
        from app.services.markets_today import INDEX_CARDS, level
        snap = level(sym) if sym in {s for s, _ in INDEX_CARDS} else None
    except Exception:
        snap = None
    if snap and snap.get("price") and snap.get("previous_close"):
        from app.chat.series import _fmt
        unit = info.get("unit") or "points"
        pct = snap["change_pct"]
        when = (snap.get("as_of") or "")[:16].replace("T", " ")
        answer = (f"**{info['label']}** is at **{_fmt(snap['price'], unit)}**{f' (as of {when} IST)' if when else ''}, "
                  f"{'up' if pct >= 0 else 'down'} {abs(pct):.2f}% from the previous close of {_fmt(snap['previous_close'], unit)} [M1].")
        card = {"type": "quote", "citation_id": "M1", "name": info["label"], "symbol": sym, "exchange": None,
                "price": snap["price"], "display": f"{snap['price']:,.2f}", "unit": unit, "as_of": snap.get("as_of"),
                "source": "Yahoo Finance public chart data", "metric": info["label"] + " level"}
        citation = {"citation_id": "M1", "source_type": "MCP", "title": f"{info['label']} · Yahoo Finance public chart data (delayed)",
                    "excerpt": f"Level {snap['price']:,.2f}; previous close {snap['previous_close']:,.2f}.",
                    "source_ref": "https://finance.yahoo.com/quote/" + sym.replace("^", "%5E") + "/"}
        return {"ok": True, "answer": answer, "cards": [card], "citations": [citation],
                "followups": [f"{info['label']} chart for the last 6 months", "How is the market today?",
                              f"Why did {info['label']} move like this?"]}
    got = instruments.history(sym, 10)
    pts = got.get("series") or []
    if not got.get("available") or len(pts) < 2:
        return None
    last, prev = pts[-1], pts[-2]
    pct = (last["close"] - prev["close"]) / prev["close"] * 100 if prev["close"] else 0.0
    unit = info.get("unit") or "points"
    from app.chat.series import _day, _fmt
    answer = (f"**{info['label']}** closed at **{_fmt(last['close'], unit)}** on {_day(last['date'])}, "
              f"{'up' if pct >= 0 else 'down'} {abs(pct):.2f}% from the previous close of {_fmt(prev['close'], unit)} [M1].")
    card = {"type": "quote", "citation_id": "M1", "name": info["label"], "symbol": sym, "exchange": None,
            "price": last["close"], "display": f"{last['close']:,.2f}", "unit": unit,
            "as_of": last["date"], "source": got.get("source"), "metric": info["label"] + " level"}
    citation = {"citation_id": "M1", "source_type": "MCP", "title": f"{info['label']} daily closes · {got.get('source')}",
                "excerpt": f"Close {last['close']:,.2f} on {last['date']}; previous close {prev['close']:,.2f} on {prev['date']}.",
                "source_ref": got.get("url")}
    return {"ok": True, "answer": answer, "cards": [card], "citations": [citation],
            "followups": [f"{info['label']} chart for the last 6 months", "How is the market today?",
                          f"Why did {info['label']} move like this?"]}

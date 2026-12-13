"""Financial Research agent's news intelligence (P4.4): on by default in market mode, not gated on the word
"news". Trusted publishers, dated, de-duplicated, cached by the shared research cache."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor


def collect(symbols: list[str], *, fresh: bool = False, per_symbol: int = 3, budget_s: float = 20.0) -> dict:
    from app.data.web_research import search_company

    def one(symbol: str) -> dict:
        try:
            return {"symbol": symbol, **search_company(symbol, "news", fresh=fresh)}
        except Exception as exc:
            return {"symbol": symbol, "available": False, "reason": f"News search failed ({type(exc).__name__})."}

    # A 20 s budget: one slow search must not hold the whole Board (live: 60 s for one symbol).
    pool = ThreadPoolExecutor(max_workers=min(5, max(1, len(symbols))))
    futures = {s: pool.submit(one, s) for s in symbols[:5]}
    deadline = time.monotonic() + budget_s
    results = []
    for s, f in futures.items():
        try:
            results.append(f.result(timeout=max(0.1, deadline - time.monotonic())))
        except Exception:
            results.append({"symbol": s, "available": False, "reason": "The news search took too long and was skipped."})
    pool.shutdown(wait=False, cancel_futures=True)
    items, seen, limits = [], set(), []
    for r in results:
        if not r.get("available"):
            limits.append(f"{r['symbol']}: no recent dated news from a trusted publisher was found. {r.get('reason') or ''}".strip())
        kept = 0
        for s in r.get("sources") or []:
            url = s.get("url")
            if not url or url in seen or kept >= per_symbol:
                continue
            seen.add(url)
            kept += 1
            items.append({"symbol": r["symbol"], "date": str(s.get("publication_date") or "")[:10] or None,
                          "headline": str(s.get("title") or "").strip()[:200], "url": url,
                          "publisher": s.get("publisher"), "excerpt": str(s.get("excerpt") or "")[:600],
                          "tier": s.get("tier")})
    items.sort(key=lambda i: i["date"] or "", reverse=True)
    return {"available": bool(items), "items": items[:9], "limitations": limits,
            "classification": "Publisher narrative from dated pages; not audited figures or a forecast."}

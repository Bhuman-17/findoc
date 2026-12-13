"""Indian mutual fund facts: official NAV (AMFI) and point-to-point returns.

- Scheme list and latest NAV: AMFI's public daily NAV file (official source).
- NAV history for returns: mfapi.in, a public mirror of AMFI NAV history;
  every answer names it. Returns are computed here, in code, never by a model:
  point-to-point on NAV, CAGR for periods over one year; they exclude exit
  loads, stamp duty and taxes, and are past performance only.
- Expense ratio, holdings and ratings are not in these sources; the agent uses
  web search of AMC factsheets for those and says so.
Scheme list: in-process cache (the file is too large for the Redis payload
limit); per-scheme results: Upstash Redis (6 h) when configured.
"""
from __future__ import annotations

import re
import threading
import time
from datetime import date, datetime, timedelta

AMFI_URLS = ("https://www.amfiindia.com/spages/NAVAll.txt", "https://portal.amfiindia.com/spages/NAVAll.txt")
MFAPI_URL = "https://api.mfapi.in/mf/{code}"
_SCHEMES: tuple[float, list[dict]] | None = None
_LOCK = threading.Lock()
_SCHEME_TTL = 6 * 3600
_GENERIC = {"fund", "funds", "mutual", "mf", "scheme", "plan", "option", "the", "of", "nav", "returns", "return",
            "performance", "latest", "what", "is", "how", "has", "done", "and", "for", "india", "a", "an", "s"}
_VARIANT = {"direct", "regular", "growth", "idcw", "dividend", "payout", "reinvestment", "bonus"}


def parse_navall(text: str) -> list[dict]:
    """Parse AMFI NAVAll.txt rows (NAV and date are always the last two fields).

    Current file: code;ISIN1;ISIN2;Scheme Name;Plan;Option;NAV;date (8 fields).
    Older layout: code;ISIN1;ISIN2;name;NAV;date (6 fields). Name parts are joined
    as "Fund - Plan - Option", the same form as the older single name field.
    """
    rows, house = [], None
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(";")]
        if len(parts) >= 6 and parts[0].isdigit():
            try:
                nav = float(parts[-2])
                nav_date = datetime.strptime(parts[-1], "%d-%b-%Y").date()
            except ValueError:
                continue
            name = " - ".join(p for p in parts[3:-2] if p and p != "-")
            rows.append({"code": parts[0], "name": name, "nav": nav, "nav_date": nav_date.isoformat(), "fund_house": house})
        elif line.strip() and ";" not in line and "Mutual Fund" in line:
            house = line.strip()[:120]
    return rows


def _fetch_text(url: str, *, max_bytes: int = 12 * 1024 * 1024, seconds: float = 25) -> str:
    import httpx
    deadline, raw = time.monotonic() + seconds, bytearray()
    with httpx.Client(timeout=httpx.Timeout(15, connect=5), follow_redirects=False,
                      headers={"User-Agent": "FinDoc-Research/1.0"}) as client:
        with client.stream("GET", url) as response:
            if response.status_code != 200:
                raise ValueError(f"HTTP {response.status_code}")
            for chunk in response.iter_bytes():
                raw.extend(chunk)
                if len(raw) > max_bytes or time.monotonic() > deadline:
                    raise ValueError("Download budget exceeded")
    return raw.decode("utf-8", errors="replace")


def schemes(*, fetch=None) -> list[dict]:
    global _SCHEMES
    with _LOCK:
        if _SCHEMES and time.monotonic() - _SCHEMES[0] < _SCHEME_TTL:
            return _SCHEMES[1]
    fetch = fetch or _fetch_text
    last_error = None
    for url in AMFI_URLS:
        try:
            rows = parse_navall(fetch(url))
            if len(rows) > 100:
                with _LOCK:
                    _SCHEMES = (time.monotonic(), rows)
                return rows
        except Exception as exc:   # try the portal mirror of the same official file
            last_error = exc
    raise RuntimeError("AMFI NAV file unavailable") from last_error


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9&]+", (text or "").lower()) if t not in _GENERIC]


def search(query: str, rows: list[dict], limit: int = 5) -> list[dict]:
    """All distinctive query words must appear in the scheme name; variant words
    (direct/regular/growth/IDCW) pick the plan, defaulting to Direct + Growth."""
    words = _tokens(query)
    core = [w for w in words if w not in _VARIANT]
    if not core:
        return []
    wants_regular = "regular" in words
    wants_income = any(w in words for w in ("idcw", "dividend", "payout", "reinvestment"))
    scored = []
    for row in rows:
        name = row["name"].lower()
        # Numbers match whole numbers only: "Nifty 50" is not "Nifty 500" (live 2026-11-13).
        if not all(re.search(r"(?<![a-z0-9])" + re.escape(w) + (r"(?![0-9])" if w.isdigit() else ""), name) for w in core):
            continue
        plan_ok = ("regular" in name) == wants_regular or ("direct" not in name and "regular" not in name)
        income = bool(re.search(r"idcw|dividend|payout|reinvest|bonus", name))
        score = (0 if plan_ok else 1, 0 if income == wants_income else 1, len(name))
        scored.append((score, row))
    scored.sort(key=lambda x: x[0])
    return [r for _, r in scored[:limit]]


def point_to_point(history: list[tuple[date, float]], *, today: date | None = None) -> dict:
    """1y absolute; 3y and 5y CAGR. NAV on or before the anniversary, within 7 days."""
    if not history:
        return {}
    history = sorted(history)
    latest_day, latest_nav = history[-1]
    out = {}
    for years in (1, 3, 5):
        target = latest_day.replace(year=latest_day.year - years) if not (latest_day.month == 2 and latest_day.day == 29) \
            else latest_day.replace(year=latest_day.year - years, day=28)
        base = next(((d, v) for d, v in reversed(history) if d <= target), None)
        if base is None or (target - base[0]).days > 7 or base[1] <= 0:
            continue
        growth = latest_nav / base[1]
        value = growth - 1 if years == 1 else growth ** (1 / years) - 1
        out[f"{years}y"] = {"value_pct": round(value * 100, 2), "start_date": base[0].isoformat(), "start_nav": base[1],
                            "end_date": latest_day.isoformat(), "end_nav": latest_nav,
                            "method": "absolute" if years == 1 else "CAGR",
                            "formula": "end_nav / start_nav - 1" if years == 1 else f"(end_nav / start_nav) ** (1/{years}) - 1"}
    return out


def _history(code: str) -> tuple[list[tuple[date, float]], dict]:
    from app.data.transport import read_json
    data = read_json(MFAPI_URL.format(code=code), max_bytes=4 * 1024 * 1024, seconds=15)
    rows = []
    for item in data.get("data") or []:
        try:
            rows.append((datetime.strptime(item["date"], "%d-%m-%Y").date(), float(item["nav"])))
        except (KeyError, ValueError, TypeError):
            continue
    meta = data.get("meta") or {}
    return rows, {"category": str(meta.get("scheme_category") or "")[:120], "fund_house": str(meta.get("fund_house") or "")[:120]}


def fund_data(query: str, *, scheme_rows=None, history=None) -> dict:
    """Official NAV + computed returns for the best-matching scheme."""
    from app.services import cache_service as cache
    try:
        rows = scheme_rows if scheme_rows is not None else schemes()
    except RuntimeError:
        return {"available": False, "reason": "The official AMFI NAV file could not be retrieved."}
    matches = search(query, rows)
    if not matches:
        return {"available": False, "reason": "No Indian mutual fund scheme matched that name in the AMFI list."}
    best = matches[0]
    identity = {"code": best["code"], "nav_date": best["nav_date"], "v": 1}
    cached = None if history is not None else cache.get("fund-returns", identity)
    cache_hit = isinstance(cached, dict)
    if cache_hit:
        returns, meta = cached.get("returns") or {}, cached.get("meta") or {}
    else:
        try:
            points, meta = (history or _history)(best["code"])
            returns = point_to_point(points)
        except Exception:
            returns, meta = {}, {}
        if returns and history is None:
            cache.put("fund-returns", identity, {"returns": returns, "meta": meta}, ttl=6 * 3600)
    return {"available": True, "cache_hit": cache_hit, "scheme": {**best, **{k: v for k, v in meta.items() if v}},
            "returns": returns, "alternatives": [{"code": m["code"], "name": m["name"]} for m in matches[1:4]],
            "sources": [{"title": "AMFI daily NAV (official)", "url": AMFI_URLS[0], "as_of": best["nav_date"]},
                        *([{"title": "mfapi.in NAV history (public mirror of AMFI data)", "url": MFAPI_URL.format(code=best["code"])}] if returns else [])],
            "limitations": ["Point-to-point NAV returns; exclude exit loads, stamp duty and taxes; past performance is not a guide to future returns.",
                            "Expense ratio, holdings and ratings are not in these sources."]}

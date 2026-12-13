"""Open public-web search for the Ask FinDoc manager agent.

Discovery uses the existing Exa/Tavily adapter (research_providers.discover:
one bounded request, local quota/circuit breaker, usage records, no provider
answer synthesis). Unlike the curated issuer research path, any public HTTPS
publisher may be read, so the safety boundary moves to the fetcher:

- https only, port 443, no credentials or token-like query parameters;
- every hop (max 3 redirects) must resolve to public IP addresses only;
- bounded size/time; HTML only; scripts/navigation stripped;
- page text is untrusted data: it is returned as an excerpt for citation,
  never executed or treated as instructions;
- sources are tiered (regulator/exchange > issuer > major news > other web)
  and every source keeps its publisher, URL and publication date (or an
  explicit "date not verified").

Private uploads are never sent to search providers: the agent passes only the
user's public question text.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urljoin, urlsplit, urlunsplit

from app.core.settings import settings

_SECRET_KEYS = {"api_key", "apikey", "access_token", "token", "key", "secret", "password", "auth", "signature", "sig"}
REGULATOR_HOSTS = {
    "www.sebi.gov.in", "sebi.gov.in", "www.rbi.org.in", "rbi.org.in", "www.nseindia.com", "nseindia.com",
    "archives.nseindia.com", "nsearchives.nseindia.com", "www.bseindia.com", "bseindia.com", "www.amfiindia.com",
    "www.sec.gov", "sec.gov", "www.federalreserve.gov", "www.ecb.europa.eu", "www.imf.org", "www.worldbank.org",
    "data.worldbank.org", "www.mospi.gov.in", "www.pib.gov.in", "pib.gov.in",
}
MAJOR_NEWS_HOSTS = {
    "www.reuters.com", "www.bloomberg.com", "www.ft.com", "www.wsj.com", "www.cnbc.com", "www.economist.com",
    "economictimes.indiatimes.com", "www.business-standard.com", "www.livemint.com", "www.moneycontrol.com",
    "www.thehindubusinessline.com", "www.financialexpress.com", "www.ndtvprofit.com", "www.cnbctv18.com",
    "finance.yahoo.com", "www.marketwatch.com", "www.barrons.com",
}
TIER_RANK = {"regulator_exchange": 0, "issuer": 1, "major_news": 2, "web": 3}
# Search engines, provider pages and social/video platforms are not evidence.
SKIP_HOSTS = ("tavily.com", "exa.ai", "google.com", "bing.com", "duckduckgo.com", "facebook.com", "instagram.com",
              "x.com", "twitter.com", "linkedin.com", "youtube.com", "reddit.com", "quora.com", "pinterest.com",
              "tiktok.com", "medium.com", "wikipedia.org")


# Pages that are never financial evidence even when a search engine returns them
# (live run: a horoscope page was cited for "Latest news on Infosys").
OFF_TOPIC = re.compile(r"\b(?:horoscopes?|astrology|astrological|zodiac|rashifal|rashi|tarot|numerology|lottery|"
                       r"lucky numbers?|recipes?|celebrity gossip|match score|live score)\b", re.I)


def off_topic(title: str, url: str) -> bool:
    return bool(OFF_TOPIC.search(title or "") or OFF_TOPIC.search(re.sub(r"[-_/]+", " ", urlsplit(url).path or "")))


def skipped_host(host: str) -> bool:
    host = (host or "").lower()
    return any(host == h or host.endswith("." + h) for h in SKIP_HOSTS)
_CACHE: dict[tuple[str, str], tuple[float, dict]] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_TTL = 600


class UnsafeURL(ValueError):
    pass


def _host_is_public(host: str) -> bool:
    try:
        literal = ipaddress.ip_address(host)
        return literal.is_global
    except ValueError:
        pass
    rows = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    return bool(rows) and all(ipaddress.ip_address(row[4][0]).is_global for row in rows)


def safe_public_url(url: str, *, resolve: bool = True) -> str:
    if not isinstance(url, str) or len(url) > 2048:
        raise UnsafeURL("URL rejected")
    parts = urlsplit(url.strip())
    if parts.scheme != "https" or not parts.hostname or parts.port not in (None, 443) or parts.username or parts.password:
        raise UnsafeURL("Only public HTTPS publishers are read")
    if any(k.lower() in _SECRET_KEYS for k, _ in parse_qsl(parts.query, keep_blank_values=True)):
        raise UnsafeURL("Token-like query parameters are not followed")
    host = parts.hostname.lower().rstrip(".")
    if host == "localhost" or host.endswith((".local", ".internal", ".localhost")):
        raise UnsafeURL("Local hosts are not read")
    if resolve and not _host_is_public(host):
        raise UnsafeURL("Publisher address is not public")
    return urlunsplit((parts.scheme, parts.netloc, parts.path or "/", parts.query, ""))


def canonical(url: str) -> str:
    p = urlsplit(url)
    return urlunsplit(("https", (p.hostname or "").lower(), p.path.rstrip("/") or "/", "", ""))


def trust_tier(host: str, issuer_hosts: set[str] | None = None) -> str:
    host = (host or "").lower()
    if host in REGULATOR_HOSTS or host.endswith((".gov.in", ".gov", ".nic.in")):
        return "regulator_exchange"
    if host in (issuer_hosts or set()):
        return "issuer"
    if host in MAJOR_NEWS_HOSTS:
        return "major_news"
    return "web"


def _issuer_hosts() -> set[str]:
    try:
        from app.data.web_research import HOSTS, NEWS_HOSTS, GLOBAL_NEWS_HOSTS
        return set(HOSTS) - set(NEWS_HOSTS) - set(GLOBAL_NEWS_HOSTS) - REGULATOR_HOSTS
    except Exception:
        return set()


def _published(soup) -> str | None:
    for attrs in ({"property": "article:published_time"}, {"itemprop": "datePublished"}, {"name": "pubdate"},
                  {"name": "publish-date"}, {"name": "date"}):
        tag = soup.find("meta", attrs=attrs)
        if tag and (tag.get("content") or tag.get("datetime")):
            return str(tag.get("content") or tag.get("datetime"))[:100]
    for block in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            data = json.loads(block.string or "")
            rows = data if isinstance(data, list) else data.get("@graph", [data])
            value = next((r["datePublished"] for r in rows if isinstance(r, dict) and isinstance(r.get("datePublished"), str)), None)
            if value:
                return value[:100]
        except (ValueError, TypeError, AttributeError):
            continue
    stamp = soup.find("time")
    if stamp and stamp.get("datetime"):
        return str(stamp.get("datetime"))[:100]
    return None


def parse_html(raw: bytes, url: str, *, max_chars: int = 20000) -> dict:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(raw, "html.parser")
    heading = soup.find("h1") or soup.find("title")
    title = heading.get_text(" ", strip=True)[:240] if heading else urlsplit(url).hostname
    published = _published(soup)
    for node in soup(["script", "style", "nav", "footer", "header", "aside", "form", "noscript", "iframe"]):
        node.decompose()
    blocks = [p.get_text(" ", strip=True) for p in soup.find_all(["p", "li", "h2", "h3"])]
    blocks = [b for b in blocks if len(b) > 30]
    # Key facts often sit in short table rows ("Expense ratio | 0.69%"): keep rows with a figure.
    for row in soup.find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in row.find_all(["th", "td"])]
        line = " | ".join(c for c in cells if c)
        if 8 <= len(line) <= 400 and re.search(r"\d", line):
            blocks.append(line + ".")
    text = " ".join(blocks) or soup.get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    return {"title": title, "publication_date": published,
            "date_basis": "Publisher metadata" if published else "Publication date not verified",
            "excerpt": text[:max_chars]}


_STOP = {"the", "and", "for", "what", "whats", "what's", "how", "has", "have", "with", "from", "this", "that", "are", "was",
         "its", "of", "is", "in", "on", "to", "a", "an", "latest", "about", "tell", "me", "much", "does", "did", "over"}


def focus_excerpt(text: str, query: str, limit: int = 3500) -> str:
    """Keep the passages that answer the question (live run: the factsheet's expense ratio sat
    beyond the first 3,500 characters). Short pages are returned unchanged; order is preserved."""
    text = text or ""
    if len(text) <= limit:
        return text
    terms = {t for t in re.findall(r"[a-z0-9]+", (query or "").lower()) if len(t) >= 3 and t not in _STOP}
    parts = [p for p in re.split(r"(?<=[.!?])\s+", text) if p.strip()]
    chunks, buf = [], ""
    for p in parts:
        if buf and len(buf) + len(p) > 350:
            chunks.append(buf)
            buf = ""
        buf = (buf + " " + p).strip()
    if buf:
        chunks.append(buf)

    def score(chunk: str) -> float:
        low = chunk.lower()
        hits = sum(1 for t in terms if t in low)
        return hits + (0.5 if hits and re.search(r"\d", chunk) else 0)

    keep, used = {0}, len(chunks[0])
    for i in sorted(range(1, len(chunks)), key=lambda i: (-score(chunks[i]), i)):
        if score(chunks[i]) <= 0 or used + len(chunks[i]) + 1 > limit:
            continue
        keep.add(i)
        used += len(chunks[i]) + 1
    out = " ".join(chunks[i] for i in sorted(keep))
    return out[:limit]


def _check_peer(response) -> None:
    """Close the DNS-rebinding window: the address actually connected to must be
    public too, not only the one resolved during validation. Through an explicit
    HTTPS proxy the peer is the proxy, so the check is left to the proxy."""
    if os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy"):
        return
    stream = (getattr(response, "extensions", None) or {}).get("network_stream")
    if stream is None:
        return
    try:
        peer = stream.get_extra_info("server_addr")
    except Exception:
        return
    if peer and not ipaddress.ip_address(peer[0]).is_global:
        raise UnsafeURL("Publisher connection resolved to a non-public address")


def fetch_page(url: str, *, client: "httpx.Client | None" = None, max_bytes: int = 1024 * 1024, budget_s: float = 10.0) -> dict:
    import httpx
    url = safe_public_url(url)
    owns = client is None
    client = client or httpx.Client(timeout=httpx.Timeout(7, connect=3), follow_redirects=False,
                                    headers={"User-Agent": "FinDoc-Research/1.0", "Accept": "text/html"})
    deadline = time.monotonic() + budget_s
    try:
        for _hop in range(4):
            raw = bytearray()
            with client.stream("GET", url) as response:
                _check_peer(response)
                if response.status_code in (301, 302, 303, 307, 308):
                    url = safe_public_url(urljoin(url, response.headers.get("location", "")))
                    continue
                if response.status_code != 200:
                    raise ValueError(f"Publisher returned HTTP {response.status_code}")
                if "text/html" not in response.headers.get("content-type", ""):
                    raise ValueError("Only HTML pages are read")
                for chunk in response.iter_bytes():
                    raw.extend(chunk)
                    if len(raw) > max_bytes or time.monotonic() > deadline:
                        raise ValueError("Page retrieval budget exceeded")
            page = parse_html(bytes(raw), url)
            host = urlsplit(url).hostname or ""
            return {"url": url, "publisher": host, **page,
                    "retrieved_at": datetime.now(timezone.utc).isoformat(),
                    "classification": "Untrusted public web text; not audited financial statements."}
        raise ValueError("Too many redirects")
    finally:
        if owns:
            client.close()


def _providers() -> list[str]:
    configured = [name for name, key in (("Tavily", settings.tavily_api_key), ("Exa", settings.exa_api_key)) if key]
    preference = (settings.web_research_provider or "tavily").lower()
    if preference == "exa":
        configured.sort(key=lambda p: p != "Exa")
    elif preference == "tavily":
        configured.sort(key=lambda p: p != "Tavily")
    return configured if preference == "hybrid" else configured[:2]


def web_search(query: str, *, recency: str = "month", max_pages: int = 3, discover=None, fetch=None) -> dict:
    """Search, de-duplicate, rank by trust tier, read the top pages in parallel."""
    query = re.sub(r"\s+", " ", str(query or "")).strip()[:300]
    recency = recency if recency in ("day", "week", "month", "year") else "month"
    if not query:
        return {"available": False, "sources": [], "reason": "Empty search query"}
    key = (query.lower(), recency)
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if hit and time.monotonic() - hit[0] < _CACHE_TTL:
            return {**hit[1], "cache_hit": True}
    providers = _providers()
    if not providers:
        return {"available": False, "sources": [], "reason": "No web search provider is configured (Tavily or Exa key)."}
    # Shared L2 cache and budget (Upstash Redis) across users and API processes;
    # both fail open to the local cache and the provider's local quota.
    from app.services import cache_service as cache
    identity = {"query": key[0], "recency": recency, "providers": providers, "max_pages": max_pages, "v": 1}
    shared = cache.get("open-web", identity)
    if isinstance(shared, dict) and shared.get("sources"):
        with _CACHE_LOCK:
            _CACHE[key] = (time.monotonic(), shared)
        return {**shared, "cache_hit": True, "cache_layer": "redis", "usage": []}
    if not cache.admit("open-web", limit=settings.open_web_searches_per_minute, seconds=60):
        return {"available": False, "sources": [], "reason": "The shared web-search budget is reached; retry in a minute."}
    if discover is None:
        from app.data.research_providers import discover
    fetch = fetch or fetch_page
    # The shared adapter supports week/month/year windows; "day" uses the week
    # window and the answer is told to prefer the newest dated sources.
    window = "week" if recency == "day" else recency
    plan = {"query": query, "topic": "news" if recency in ("day", "week") else "general",
            "time_range": window, "search_depth": "basic", "include_domains": [], "max_results": 5}
    with ThreadPoolExecutor(max_workers=len(providers)) as pool:
        found = list(pool.map(lambda p: (p, discover(p, plan)), providers))
    candidates, seen, usage, reasons = [], set(), [], []
    issuer_hosts = _issuer_hosts()
    for provider, result in found:
        usage.extend(result.get("usage") or [])
        if not result.get("provider_accepted"):
            reasons.append(result.get("reason") or provider + " unavailable")
            continue
        for order, item in enumerate(result.get("results") or []):
            try:
                url = safe_public_url(item["url"], resolve=False)
            except (UnsafeURL, KeyError, TypeError):
                continue
            ident = canonical(url)
            if ident in seen:
                continue
            seen.add(ident)
            host = urlsplit(url).hostname or ""
            if skipped_host(host) or off_topic(item.get("title") or "", url):
                continue
            candidates.append({"url": url, "search_title": item.get("title") or "", "provider": provider,
                               "search_date": item.get("published_date"), "tier": trust_tier(host, issuer_hosts),
                               "order": order})
    candidates.sort(key=lambda c: (TIER_RANK[c["tier"]], c["order"]))
    sources, failures = [], 0

    def read(candidate):
        try:
            page = fetch(candidate["url"])
            if len(page.get("excerpt") or "") < 80 or off_topic(page.get("title") or "", candidate["url"]):
                return None
            page = {**page, "excerpt": focus_excerpt(page.get("excerpt") or "", query)}
            from app.data.news_quality import display_date
            return {**page, "tier": candidate["tier"], "provider": candidate["provider"],
                    "publication_date": display_date(page.get("publication_date")) or display_date(candidate.get("search_date")),
                    "date_basis": page.get("date_basis") if display_date(page.get("publication_date")) else
                    ("Search provider date" if display_date(candidate.get("search_date")) else "Publication date not verified")}
        except Exception:
            return None

    pool_size = min(max_pages + 2, len(candidates)) or 1
    with ThreadPoolExecutor(max_workers=pool_size) as pool:
        for page in pool.map(read, candidates[: max_pages + 2]):
            if page and len(sources) < max_pages:
                sources.append(page)
            elif not page:
                failures += 1
    result = {"available": bool(sources), "sources": sources, "query": query, "recency": recency,
              "providers": [p for p, _ in found], "candidates": len(candidates), "unreadable": failures,
              "usage": usage, "reason": None if sources else ("; ".join(reasons) or "No readable public page was found."),
              "cache_hit": False}
    if sources:
        with _CACHE_LOCK:
            if len(_CACHE) > 128:
                _CACHE.pop(next(iter(_CACHE)))
            _CACHE[key] = (time.monotonic(), result)
        cache.put("open-web", identity, {**result, "usage": []}, ttl=900 if recency in ("day", "week") else 6 * 3600)
    return result

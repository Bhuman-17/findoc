"""Static NSE catalog for the Markets today, Compare companies and Portfolio check-up pages.

Identification only (symbol, name, sector, asset type, aliases): every price, figure and return still comes
from a live source and is validated there. The Nifty 50 list is the NSE constituent list as of the
September 2025 rebalance (stated on the page as such); it is used for the gainers/losers table only.
No network, no model; names users type ("Dr. Reddy's", "Zomato", "L&T", "HUL") resolve here first.
"""
from __future__ import annotations

import re

NIFTY50_AS_OF = "Sep 2025 NSE rebalance"

# symbol: (name, sector, extra aliases)
_STOCKS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "ADANIENT": ("Adani Enterprises", "Metals & Mining", ()),
    "ADANIPORTS": ("Adani Ports and SEZ", "Infrastructure", ("adani ports",)),
    "APOLLOHOSP": ("Apollo Hospitals", "Healthcare", ("apollo",)),
    "ASIANPAINT": ("Asian Paints", "Consumer", ("asian paints",)),
    "AXISBANK": ("Axis Bank", "Banks", ("axis",)),
    "BAJAJ-AUTO": ("Bajaj Auto", "Auto", ()),
    "BAJFINANCE": ("Bajaj Finance", "Financial Services", ("bajaj fin",)),
    "BAJAJFINSV": ("Bajaj Finserv", "Financial Services", ()),
    "BEL": ("Bharat Electronics", "Capital Goods", ()),
    "BHARTIARTL": ("Bharti Airtel", "Telecom", ("airtel",)),
    "CIPLA": ("Cipla", "Pharma", ()),
    "COALINDIA": ("Coal India", "Energy", ()),
    "DRREDDY": ("Dr. Reddy's Laboratories", "Pharma", ("dr reddy", "dr reddys", "dr. reddy", "dr. reddy's", "dr reddy's")),
    "EICHERMOT": ("Eicher Motors", "Auto", ("royal enfield",)),
    "ETERNAL": ("Eternal (Zomato)", "Consumer Services", ("zomato", "eternal")),
    "GRASIM": ("Grasim Industries", "Cement", ()),
    "HCLTECH": ("HCL Technologies", "IT", ("hcl tech", "hcl")),
    "HDFCBANK": ("HDFC Bank", "Banks", ()),
    "HDFCLIFE": ("HDFC Life Insurance", "Financial Services", ("hdfc life",)),
    "HINDALCO": ("Hindalco Industries", "Metals & Mining", ()),
    "HINDUNILVR": ("Hindustan Unilever", "FMCG", ("hul", "hindustan unilever")),
    "ICICIBANK": ("ICICI Bank", "Banks", ()),
    "INDIGO": ("InterGlobe Aviation (IndiGo)", "Consumer Services", ("indigo", "interglobe")),
    "INFY": ("Infosys", "IT", ()),
    "ITC": ("ITC", "FMCG", ()),
    "JIOFIN": ("Jio Financial Services", "Financial Services", ("jio financial",)),
    "JSWSTEEL": ("JSW Steel", "Metals & Mining", ()),
    "KOTAKBANK": ("Kotak Mahindra Bank", "Banks", ("kotak", "kotak bank")),
    "LT": ("Larsen & Toubro", "Infrastructure", ("l&t", "l and t", "larsen")),
    "M&M": ("Mahindra & Mahindra", "Auto", ("mahindra", "m and m")),
    "MARUTI": ("Maruti Suzuki", "Auto", ("maruti",)),
    "MAXHEALTH": ("Max Healthcare", "Healthcare", ()),
    "NESTLEIND": ("Nestle India", "FMCG", ("nestle",)),
    "NTPC": ("NTPC", "Power", ()),
    "ONGC": ("Oil and Natural Gas Corporation", "Energy", ("ongc",)),
    "POWERGRID": ("Power Grid Corporation", "Power", ("power grid",)),
    "RELIANCE": ("Reliance Industries", "Energy", ("reliance", "ril")),
    "SBILIFE": ("SBI Life Insurance", "Financial Services", ("sbi life",)),
    "SBIN": ("State Bank of India", "Banks", ("sbi", "state bank")),
    "SHRIRAMFIN": ("Shriram Finance", "Financial Services", ()),
    "SUNPHARMA": ("Sun Pharmaceutical", "Pharma", ("sun pharma",)),
    "TATACONSUM": ("Tata Consumer Products", "FMCG", ("tata consumer",)),
    "TMPV": ("Tata Motors Passenger Vehicles", "Auto", ("tata motors",)),
    "TATASTEEL": ("Tata Steel", "Metals & Mining", ()),
    "TCS": ("Tata Consultancy Services", "IT", ("tcs",)),
    "TECHM": ("Tech Mahindra", "IT", ()),
    "TITAN": ("Titan Company", "Consumer", ("titan",)),
    "TRENT": ("Trent", "Consumer", ()),
    "ULTRACEMCO": ("UltraTech Cement", "Cement", ("ultratech",)),
    "WIPRO": ("Wipro", "IT", ()),
    # Not in the Nifty 50 list above, but named in common questions.
    "BERGEPAINT": ("Berger Paints", "Consumer", ("berger", "berger paints")),
    "PIDILITIND": ("Pidilite Industries", "Consumer", ("pidilite",)),
    "DIXON": ("Dixon Technologies", "Consumer Durables", ("dixon",)),
    "HEROMOTOCO": ("Hero MotoCorp", "Auto", ("hero",)),
    "INDUSINDBK": ("IndusInd Bank", "Banks", ("indusind",)),
    "TATAPOWER": ("Tata Power", "Power", ()),
    "ADANIGREEN": ("Adani Green Energy", "Power", ()),
    "DLF": ("DLF", "Realty", ()),
    "DIVISLAB": ("Divi's Laboratories", "Pharma", ("divis", "divi's")),
    "LUPIN": ("Lupin", "Pharma", ()),
    "BRITANNIA": ("Britannia Industries", "FMCG", ()),
    "DABUR": ("Dabur India", "FMCG", ()),
    "BANKBARODA": ("Bank of Baroda", "Banks", ()),
    "HAL": ("Hindustan Aeronautics", "Capital Goods", ()),
    "HAVELLS": ("Havells India", "Consumer Durables", ()),
    "LTIM": ("LTIMindtree", "IT", ()),
    "VEDL": ("Vedanta", "Metals & Mining", ("vedanta",)),
    "BPCL": ("Bharat Petroleum", "Energy", ()),
    "IRCTC": ("IRCTC", "Consumer Services", ()),
}
NIFTY50 = tuple(list(_STOCKS)[:50])

# Exchange-traded funds: listed like stocks, but the asset type is what the portfolio check groups by.
_ETFS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "GOLDBEES": ("Nippon India ETF Gold BeES", "Gold", ("gold etf", "goldbees", "gold bees")),
    "SILVERBEES": ("Nippon India Silver ETF", "Silver", ("silver etf", "silverbees")),
    "LIQUIDBEES": ("Nippon India ETF Liquid BeES", "Cash & liquid", ("liquid etf", "liquidbees", "liquid bees")),
    "NIFTYBEES": ("Nippon India ETF Nifty 50 BeES", "Equity index fund", ("niftybees", "nifty etf")),
    "BANKBEES": ("Nippon India ETF Nifty Bank BeES", "Equity index fund", ("bankbees",)),
}

ASSET_TYPES = {"Gold": "Gold", "Silver": "Silver", "Cash & liquid": "Cash & liquid", "Equity index fund": "Equity fund"}


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9&]+", " ", str(text or "").lower().replace("'", "")).strip()


_INDEX: dict[str, str] = {}
for _sym, (_name, _sector, _aliases) in {**_STOCKS, **_ETFS}.items():
    for _alias in (_sym, _name, *_aliases):
        _INDEX.setdefault(_key(_alias), _sym)
    _base = re.sub(r"\b(limited|ltd|industries|india|company|corporation|laboratories)\b", "", _key(_name)).strip()
    if len(_base) >= 4:
        _INDEX.setdefault(re.sub(r"\s+", " ", _base), _sym)
_SUFFIX = re.compile(r"\b(?:ltd|limited|share|shares|stock|nse|bse|equity|eq)\b")


def info(symbol: str) -> dict | None:
    sym = str(symbol or "").upper()
    if sym in _STOCKS:
        name, sector, _ = _STOCKS[sym]
        return {"symbol": sym, "name": name, "sector": sector, "asset_type": "Stock", "nifty50": sym in NIFTY50}
    if sym in _ETFS:
        name, kind, _ = _ETFS[sym]
        return {"symbol": sym, "name": name, "sector": kind, "asset_type": ASSET_TYPES.get(kind, kind), "nifty50": False}
    return None


def resolve(text: str) -> dict | None:
    """One catalog entry for a typed name or ticker, or None (callers then try mutual funds or say so)."""
    raw = str(text or "").strip()
    if not raw:
        return None
    if raw.upper().removesuffix(".NS").removesuffix(".BO") in {**_STOCKS, **_ETFS}:
        return info(raw.upper().removesuffix(".NS").removesuffix(".BO"))
    k = re.sub(r"\s+", " ", _SUFFIX.sub(" ", _key(re.sub(r"\(.*?\)", " ", raw)))).strip()
    for candidate in (k, _key(raw)):
        if candidate in _INDEX:
            return info(_INDEX[candidate])
    # "Eternal (Zomato)" / "Zomato (Eternal)": try the bracketed name too.
    for inner in re.findall(r"\(([^)]+)\)", raw):
        hit = _INDEX.get(_key(inner))
        if hit:
            return info(hit)
    return None


def sector_of(symbol: str) -> str:
    entry = info(symbol)
    return entry["sector"] if entry else "Other"


def find_in_text(text: str) -> list[str]:
    """Catalog stocks named in free text, in the order they appear ("careful: Asian Paints, Pidilite, Titan").
    Multi-word names match in any case; one-word names must be written capitalised ("Titan", "Trent") so
    ordinary words ("hero", "titan of industry") do not select a stock."""
    return [sym for sym, _s, _e in find_spans_in_text(text)]


def find_spans_in_text(text: str) -> list[tuple[str, int, int]]:
    """find_in_text with each match's (start, end) in the text."""
    raw = str(text or "")
    low = raw.lower().replace("'", "")
    hits: dict[str, tuple[int, int]] = {}
    for sym, (name, _sector, aliases) in _STOCKS.items():
        for alias in (name, *aliases):
            a = alias.replace("'", "")
            if len(a.split()) > 1:
                m = re.search(r"(?<![a-z0-9])" + r"\s+".join(map(re.escape, a.lower().split())) + r"(?![a-z0-9])", low)
            elif len(a) >= 4:
                m = re.search(r"(?<![A-Za-z0-9])" + re.escape(a[0].upper() + a[1:]) + r"(?![A-Za-z0-9])", raw.replace("'", ""))
            else:
                m = None
            if m and (sym not in hits or m.end() - m.start() > hits[sym][1] - hits[sym][0]):
                hits[sym] = (m.start(), m.end())
    # "Kotak Mahindra Bank" must not also select Mahindra & Mahindra: a match inside a longer one is dropped.
    keep = {s: span for s, span in hits.items()
            if not any(o != s and (os_ <= span[0] and span[1] <= oe) and (oe - os_) > (span[1] - span[0]) for o, (os_, oe) in hits.items())}
    return [(s, keep[s][0], keep[s][1]) for s in sorted(keep, key=lambda s: keep[s][0])]

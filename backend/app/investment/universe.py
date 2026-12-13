"""Curated research universe, not a live exchange-wide screener or a recommendation."""
import re

# BSE provider identifiers are explicit; NSE-style aliases are labels, not NSE quotes.
_ROWS = [
 ('RELIANCE','Reliance Industries','energy',['energy','oil','diversified']),
 ('ONGC','Oil and Natural Gas Corporation','energy',['energy','oil','gas']),
 ('TCS','Tata Consultancy Services','technology',['technology','it','software']),
 ('INFY','Infosys','technology',['technology','it','software']),
 ('WIPRO','Wipro','technology',['technology','it','software']),
 ('HDFCBANK','HDFC Bank','financials',['financials','banking','banks']),
 ('ICICIBANK','ICICI Bank','financials',['financials','banking','banks']),
 ('SBIN','State Bank of India','financials',['financials','banking','banks','public sector']),
 ('ADANIGREEN','Adani Green Energy','renewables',['renewables','renewable energy','green energy','solar']),
 ('SUZLON','Suzlon Energy','renewables',['renewables','renewable energy','wind']),
 ('TATAPOWER','Tata Power','renewables',['renewables','renewable energy','power','electricity']),
 ('NTPC','NTPC','utilities',['utilities','power','electricity','energy transition']),
 ('POWERGRID','Power Grid Corporation','utilities',['utilities','power','transmission']),
 ('SUNPHARMA','Sun Pharmaceutical Industries','healthcare',['healthcare','pharma','pharmaceuticals']),
 ('DRREDDY','Dr Reddys Laboratories','healthcare',['healthcare','pharma','pharmaceuticals']),
 ('CIPLA','Cipla','healthcare',['healthcare','pharma','pharmaceuticals']),
 ('MARUTI','Maruti Suzuki India','automotive',['automotive','auto','cars','mobility']),
 ('M&M','Mahindra and Mahindra','automotive',['automotive','auto','mobility','electric vehicles']),
 ('ITC','ITC','consumer',['consumer','fmcg','consumer goods']),
 ('HINDUNILVR','Hindustan Unilever','consumer',['consumer','fmcg','consumer goods']),
 ('NESTLEIND','Nestle India','consumer',['consumer','fmcg','food']),
 ('LT','Larsen and Toubro','infrastructure',['infrastructure','construction','engineering']),
 ('ULTRACEMCO','UltraTech Cement','infrastructure',['infrastructure','cement','construction']),
 ('BHARTIARTL','Bharti Airtel','telecom',['telecom','telecommunications']),
 ('TATASTEEL','Tata Steel','metals',['metals','steel','materials']),
 ('JIOFIN','Jio Financial Services','financial_services',['financial services','nonbank finance']),
 ('HINDALCO','Hindalco Industries','metals',['metals','aluminium','materials']),
]
UNIVERSE = {symbol: {'symbol':symbol,'name':name,'sector':sector,'themes':tags,
                     'provider_symbol':symbol+'.BSE','exchange':'BSE','currency':'INR'}
            for symbol,name,sector,tags in _ROWS}
UNIVERSE['JIOPLATFORMS']={'symbol':'JIOPLATFORMS','name':'Jio Platforms (Jio IPO)','sector':'telecom','themes':['telecom','ipo'],'provider_symbol':None,'exchange':'IPO research - listing unverified','currency':'INR'}
CURATED_SYMBOLS=frozenset(UNIVERSE)
SECTORS = sorted({row['sector'] for row in UNIVERSE.values()})
DEFAULT_SYMBOLS = ['RELIANCE','TCS','HDFCBANK']


def canonical_symbol(value: str) -> str:
    name = str(value).strip().upper()
    for suffix in ('.BSE','.NS','.BO'):
        if name.endswith(suffix): name=name[:-len(suffix)]
    if name not in UNIVERSE:
        row=listed_companies().get(name)
        if row:UNIVERSE[name]=dict(row)
        else:raise ValueError('No verified company identity was found in the dated Indian-company catalog: '+name[:30]+'. Specify the exact listed symbol or IPO company; no company was substituted.')
    return name


def discover(query: str = '', sectors: list[str] | None = None, symbols: list[str] | None = None) -> dict:
    text=re.sub(r'[-\u2013\u2014]',' ',query.lower())
    explicit=[canonical_symbol(s) for s in (symbols or [])]
    named=[s for s,row in UNIVERSE.items() if re.search(r'(?<![a-z0-9])'+re.escape(s.lower())+r'(?![a-z0-9])',text)
           or row['name'].lower() in text]
    # Every named listing counts, in the order written (live 13 Nov: "Reliance ...; Bajaj Finance ...; Asian Paints"
    # kept only the curated two when any curated company was named).
    from app.data import nse_catalog
    named=list(dict.fromkeys(named+named_listed_symbols(query)))
    clean=lambda n:re.sub(r'\s+(?:limited|ltd)\.?$','',str(n),flags=re.I).lower()
    # "Bank of India" inside "State Bank of India" is not a second company.
    named=[s for s in named if not any(t!=s and clean(UNIVERSE[s]['name']) in clean(UNIVERSE[t]['name'])
                                       and clean(UNIVERSE[t]['name']) in text for t in named)]
    def first_seen(s):
        names=[s.lower(),clean(UNIVERSE[s]['name'])]+[a.lower() for a in (nse_catalog._STOCKS.get(s,('',None,()))[2])]
        hits=[m.start() for n in names if n for m in [re.search(r'(?<![a-z0-9])'+re.escape(n)+r'(?![a-z0-9])',text)] if m]
        return min(hits) if hits else 10**6
    named.sort(key=first_seen)
    themes=set(sectors or [])
    spans=[(match.start(),match.end(),row['sector']) for row in UNIVERSE.values() for tag in row['themes']
           for match in re.finditer(r'\b'+re.escape(tag)+r'\b',text)]
    # 'energy' inside 'renewable energy' must not add unrelated oil companies.
    themes.update(sector for start,end,sector in spans if not any(a<=start and b>=end and b-a>end-start for a,b,_ in spans))
    matches=[s for s,row in UNIVERSE.items() if row['sector'] in themes or set(row['themes']) & themes]
    chosen=list(dict.fromkeys(explicit or named or matches or DEFAULT_SYMBOLS))[:5]
    return {'symbols':chosen,'sectors':sorted(themes),'candidates':[UNIVERSE[s] for s in (matches or named or list(UNIVERSE))],
            'selection_reason':'Named companies' if explicit or named else 'Theme match' if matches else 'Illustrative diversified research shortlist',
            'coverage':'Curated Indian-company universe; not an exhaustive NSE/BSE screener. Theme tags are research categories, not verified revenue exposure.',
            'assumptions':['Review the shortlist and period; no holdings or investment suitability are inferred.']}


from functools import lru_cache

@lru_cache(maxsize=1)
def listed_companies():
    """Dated official exchange identity snapshot; no guessed provider identifiers."""
    import csv
    from pathlib import Path
    rows={}
    with (Path(__file__).parent/'reference'/'nse_equities.csv').open(encoding='utf-8-sig',newline='') as handle:
        for raw in csv.DictReader(handle):
            row={k.strip():v.strip() for k,v in raw.items()}
            symbol=row.get('SYMBOL','')
            if row.get('SERIES')!='EQ' or not re.fullmatch(r'[A-Z0-9&-]{1,25}',symbol) or not re.fullmatch(r'IN[A-Z0-9]{10}',row.get('ISIN NUMBER','')):continue
            rows[symbol]={'symbol':symbol,'name':row['NAME OF COMPANY'],'sector':'other','themes':[],
                'provider_symbol':None,'public_symbol':symbol+'.NS','exchange':'NSE','currency':'INR',
                'isin':row['ISIN NUMBER'],'identity_as_of':'2026-10-17',
                'identity_source':'https://archives.nseindia.com/content/equities/EQUITY_L.csv'}
    return rows


@lru_cache(maxsize=1)
def _listing_patterns():
    patterns=[]
    for symbol,row in listed_companies().items():
        name=re.sub(r'\s+(?:limited|ltd)\.?$','',row['name'],flags=re.I)
        name=' '.join(re.findall(r'[a-z0-9&-]+',name.lower()))
        patterns.append((symbol,re.compile(r'(?<![a-z0-9])'+re.escape(symbol.lower())+r'(?![a-z0-9])') if len(symbol)>=3 else None,
                         re.compile(r'(?<![a-z0-9])'+re.escape(name)+r'(?![a-z0-9])') if len(name)>=5 else None))
    return patterns


def named_listed_symbols(query):
    text=' '.join(re.findall(r'[a-z0-9&-]+',query.lower()))
    found=[]
    for symbol,ticker,name in _listing_patterns():
        matched=ticker.search(text) if ticker else None
        # Ordinary words such as "focus" must not select the FOCUS stock.
        explicit=bool(matched and (symbol in CURATED_SYMBOLS or query.strip().upper()==symbol or symbol in re.findall(r'[A-Z0-9&-]+',query)
            or re.search(r'\b(?:in|into|compare|evaluate|research|symbol)\s+'+re.escape(symbol)+r'\b',query,re.I)))
        if explicit or (name and name.search(text)):
            canonical_symbol(symbol);found.append(symbol)
    # Short names people type ("Pidilite", "Titan", "Dixon Technologies") are not the exchange's legal names
    # ("Pidilite Industries", "Titan Company", "Dixon Technologies (India)"): the NSE catalog fills the gap
    # (live 13 Nov: a three-company request ran on one company).
    from app.data.nse_catalog import find_in_text
    listed=listed_companies()
    for symbol in find_in_text(query):
        if symbol in listed and symbol not in found:
            canonical_symbol(symbol);found.append(symbol)
    return found

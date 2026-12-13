"""Deterministic news identity, dating and issuer-focused presentation; no fetches."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def concise_excerpt(text,limit=420):
    """Prefer complete source sentences; never generate a replacement claim."""
    text=' '.join(str(text).split())
    if len(text)<=limit:return text
    sentences=re.split(r'(?<=[.!?])\s+',text)
    selected=[]
    for sentence in sentences:
        if sum(len(s)+1 for s in selected)+len(sentence)>limit:break
        selected.append(sentence)
    return ' '.join(selected) if selected else text[:limit].rsplit(' ',1)[0]+'…'


def is_static_quote_page(title):
    """A company quote landing page is not a dated financial development.

    Event headlines such as 'share price falls after results' remain eligible.
    Do not infer a publication date from a quote page's last update.
    """
    title=str(title)
    if re.search(r'\b(?:jumps?|rall(?:y|ies)|falls?|rises?|surges?|drops?|slumps?|earnings|results?|announces?|boosts?|lifts?|drives?)\b',title,re.I):
        return False
    return bool(re.search(r'\b(?:share|stock)\s+price(?:\s+(?:today|live))?\s*$',title,re.I))


def article_identity(url: str) -> str:
    parsed=urlsplit(url)
    query=[(k,v) for k,v in parse_qsl(parsed.query,keep_blank_values=True)
        if not k.lower().startswith('utm_') and k.lower() not in ('fbclid','gclid')]
    canonical=urlunsplit((parsed.scheme.lower(),parsed.netloc.lower(),parsed.path.rstrip('/') or '/',urlencode(sorted(query)),''))
    return hashlib.sha256(canonical.encode()).hexdigest()


def parse_publication_date(value):
    """Parse publisher date metadata, including malformed suffixes such as 'IST.000Z'."""
    if not value:
        return None
    raw=str(value).strip()[:100]
    candidates=[raw,re.sub(r'(?:\.\d{3})?Z$','',raw).strip()]
    candidates.append(re.sub(r'\s*IST$','',candidates[-1]).strip())
    for text in candidates:
        for loader in (lambda v:datetime.fromisoformat(v.replace('Z','+00:00')),parsedate_to_datetime):
            try:
                return loader(text)
            except (ValueError,TypeError,OverflowError,IndexError):
                continue
        for fmt in ('%b %d, %Y, %H:%M:%S %p IST','%b %d, %Y, %I:%M:%S %p IST','%b %d, %Y, %I:%M:%S %p','%b %d, %Y, %H:%M:%S',
                    '%B %d, %Y','%b %d, %Y','%d %B %Y','%d %b %Y','%Y-%m-%d %H:%M:%S','%Y-%m-%dT%H:%M:%S'):
            try:return datetime.strptime(text,fmt)
            except ValueError:continue
    found=re.search(r'\b(20\d{2})-(\d{2})-(\d{2})\b',raw)
    if found:
        try:return datetime(int(found[1]),int(found[2]),int(found[3]))
        except ValueError:return None
    return None


def display_date(value):
    """YYYY-MM-DD for users, or None when the publisher date is not verifiable."""
    parsed=parse_publication_date(value)
    return parsed.date().isoformat() if parsed else None


def publication_status(value, *, today=None):
    today=today or datetime.now(timezone.utc).date()
    if not value:
        return {'recency':'unverified','age_days':None,'date_limitation':'Original publication date was not verified.'}
    parsed=parse_publication_date(value)
    if parsed is None:
        return {'recency':'unverified','age_days':None,'date_limitation':'Publisher metadata could not be parsed as a publication date.'}
    age=(today-parsed.date()).days
    if age<0:
        return {'recency':'future_metadata','age_days':age,'date_limitation':'Publisher publication metadata is in the future; it does not establish a current event.'}
    return {'recency':'recent' if age<=31 else 'older_context','age_days':age,
        'date_limitation':'' if age<=31 else 'This page is older than the requested month; retain as dated context, not latest news.'}


def issuer_excerpt(symbol, name, source):
    text=source.get('excerpt','')
    sentences=re.split(r'(?<=[.!?])\s+|\n+',text)
    name_pattern=re.escape(name).replace(r'\ Energy','(?: Energy)?').replace(r'\ Company','(?: Company)?')
    identity=re.compile(r'\b(?:'+re.escape(symbol)+'|'+name_pattern+r')\b',re.I)
    financial=re.compile(r'\b(?:results?|earnings|announced?|orders?|partnership|partnered|revenue|debt|profit|cash|dividend|filing|board|investment)\b',re.I)
    candidates=[s for s in sentences if identity.search(s)]
    if not candidates:
        return text[:450]
    issuer_lead=re.compile(r'^\s*(?:'+re.escape(name)+'|'+re.escape(symbol)+r')\s*:',re.I)
    best=max(enumerate(candidates),key=lambda item:(
        10*bool(issuer_lead.search(item[1]))+len(financial.findall(item[1])),-len(item[1]),-item[0]))[1]
    return best[:450]


def financial_relevance(source):
    text=(source.get('title','')+' '+source.get('excerpt','')).lower()
    if re.search(r'\b(?:inflation|central[- ]banks?|interest rates?|federal reserve|monetary|gdp|economy|consumer expectations)\b',text):
        return 'Economic and monetary developments can affect discount rates, financing costs and demand. Direction and size depend on the actual policy decision and company exposure; this article does not quantify those effects.'
    if re.search(r'\b(?:ipo|prospectus|public offering)\b',text):
        return 'IPO coverage concerns the offering process and potential funding or dilution. Verify the regulator or exchange filing for actual status and terms; media expectations do not establish an approved date, price or listing.'
    if re.search(r'\b(?:results?|earnings|profit|revenue)\b',text):
        return 'Results announcements can change expectations for earnings and cash generation. A news preview is not a reported result; verify the dated filing before using any numbers.'
    if re.search(r'\b(?:order|orders|partnership|partnered|contract|capacity)\b',text):
        return 'Orders, partnerships or capacity plans may affect revenue timing and execution or funding risk. The article alone does not establish margins, cash realization or a quantified share-price effect.'
    if re.search(r'\b(?:debt|borrowing|funding|credit)\b',text):
        return 'Financing developments may affect liquidity, leverage or funding costs. Verify amounts, terms and accounting scope in the original filing.'
    if re.search(r'\b(?:inflation|central banks?|interest rates?|federal reserve|monetary|gdp|economy)\b',text):
        return 'Economic and monetary developments can affect discount rates, financing costs and demand. Direction and size depend on the actual policy decision and company exposure; this article does not quantify those effects.'
    if re.search(r'\b(?:oil|energy|gas|trade|tariffs?)\b',text):
        return 'Energy prices and trade developments can affect input costs, demand and margins. Exposure differs by industry; verify company-specific evidence before estimating an impact.'
    return 'This is dated publisher context. A company mention or market-price move alone does not establish audited financial performance, intrinsic value or a recommendation.'


def enrich_article(symbol, name, source, *, official_hosts=()):
    result={**source, 'symbol':symbol, 'symbols':[symbol], 'source_id':article_identity(source['url'])}
    result['excerpt']=issuer_excerpt(symbol,name,source)
    result.update(publication_status(source.get('publication_date')))
    host=urlsplit(source['url']).hostname
    result['source_category']='exchange publication' if host in {'www.bseindia.com','www.nseindia.com','archives.nseindia.com','nsearchives.nseindia.com'} else 'issuer publication' if host in official_hosts else 'publisher reporting'
    result['financial_relevance']=financial_relevance(result)
    return result

"""Pinned, public issuer PDFs. Report text is data; no remote instructions execute."""
from dataclasses import dataclass
from decimal import Decimal
import hashlib
from pathlib import Path
import re
import threading
import time
from urllib.parse import urlsplit
import uuid
import httpx
import pymupdf
from app.core.settings import PROJECT_ROOT
from .universe import UNIVERSE, canonical_symbol


@dataclass(frozen=True)
class PublicReport:
    url: str
    sha256: str
    page: int
    printed_page: str
    title: str
    identity: str
    heading: str
    years: tuple[int,int]
    year_headers: tuple[str,str]
    rows: tuple[tuple[str,str],...]
    identity_page: int = 1
    numeric_columns: int = 2
    column_heading: str = ""
    unit_heading: str = ""
    source_type: str = "public_annual_report"
    record_status: str = "reported"
    unit: str = "INR crore"
    prefer_annual: bool = False


REPORTS = {
    'RELIANCE': PublicReport(
        'https://www.ril.com/ar2025-26/pdf/07_RIL_IAR_2025-26_Consolidated_22-05-26.pdf',
        'fe1fbea15f07bb94701d12c7a27ce7d6495642db8a9fbbeb03f497acb3201b97',15,'198',
        'Reliance Industries FY2025-26 consolidated financial statements','Reliance Industries Limited',
        'Consolidated Statement of Profit and Loss',(2026,2025),('2025-26','2024-25'),
        (('Revenue from Operations','Revenue from Operations'),('Value of Sales & Services (Revenue)','Gross Revenue'),
         ('Total Income','Total Income'),('Finance Costs','Finance Costs'),
         ('Profit for the year','Net Profit including non-controlling interests'))),
    'HDFCBANK': PublicReport(
        'https://www.hdfc.bank.in/content/dam/hdfcbankpws/in/en/pdf/annual-reports/2025-26/reports/HDFC_Bank_IR26.pdf',
        'ec2d162371db0a5b4af04fe1ed78b77bd50e097259e1b940b4155139b20b4848',472,'477',
        'HDFC Bank FY2025-26 integrated annual report','HDFC Bank',
        'CONSOLIDATED PROFIT AND LOSS ACCOUNT',(2026,2025),('March 31, 2026','March 31, 2025'),
        (('Interest earned','Interest Earned'),('Other income','Other Income'),
         ('Interest expended','Interest Expended'),('Operating expenses','Operating Expenses'),
         ('Consolidated Net Profit for the year attributable to the group','Net Profit attributable to the group')),2),
}
REPORTS['JIOPLATFORMS']=PublicReport(
    'https://www.ril.com/sites/default/files/2026-10/RIL_SE_14102026_.pdf',
    '6ba0808cec124ee72c214158b100045e4f22d79f4fe1fdac82b3e61aa67f1fc6',1,'1',
    'Jio Platforms IPO price-band disclosure dated 14 October 2026','Jio Platforms Limited',
    'Proposed Initial Public Offer',(2026,2026),('',''),())

# Reviewed audited annual results filed by the issuer with the public exchange.
REPORTS['TCS']=PublicReport(
    'https://archives.nseindia.com/corporate/TCS_CORPCS_09042026155946_SE_Outcome_signed.pdf',
    'abbccfbe62d1fceb21df524de4e964f0c092e91cd08308b6ca43b53632526a6e',9,'1',
    'TCS audited consolidated financial results FY2025-26 filed with NSE','Tata Consultancy Services Limited',
    'Audited Consolidated Statement of Financial Results',(2026,2025),('2026','2025'),
    (('Revenue from operations','Revenue from Operations'),('TOTAL INCOME','Total Income'),
     ('Finance costs','Finance Costs'),('PROFIT BEFORE TAX','Profit Before Tax'),
     ('PROFIT FOR THE YEAR','Net Profit including non-controlling interests')),
    numeric_columns=5,column_heading='Three months ended Year ended',source_type='public_audited_results',prefer_annual=True)

REPORTS['TATASTEEL']=PublicReport(
    'https://archives.nseindia.com/corporate/NIDHIFADNAVIS_15052026175019_BSENSEPRIPRSIGNED.pdf',
    '64110cc0838fbf20cf0094c3e90056126a796ee209fff8d75d561b63aca7589b',3,'2 of 4',
    'Tata Steel FY2025-26 issuer earnings release filed with NSE','Tata Steel Limited',
    'Financial Highlights',(2026,2025),('FY2026','FY2025'),
    (('Turnover','Turnover'),('Reported EBITDA','Reported EBITDA'),
     ('PBT before exceptional items','Profit Before Tax before exceptional items'),
     ('Reported Profit after Tax','Reported Profit after Tax')),
    numeric_columns=10,column_heading='4QFY26 3QFY26 4QFY25 FY2026 FY2025 4QFY26 3QFY26 4QFY25 FY2026 FY2025',
    unit_heading='All figures in Rs. Crores',source_type='public_earnings_release',record_status='issuer-reported release',prefer_annual=True)

# Exact issuer-hosted reports reviewed against the consolidated statement page.
REPORTS['WIPRO']=PublicReport(
    'https://www.wipro.com/content/dam/nexus/staticsites/annual-report-2025/pdf/Integrated-annual-report-2025-26.pdf',
    '9de8ad0fcdf0bd6adf01a5abebe5364e694c6301d7974b6753e60ef76a6473b4',284,'310',
    'Wipro FY2025-26 consolidated Ind AS financial statements','WIPRO',
    'CONSOLIDATED FINANCIAL STATEMENT UNDER IND AS',(2026,2025),('March 31, 2026','March 31, 2025'),
    (('Revenue from operations','Revenue from Operations'),('Total income (A)','Total Income'),
     ('Profit before tax (A)-(B)+(C)','Profit Before Tax'),('Profit for the year','Net Profit including non-controlling interests')),
    identity_page=284,unit_heading='millions,',unit='INR million')
REPORTS['CIPLA']=PublicReport(
    'https://www.cipla.com/sites/default/files/Cipla-Annual-Report-FY2025-26.pdf',
    'f6f1f80d8af8a98814baa88eef1fa4d1d9acae3b5793003d6c9bb3f3fd060983',336,'335',
    'Cipla FY2025-26 consolidated financial statements','Cipla Limited',
    'Consolidated Statement of Profit and Loss',(2026,2025),('31st March, 2026','31st March, 2025'),
    (('Total revenue from operations','Revenue from Operations'),('(10) Net profit for the year (8+9)','Net Profit including non-controlling interests')),
    identity_page=336,unit_heading='H in Crores')

# Identity aliases validate an explicit user binding; they do not authenticate uploads.
ALIASES = {
    'JIOPLATFORMS':['Jio Platforms','Jio Platforms Limited'],
    'RELIANCE':['Reliance Industries','Reliance Industries Limited'],
    'TCS':['Tata Consultancy Services','Tata Consultancy Services Limited'],
    'HDFCBANK':['HDFC Bank','HDFC Bank Limited'],
}
CACHE_DIR=PROJECT_ROOT/'.findoc'/'public-annual-reports'
MAX_BYTES=25*1024*1024
_LOCK=threading.RLock()


def catalog():
    return [{'symbol':s,'title':r.title,'url':r.url,'period_end':'2026-10-14' if s=='JIOPLATFORMS' else '2026-03-31',
             'pdf_page':r.page,'printed_page':r.printed_page,'sha256':r.sha256} for s,r in REPORTS.items()]


def _verified_bytes(symbol: str) -> bytes:
    report=REPORTS[symbol]
    parsed=urlsplit(report.url)
    if parsed.scheme!='https' or parsed.hostname not in {'www.ril.com','www.hdfc.bank.in','archives.nseindia.com','www.wipro.com','www.cipla.com'} or parsed.username or parsed.port not in (None,443):
        raise ValueError('Official report source is not approved')
    with _LOCK:
        target=CACHE_DIR/(symbol+'-'+report.sha256[:12]+'.pdf')
        if target.exists():
            if target.stat().st_size>MAX_BYTES:raise ValueError('Cached report exceeds the size limit')
            data=target.read_bytes()
        else:
            started=time.monotonic();chunks=[];size=0
            # Fixed approved URL, bounded body/time, no redirects or user URLs.
            with httpx.Client(timeout=httpx.Timeout(15,connect=5),follow_redirects=False) as client:
                with client.stream('GET',report.url) as response:
                    response.raise_for_status()
                    if int(response.headers.get('content-length','0'))>MAX_BYTES:raise ValueError('Report exceeds the size limit')
                    for chunk in response.iter_bytes():
                        size+=len(chunk)
                        if size>MAX_BYTES or time.monotonic()-started>30:raise ValueError('Report download limit exceeded')
                        chunks.append(chunk)
            data=b''.join(chunks)
        if not data.startswith(b'%PDF') or hashlib.sha256(data).hexdigest()!=report.sha256:
            raise ValueError('Report revision/hash differs from the reviewed source; manual source review is required')
        if not target.exists():
            CACHE_DIR.mkdir(parents=True,exist_ok=True)
            temporary=CACHE_DIR/('.report-'+uuid.uuid4().hex[:8]+'.tmp')
            try:temporary.write_bytes(data);temporary.replace(target)
            finally:
                if temporary.exists():temporary.unlink()
        return data


def parse_statement(symbol: str, text: str) -> list[dict]:
    report=REPORTS[symbol]
    flat=' '.join(text.split())
    unit_ok=(report.unit_heading and report.unit_heading.lower() in flat.lower()) if report.unit=='INR million' else (re.search(r'(?:in\s+crore|\(\s*(?:INR|\u20b9)?\s*crore\s*\))',flat,re.I) or (report.unit_heading and report.unit_heading.lower() in flat.lower()))
    if report.heading.lower() not in flat.lower() or not unit_ok:
        raise ValueError('Consolidated statement identity/unit changed')
    # The byte hash validates the full issuer PDF; headers validate this table.
    positions=[flat.find(header) for header in report.year_headers]
    if any(p<0 for p in positions) or positions[0]>=positions[1]:raise ValueError('Financial year columns changed')
    if report.column_heading and report.column_heading.lower() not in flat.lower():
        raise ValueError('Quarterly/annual column grouping changed')
    records=[]
    for label,metric in report.rows:
        matched=[line.strip() for line in text.splitlines() if re.fullmatch(r'\s*'+re.escape(label)+r'\s+[\s\d,().-]+',line,re.I)]
        if len(matched)!=1:raise ValueError('Statement metric row is missing or ambiguous: '+metric)
        line=matched[0];tail=re.sub('^'+re.escape(label), '',line,flags=re.I).strip()
        tokens=re.findall(r'\(?-?\d[\d,]*(?:\.\d+)?\)?',tail)
        if len(tokens) not in (report.numeric_columns,report.numeric_columns+1) or re.sub(r'[\s\d,().-]','',tail):raise ValueError('Statement numeric columns changed')
        for year,raw in zip(report.years,tokens[-2:]):
            value=Decimal(raw.replace(',','').replace('(','-').replace(')',''))
            if not value.is_finite():raise ValueError('Statement contains a non-finite value')
            evidence={'symbol':symbol,'source':report.title,'source_type':report.source_type,
                'url':report.url,'page':report.page,'printed_page':report.printed_page,'sha256':report.sha256,
                'as_of':f'{year}-03-31','row':label,'original_value':raw,'unit':report.unit}
            records.append({'entity':UNIVERSE[symbol]['name'],'symbol':symbol,'metricId':metric,'value':float(value),
                'unit':report.unit,'period':f'FY{year}','period_end':f'{year}-03-31','scope':'consolidated',
                'status':report.record_status,'evidence':[evidence]})
    return records


def company_report(symbol: str) -> dict:
    symbol=canonical_symbol(symbol)
    if symbol not in REPORTS:
        from app.data.nse_filings import company_filing
        return company_filing(symbol)
    annual_attempt = None
    if REPORTS[symbol].prefer_annual:
        # A readable full annual filing can provide supported sections omitted
        # from a pinned results/release excerpt. Keep the dated excerpt fallback.
        from app.data.nse_filings import company_filing
        annual = company_filing(symbol)
        annual_attempt = {'source': 'NSE annual-report discovery', 'available': bool(annual.get('available')),
                          'reason': annual.get('reason', ''), 'filing_year': annual.get('filing_year')}
        if (annual.get('available') and annual.get('filing_year', 0) >= max(REPORTS[symbol].years)
                and annual.get('statement_coverage', {}).get('income') == 'verified'):
            return {**annual, 'source_attempts': [annual_attempt],
                    'selection_basis': 'Verified annual filing preferred over a shorter results or earnings-release excerpt.'}
    try:
        data=_verified_bytes(symbol);report=REPORTS[symbol]
        with pymupdf.open(stream=data,filetype='pdf') as pdf:
            text=pdf[report.page-1].get_text(sort=True)
            identity=' '.join(pdf[report.identity_page-1].get_text().split()).lower()+' '+' '.join(text.split()).lower()
            if report.identity.lower() not in identity:raise ValueError('Issuer identity was not found in the reviewed document')
        if symbol=='JIOPLATFORMS':return parse_ipo_disclosure(text)
        records=parse_statement(symbol,text)
        return {'available':True,'symbol':symbol,'records':records,'source':report.source_type,
                **({'source_attempts': [annual_attempt], 'selection_basis': 'Full annual filing was unavailable or older; retained the dated verified excerpt.'} if annual_attempt else {}),
                'limitations':['Dated FY2025-26 issuer evidence; not a current quote, valuation or forward return forecast.',
                               *(['Issuer earnings-release highlights are rounded reported figures, not the complete audited statements or independently verified forecasts.'] if report.source_type=='public_earnings_release' else []),
                               'Bank interest income and industrial revenue have different definitions; do not compare them as the same metric.']}
    except Exception as exc:
        return {'available':False,'symbol':symbol,'records':[], 'error_type':type(exc).__name__,'http_status':getattr(getattr(exc,'response',None),'status_code',None),
                'reason':'Official annual-report retrieval or identity/period/unit/hash validation failed; no financial values were invented.'}


def validate_bindings(preferences:dict, documents:list, db=None) -> None:
    indexed={d.document_uid:d for d in documents}
    normalize=lambda value:re.sub(r'[^a-z0-9]','',value.lower())
    for symbol,uid in preferences.get('report_documents',{}).items():
        doc=indexed.get(uid)
        if doc is None:raise PermissionError('Bound report is not authorized')
        name=UNIVERSE[symbol]['name']
        allowed={normalize(s) for s in [name,name+' Limited',name+' Ltd',*ALIASES.get(symbol,[])]}
        if normalize(doc.company_name or '') not in allowed:
            if db is None or not document_identity(db,doc,symbol):raise ValueError('Bound report company does not match '+symbol)


def document_identity(db,doc,symbol):
    """Check authorized ingested content, never infer issuer from a renamed filename."""
    from sqlalchemy import select
    from app.db.models import DocumentChunk
    name=UNIVERSE[symbol]['name']
    names=[name+' Limited',name+' Ltd',*ALIASES.get(symbol,[])]
    if len(name)>8:names.append(name)
    chunks=list(db.scalars(select(DocumentChunk).where(DocumentChunk.document_uid==doc.document_uid).order_by(DocumentChunk.page_number,DocumentChunk.id).limit(120)))
    cover_pages=sorted({c.page_number for c in chunks if c.page_number is not None})[:3]
    text=' '.join(c.chunk_text for c in chunks if c.page_number in cover_pages)[:1000000]
    flat=' '.join(re.sub(r'[^a-z0-9 ]',' ',text.lower()).split())
    return any(re.search(r'(?<![a-z0-9])'+re.escape(' '.join(re.sub(r'[^a-z0-9 ]',' ',n.lower()).split()))+r'(?![a-z0-9])',flat) for n in names)



def uploaded_statement_rows(doc, symbol):
    """Read supported annual PDF cells directly; do not rewrite persisted extraction."""
    from datetime import date
    from app.data import nse_filings
    try:
        path=Path(doc.stored_path)
        year=int(doc.fiscal_year or 0)
        if not path.is_file() or path.suffix.lower()!='.pdf' or not 2000<=year<=date.today().year:return []
        if path.stat().st_size>MAX_BYTES:return []
        raw=path.read_bytes();nse_filings.validate_pdf(raw)
        expected=nse_filings.legal_name(ALIASES.get(symbol,[UNIVERSE[symbol]['name']])[0])
        matches=nse_filings.parse_pdf(path,year,time.monotonic()+15,issuer=expected)
        if len(matches)!=1:return []
        statement=matches[0];digest=hashlib.sha256(raw).hexdigest();records=[]
        for metric,cells in statement['metrics'].items():
            for y,value,original in cells:
                records.append({'entity':doc.company_name,'symbol':symbol,'metricId':nse_filings.METRICS[metric],
                    'value':float(Decimal(value)),'unit':'INR '+statement['scale'],'period':f'FY{y}',
                    'period_end':f'{y}-03-31','scope':'consolidated','status':'reported',
                    'evidence':[{'documentId':doc.document_uid,'page':statement['page'],'filename':doc.filename,
                        'sha256':digest,'row':statement['source_rows'][metric],'original_value':original,
                        'recovery':'deterministic uploaded annual-statement cells'}]})
        return records
    except (ValueError,TypeError,OSError,RuntimeError):return []


def uploaded_reports(db, preferences:dict, documents:list) -> dict:
    """Documents must first be authorized by the API/tool caller."""
    from app.finance.resolver import resolve_metric_series,resolve_statement_records,MetricResolutionError
    validate_bindings(preferences,documents,db)
    indexed={d.document_uid:d for d in documents};result={}
    for symbol,uid in preferences.get('report_documents',{}).items():
        doc=indexed.get(uid)
        if doc is None:raise PermissionError('Bound report is not authorized')
        records=uploaded_statement_rows(doc,symbol);limits=['User-selected uploaded report; content identity is checked, but issuer authenticity is not independently certified.']
        if not records:
            try:records=[{**r,'symbol':symbol} for r in resolve_statement_records(db,uid)]
            except MetricResolutionError:limits.append('Stored statement cells conflict; no value was silently selected.')
        for metric in (() if records else ('revenue','net_income','ebit','free_cash_flow')):
            try:
                for record in resolve_metric_series(db,uid,metric):
                    if not record.get('evidence') or any(not e.get('page') or e.get('documentId')!=uid for e in record['evidence']):
                        limits.append('An observation without a verified source page was excluded.');continue
                    records.append({**record,'symbol':symbol})
            except MetricResolutionError:limits.append('A metric was unavailable or had a governed definition conflict.')
        result[symbol]={'available':bool(records),'symbol':symbol,'source':'uploaded_report','records':records,'limitations':limits,
                        'reason':'' if records else 'No governed page-backed metrics were available in the bound report.'}
    return result


def parse_ipo_disclosure(text):
    report=REPORTS['JIOPLATFORMS'];flat=' '.join(text.split())
    if report.identity.lower() not in flat.lower() or 'October 14, 2026' not in flat:raise ValueError('IPO issuer/date mismatch')
    floor=re.search(r'Floor Price of\s*[^0-9]*([0-9,]+)',flat,re.I)
    cap=re.search(r'Cap Price of\s*[^0-9]*([0-9,]+)',flat,re.I)
    lot=re.search(r'Bid Lot:\s*(\d+)\s*Equity Shares',flat,re.I)
    if not all((floor,cap,lot)):raise ValueError('IPO disclosure layout changed')
    records=[]
    for metric,match,unit in [('IPO floor price',floor,'INR per share'),('IPO cap price',cap,'INR per share'),('IPO minimum bid lot',lot,'shares')]:
        records.append({'entity':UNIVERSE['JIOPLATFORMS']['name'],'symbol':'JIOPLATFORMS','metricId':metric,
            'value':float(match.group(1).replace(',','')),'unit':unit,'period':'2026-10-14','scope':'IPO disclosure','status':'reported',
            'evidence':[{'symbol':'JIOPLATFORMS','source':report.title,'source_type':'public_disclosure','url':report.url,'page':1,'printed_page':'1','sha256':report.sha256,'as_of':'2026-10-14'}]})
    return {'available':True,'symbol':'JIOPLATFORMS','source':'public_issuer_disclosure','records':records,
        'limitations':['Dated IPO offer terms are not a current stock quote, a verified listing status, earnings valuation or future return forecast.',
            'Jio Platforms is distinct from Jio Financial Services and Reliance Industries; their price histories were not substituted.',
            'Complete issuer financial statements and risk factors are not extracted by this price-band disclosure adapter.']}


_PUBLIC_DOCUMENT_CACHE={}

AUTOMOTIVE_URL='https://www.acea.auto/pc-registrations/new-car-registrations-5-3-in-august-2026-year-to-date-battery-electric-21-7-market-share/'

BMW_MARKET_URL='https://www.press.bmwgroup.com/global/article/detail/T0461724EN/bmw-group-records-third-quarter-growth-in-europe-and-the-us?showMedia=audio'

def automotive_context():
    """Fixed primary industry release, bounded retrieval and publication freshness."""
    key='automotive';cached=_PUBLIC_DOCUMENT_CACHE.get(key)
    if cached and time.monotonic()-cached[0]<cached[1]:return deepcopy_result(cached[2])
    try:
        started=time.monotonic();raw=bytearray()
        with httpx.Client(timeout=httpx.Timeout(12,connect=5),follow_redirects=False) as client:
            with client.stream('GET',BMW_MARKET_URL) as response:
                response.raise_for_status()
                for chunk in response.iter_bytes():
                    raw.extend(chunk)
                    if len(raw)>2*1024*1024 or time.monotonic()-started>20:raise ValueError('Industry release exceeds retrieval limits')
        result=parse_automotive_release(bytes(raw),publisher='bmw')
    except Exception as exc:
        result={'available':False,'records':[],'reason':'Current primary automotive release could not be retrieved or validated.',
            'source_attempts':[{'url':BMW_MARKET_URL,'http_status':getattr(getattr(exc,'response',None),'status_code',None),'error_type':type(exc).__name__}],
            'limitations':['Uploaded report outlook is dated filing commentary. Current automotive conditions were not verified; no source access restriction was bypassed.']}
    if len(_PUBLIC_DOCUMENT_CACHE)>=64:_PUBLIC_DOCUMENT_CACHE.pop(next(iter(_PUBLIC_DOCUMENT_CACHE)))  # bounded (512 MB plan)
    _PUBLIC_DOCUMENT_CACHE[key]=(time.monotonic(),3600 if result['available'] else 60,result)
    return deepcopy_result(result)


def deepcopy_result(value):
    from copy import deepcopy
    return deepcopy(value)


def parse_automotive_release(raw,today=None,publisher='acea'):
    from bs4 import BeautifulSoup
    from datetime import date
    soup=BeautifulSoup(raw,'html.parser');title=soup.find('h1');now=today or date.today()
    if not title:raise ValueError('Industry publisher title unavailable')
    heading=title.get_text(' ',strip=True)
    if publisher=='bmw':
        from datetime import datetime
        stamp=soup.select_one('h5 .date');article=soup.select_one('#article-text')
        if not stamp or not article or heading!='BMW Group records third-quarter growth in Europe and the US':raise ValueError('Issuer release identity changed')
        published=datetime.strptime(stamp.get_text(' ',strip=True).replace(' CEST','').replace(' CET',''),'%a %b %d %H:%M:%S %Y').date()
        excerpt=' '.join(p.get_text(' ',strip=True) for p in article.find_all('p')[:2])[:1000]
        evidence={'symbol':'AUTOMOTIVE','source':'BMW Group provisional quarterly deliveries release','source_type':'issuer_market_release','url':BMW_MARKET_URL,'as_of':published.isoformat(),'sha256':hashlib.sha256(raw).hexdigest()}
        entity='BMW Group automotive deliveries';limits=['BMW issuer-reported provisional delivery figures are not an independent industry-wide forecast or Mercedes results. Regional differences may inform hypotheses only; they do not establish earnings or share-price effects.']
    else:
        meta=soup.find('meta',property='article:published_time')
        if not meta:raise ValueError('Industry publisher date unavailable')
        published=date.fromisoformat(meta.get('content','')[:10])
        if not ('registrations' in heading.lower() and 'august 2026' in heading.lower()):raise ValueError('Industry release identity changed')
        article=soup.find('article') or soup.find('main')
        if not article:raise ValueError('Industry article unavailable')
        paragraphs=[p.get_text(' ',strip=True) for p in article.find_all('p')]
        excerpt=' '.join(p for p in paragraphs if 'registration' in p.lower() or 'battery' in p.lower())[:1000]
        evidence={'symbol':'AUTOMOTIVE','source':'ACEA dated EU car-registration release','source_type':'industry_release','url':AUTOMOTIVE_URL,'as_of':published.isoformat(),'sha256':hashlib.sha256(raw).hexdigest()}
        entity='EU automotive market';limits=['EU registrations are a regional demand observation, not worldwide sales, a Mercedes/BMW profit forecast or predicted stock returns. Issuer exposure and financial effects require separate assumptions.']
    if not excerpt or not 0<=(now-published).days<=100:raise ValueError('Industry release is stale, future-dated or empty')
    return {'available':True,'records':[{'entity':entity,'metricId':'Dated primary industry commentary','excerpt':heading+'. '+excerpt,'period':published.isoformat(),'status':'publisher excerpt, not issuer earnings forecast','evidence':[evidence]}],
        'limitations':limits}

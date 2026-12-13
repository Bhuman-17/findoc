"""Discover NSE filings and extract annual P&L cells without company-specific readers.

Only official metadata/archive hosts are fetched. PDFs are untrusted data; values
come from labelled annual columns, never model knowledge or document instructions.
"""
import re,unicodedata
from decimal import Decimal
import pymupdf

def norm(s):
    s=unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode().lower()
    return ' '.join(re.sub(r'[^a-z0-9 ]',' ',s).split())

def visual_rows(page,clip):
    words=page.get_text('words',clip=clip)
    groups=[]
    for w in sorted(words,key=lambda w:((w[1]+w[3])/2,w[0])):
        cy=(w[1]+w[3])/2
        match=next((g for g in reversed(groups[-3:]) if abs(g['y']-cy)<=2.5),None)
        if match is None:match={'y':cy,'words':[]};groups.append(match)
        match['words'].append(w)
    for g in groups:
        g['words'].sort(key=lambda w:w[0]);g['text']=' '.join(w[4] for w in g['words'])
    return groups

TITLE=re.compile(r'(?:consolidated\s+statement(?:s)?\s+of\s+profit\s+(?:and|&)\s+loss|statement(?:s)?\s+of\s+consolidated\s+profit\s+(?:and|&)\s+loss|statement(?:s)?\s+of\s+profit\s+(?:and|&)\s+loss\s*[-:( ]*consolidated)',re.I)
PATTERNS=[('revenue',r'(?:total )?revenue from operations(?: net of levies)?'),('total_income',r'total income(?: [ivxlcdm0-9 ]+)?'),('profit_before_tax',r'profit(?: loss)? before tax(?: [ivxlcdm0-9 ]+)?'),('net_income',r'(?:net )?profit(?: loss)? (?:for the year|for the period|after tax)(?: total a| [ivxlcdm0-9 ]+)?'),('finance_costs',r'finance costs?'),('finance_costs_net',r'finance costs? net')]
# Statement-specific labels share one column, period and unit validator.
STATEMENTS = {
    'income': {'title': TITLE, 'patterns': PATTERNS},
    'balance': {
        'title': re.compile(r'(?:consolidated\s+balance\s+sheet|balance\s+sheet\s*[-:( ]*consolidated)', re.I),
        'patterns': [('total_assets', r'total assets'), ('total_liabilities', r'total liabilities'),
                     ('total_equity', r'total equity')],
    },
    'cashflow': {
        'title': re.compile(r'(?:consolidated\s+cash\s*flow\s+statement(?:s)?|consolidated\s+statement(?:s)?\s+of\s+cash\s*flows?|statement(?:s)?\s+of\s+consolidated\s+cash\s*flows?|statement(?:s)?\s+of\s+cash\s*flows?\s*[-:( ]*consolidated)', re.I),
        'patterns': [('operating_cash_flow', r'net cash (?:flows? )?(?:(?:generated )?from|generated from used in|from used in|used in|generated used in|inflow outflow from) operating activities(?: a)?'),
                     ('capital_expenditure_cashflow', r'(?:purchase|purchases|acquisition) of property plant and equipment(?: and intangible assets)?')],
    },
}

AMOUNT=r'(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})(?:\.\d+)?'
NUMBER=re.compile(r'^(?:-?'+AMOUNT+r'|\('+AMOUNT+r'\))$')

def heading_year(token,year):
    token=token.strip(' ,.')
    return token==str(year) or bool(re.fullmatch(str(year-1)+r'[-/]'+str(year)[-2:],token) or re.fullmatch(r'\d{1,2}[-/.]\d{1,2}[-/.]'+str(year),token))


def parse_region(page,clip,year,section="income"):
    spec=STATEMENTS[section]; title_pattern=spec["title"]
    rows=visual_rows(page,clip);text='\n'.join(r['text'] for r in rows);flat=' '.join(text.split())
    title=title_pattern.search(flat)
    if not title or title.start()>650:return None
    title_lines=[i for i,r in enumerate(rows[:12]) if (m:=title_pattern.match(r['text'].strip())) and (len(r['text'][m.end():].split())<=4 or (section=='balance' and re.fullmatch(r'\s+as at\s+.+',r['text'][m.end():],re.I)))]
    if not title_lines:return None
    # Notes and audit opinions can mention a statement without being the statement.
    if any('notes to' in r['text'].lower() or 'auditor' in r['text'].lower() for r in rows[:10]):return None
    unit_rows=[r['text'] for r in rows[:12] if re.search(r'\b(?:crores?|millions?|lakhs?)\b',r['text'],re.I)]
    if len(unit_rows)!=1:return None
    line=unit_rows[0]
    if re.search(r'\b(?:USD|EUR|GBP|dollars?|US|RMB|JPY|SGD)\b',line,re.I):return None
    if not (re.search(r'(?:INR|Rs\.?|rupees|[\u20b9`]|\b[HJIC]\b)',line) or re.search(r'in\s+crores?',line,re.I)):return None
    scale=re.search(r'\b(crore|million|lakh)s?\b',line,re.I).group(1).lower()
    data_start=next((i for i,r in enumerate(rows) if re.search(r'revenue from operations|interest income|sale of products',r['text'],re.I)),15)
    # Prefer the table row that actually labels both annual columns. Unit
    # captions may appear above OR below it; title dates are not data columns.
    candidates=[r for i,r in enumerate(rows[:data_start]) if i not in title_lines]
    paired=[r for r in candidates if all(any(heading_year(w[4],y) for w in r['words']) for y in (year,year-1))]
    header_rows=paired or candidates
    header=' '.join(r['text'] for r in rows[:data_start])
    if not re.search(r'(?:31(?:st)?\s+march|march\s*,?\s+31|31[./-]03)',header,re.I):return None
    if not re.search(r'(?:as at|as of)' if section=='balance' else r'(?:year|period)\s+ended',header,re.I):return None
    if re.search(r'quarter|(?:three|six|nine|fifteen|eighteen|3|6|9|15|18)\s+months?',header,re.I):return None
    anchors={}
    for y in [year,year-1]:
        hits=[w for r in header_rows for w in r['words'] if heading_year(w[4],y)]
        # Repeated title date is left-aligned; select the table's rightmost date column.
        if not hits:return None
        w=max(hits,key=lambda w:w[0]);anchors[y]=(w[0]+w[2])/2
    if abs(anchors[year]-anchors[year-1])<35:return None
    # Cells are right aligned; year headings are centered near their values.
    first_col=min(anchors.values());label_end=first_col-70
    metrics={};source_rows={};priorities={}
    for row in rows:
        values=[]
        for y,anchor in sorted(anchors.items(),key=lambda x:x[1]):
            other=next(v for k,v in anchors.items() if k!=y)
            half=abs(other-anchor)/2
            cells=[w for w in row['words'] if abs((w[0]+w[2])/2-anchor)<half and NUMBER.fullmatch(w[4]) and w[0]>label_end]
            if len(cells)!=1:break
            values.append((y,cells[0]))
        if len(values)!=2:continue
        first_x=min(w[0] for _,w in values)
        prefix=' '.join(w[4] for w in row['words'] if w[2]<first_x-2)
        # Remove only leading enumerators and trailing note IDs, preserving metric words.
        prefix=re.sub(r'\s*\([A-Z0-9+*/ -]+\)\s*$','',prefix)
        label=norm(prefix);label=re.sub(r'^(?:[ivxlcdm]+|[a-z]|\d+)\s+','',label)
        label=re.sub(r'\s+f\d+$','',label)  # A separate printed financial-statement page reference.
        label=re.sub(r'\s+\d+(?: \d+)*$','',label)
        for name,pattern in spec["patterns"]:
            if re.fullmatch(pattern,label):
                key=name+('_net_of_levies' if name=='revenue' and 'net of levies' in label else '')
                priority=(3 if label.startswith('net profit') else 1 if 'after tax' in label else 2) if name=='net_income' else 1
                if key in metrics:
                    if priority==priorities[key]:raise ValueError('Ambiguous duplicate financial row: '+key)
                    if priority<priorities[key]:continue
                priorities[key]=priority
                source_rows[key]=row['text']
                metrics[key]=[(y,str(Decimal(w[4].replace(',','').replace('(','-').replace(')',''))),w[4]) for y,w in values]
    if section=='income' and ('net_income' not in metrics or not any(k.startswith('revenue') for k in metrics)):return None
    if section=='balance' and 'total_assets' not in metrics:return None
    if section=='cashflow' and 'operating_cash_flow' not in metrics:return None
    return {'scale':scale,'metrics':metrics,'source_rows':source_rows,'text':text,'header_before_title':flat[:title.start()]}

def parse_pdf(path,year,deadline=None,section="income",issuer=None):
    result=[]
    with pymupdf.open(path) as pdf:
        if not 0<len(pdf)<=1200 or pdf.needs_pass:raise ValueError('Report is unreadable, encrypted or exceeds 1200 pages')
        for i,page in enumerate(pdf):
            if deadline is not None and time.monotonic()>deadline:raise ValueError('Public statement parsing exceeded its time budget')
            raw=page.get_text().lower()
            if section=='income' and ('profit' not in raw or 'revenue' not in raw):continue
            if section=='balance' and ('balance' not in raw or 'assets' not in raw):continue
            if section=='cashflow' and ('cash' not in raw or 'operating' not in raw):continue
            clips=[page.rect]
            if page.rect.width/page.rect.height>1.3:
                mid=page.rect.width/2;clips=[pymupdf.Rect(0,0,mid,page.rect.height),pymupdf.Rect(mid,0,page.rect.width,page.rect.height)]
            for j,clip in enumerate(clips):
                parsed=parse_region(page,clip,year,section)
                if parsed:
                    local=norm(parsed['header_before_title'])
                    # A parent annual report may append subsidiary statements.
                    # Explicit local legal names must match the requested issuer.
                    if issuer and re.search(r'\b(?:limited|ltd)\b',local) and not re.search(r'(?<![a-z0-9])'+re.escape(issuer)+r'(?![a-z0-9])',local):continue
                    result.append({'page':i+1,'region':j,**parsed})
    return result

import hashlib
import json
import threading
import time
import uuid
from copy import deepcopy
from datetime import date,datetime,timezone
from urllib.parse import urlsplit,unquote,urlencode
import httpx
from pathlib import Path
from app.core.settings import PROJECT_ROOT
from app.investment.universe import canonical_symbol,listed_companies

CACHE_DIR=PROJECT_ROOT/'.findoc'/'public-filings'
METADATA_HOSTS=('www.nseindia.in','www.nseindia.com')
ARCHIVE_HOSTS={'archives.nseindia.com','nsearchives.nseindia.com','nsearchives.nseindia.in'}
MAX_BYTES=80*1024*1024
MAX_SECONDS=75
CACHE_SECONDS=12*3600
METRICS={'revenue':'Revenue from Operations','revenue_net_of_levies':'Revenue from Operations (net of levies)',
         'total_income':'Total Income','net_income':'Net Profit including non-controlling interests',
         'profit_before_tax':'Profit Before Tax','finance_costs':'Finance Costs','finance_costs_net':'Finance Costs (net)',
    'total_assets':'Total Assets','total_liabilities':'Total Liabilities','total_equity':'Total Equity',
    'operating_cash_flow':'Operating Cash Flow',
    'capital_expenditure_cashflow':'Purchases of property, plant and equipment (cash flow)'}
_LOCKS={};_LOCK=threading.Lock();_OBS={};_FAILURES={}


def legal_name(value):
    return norm(value.replace('&',' and ')).removesuffix(' limited').removesuffix(' ltd')


def approved_url(url,metadata=False):
    p=urlsplit(url)
    if p.scheme!='https' or p.username or p.password or p.port not in (None,443) or p.fragment:
        raise ValueError('Unapproved public filing URL')
    if metadata:
        if p.hostname not in METADATA_HOSTS or p.path!='/api/annual-reports':raise ValueError('Unapproved metadata endpoint')
    elif p.hostname not in ARCHIVE_HOSTS or not p.path.startswith('/annual_reports/') or not p.path.lower().endswith('.pdf') or p.query:
        raise ValueError('Unapproved exchange PDF URL')
    return p


def fetch_bytes(url,limit,deadline,metadata=False):
    approved_url(url,metadata)
    left=deadline-time.monotonic()
    if left<=0:raise ValueError('Public filing time budget exhausted')
    timeout=httpx.Timeout(min(12,left),connect=min(4,left))
    data=bytearray()
    with httpx.Client(timeout=timeout,follow_redirects=False,headers={'User-Agent':'FinDoc/6.5 public financial research'}) as client:
        with client.stream('GET',url) as response:
            response.raise_for_status()
            if response.status_code!=200:raise ValueError('A complete public response was not supplied')
            if int(response.headers.get('content-length','0'))>limit:raise ValueError('Public filing exceeds the size budget')
            for chunk in response.iter_bytes():
                data.extend(chunk)
                if len(data)>limit or time.monotonic()>deadline:raise ValueError('Public filing size/time budget exhausted')
    return bytes(data)


def select_candidates(payload,symbol,today=None):
    today=today or date.today();identity=listed_companies().get(symbol)
    if identity is None:raise ValueError('No matching NSE listed-company identity')
    rows=payload.get('data') if isinstance(payload,dict) else None
    if not isinstance(rows,list):raise ValueError('Unexpected exchange annual-report index format')
    result=[]
    for row in rows[:250]:
        try:
            if legal_name(row['companyName'])!=legal_name(identity['name']):continue
            start,end=int(row['fromYr']),int(row['toYr'])
            if end-start!=1 or not today.year-2<=end<=today.year:continue
            p=approved_url(row['fileName'])
            # The exchange metadata must bind the file to this exact symbol and FY.
            if not re.search(r'(?:^|_)'+re.escape(symbol)+r'_'+str(start)+'_'+str(end)+r'(?:_|[.])',unquote(p.path).upper()):continue
            stamp=row.get('broadcast_dttm','-')
            if stamp!='-':
                submitted=datetime.strptime(stamp,'%d-%b-%Y %H:%M:%S')
                if submitted.date()>today:continue
            result.append(dict(row))
        except (KeyError,ValueError,TypeError):continue
    result.sort(key=lambda r:(int(r['toYr']),datetime.strptime(r['broadcast_dttm'],'%d-%b-%Y %H:%M:%S') if r.get('broadcast_dttm','-')!='-' else datetime.min),reverse=True)
    seen=set();unique=[]
    for r in result:
        if r['fileName'] in seen:continue
        seen.add(r['fileName']);unique.append(r)
    return unique[:3]


def validate_pdf(raw):
    if not raw.startswith(b'%PDF') or len(raw)>MAX_BYTES or b'%%EOF' not in raw[-4096:]:
        raise ValueError('Incomplete or invalid public PDF; no figures accepted')
    with pymupdf.open(stream=raw,filetype='pdf') as pdf:
        if pdf.needs_pass or not 0<len(pdf)<=1200 or pdf.is_repaired:raise ValueError('Unreadable, repaired, encrypted or oversized public PDF')


def issuer_identity(raw,symbol):
    expected=legal_name(listed_companies()[symbol]['name'])
    with pymupdf.open(stream=raw,filetype='pdf') as pdf:
        # Brand-only covers are followed by corporate identity / contents pages.
        text=' '.join(pdf[i].get_text() for i in range(min(12,len(pdf))))
    actual=norm(text.replace('&',' and '))
    if not re.search(r'(?<![a-z0-9])'+re.escape(expected)+r'(?![a-z0-9])',actual):
        raise ValueError('Requested issuer identity was not verified in the report opening pages')


def atomic_write(path,raw):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.parent/('.filing-'+uuid.uuid4().hex+'.tmp')
    try:temporary.write_bytes(raw);temporary.replace(path)
    finally:
        if temporary.exists():temporary.unlink()


def metadata_candidates(symbol,deadline,attempts):
    for host in METADATA_HOSTS:
        url='https://'+host+'/api/annual-reports?'+urlencode({'index':'equities','symbol':symbol})
        try:
            rows=select_candidates(json.loads(fetch_bytes(url,2*1024*1024,deadline,True)),symbol)
            attempts.append({'stage':'metadata','url':url,'available':bool(rows),'candidate_count':len(rows)})
            if rows:return rows,url
        except Exception as exc:
            attempts.append({'stage':'metadata','url':url,'available':False,'error_type':type(exc).__name__,'http_status':getattr(getattr(exc,'response',None),'status_code',None)})
            # An explicit access denial is not bypassed with another hostname.
            if isinstance(exc,httpx.HTTPStatusError) and exc.response.status_code in (401,403,429):break
    return [],''


def observation(symbol,raw,entry,deadline):
    sha=entry['sha256'];key=(symbol,sha,int(entry['filing']['toYr']))
    if key in _OBS:return deepcopy(_OBS[key])
    issuer_identity(raw,symbol)
    path=CACHE_DIR/(sha+'.pdf')
    issuer=legal_name(listed_companies()[symbol]['name'])
    matches=parse_pdf(path,int(entry['filing']['toYr']),deadline,issuer=issuer)
    if len(matches)!=1:raise ValueError('A unique annual consolidated profit-and-loss statement could not be verified')
    statement=matches[0];records=[];year=int(entry['filing']['toYr']);unit='INR '+statement['scale']
    statements={'income':statement}; coverage={'income':'verified'}
    for section in ('balance','cashflow'):
        try:
            candidates=parse_pdf(path,year,deadline,section,issuer)
            if len(candidates)==1:statements[section]=candidates[0];coverage[section]='verified'
            else:coverage[section]='ambiguous' if candidates else 'not_extracted'
        except ValueError:coverage[section]='not_extracted'
    for section,statement in statements.items():
        unit='INR '+statement['scale']
        for metric,cells in statement['metrics'].items():
            for y,value,original in cells:
                evidence={'symbol':symbol,'source':f"{listed_companies()[symbol]['name']} FY{year} annual report filed with NSE",'source_type':'public_exchange_annual_report',
                    'url':entry['url'],'discovery_url':entry['metadata_url'],'page':statement['page'],'printed_page':None,
                    'region':'right half' if statement['region']==1 else 'full/left page','sha256':sha,'as_of':f'{y}-03-31',
                    'row':statement['source_rows'][metric],'original_value':original,'unit':unit,'statement':section}
                records.append({'entity':listed_companies()[symbol]['name'],'symbol':symbol,'metricId':METRICS[metric],'value':float(Decimal(value)),
                    'unit':unit,'period':f'FY{y}','period_end':f'{y}-03-31','scope':'consolidated','status':'reported','evidence':[evidence]})
    limits=['Dated issuer-filed annual profit-and-loss observations, not a quote, return forecast or complete financial-statement audit.',
        'Only verified readable annual consolidated statement rows are normalized; missing sections and notes remain unavailable.',
        'Different revenue definitions, financial institutions and units must not be treated as directly comparable.']
    if int(entry.get('latest_year',year))>year:limits.insert(0,f'The latest FY{entry["latest_year"]} filing could not be used; these observations are from the older FY{year} filing. Its dates are retained; no newer figures were substituted.')
    if 'revenue_net_of_levies' in statements['income']['metrics']:limits.append('Revenue is reported net of levies; do not compare it as gross revenue.')
    result={'available':True,'symbol':symbol,'records':records,'source':'public_exchange_annual_report','limitations':limits,
        'discovery':{k:entry[k] for k in ['metadata_url','url','sha256','retrieved_at','latest_year','attempts']},'filing_year':year,'statement_coverage':coverage}
    _OBS[key]=deepcopy(result);return result


def company_filing(symbol, *, refresh=False):
    symbol=canonical_symbol(symbol)
    with _LOCK:lock=_LOCKS.setdefault(symbol,threading.Lock())
    with lock:
        start=time.monotonic();deadline=start+MAX_SECONDS;attempts=[]
        failure=_FAILURES.get(symbol)
        if not refresh and failure and start-failure[0]<60:return deepcopy(failure[1])
        index=CACHE_DIR/(hashlib.sha256(symbol.encode()).hexdigest()+'.json')
        if not refresh and index.exists() and time.time()-index.stat().st_mtime<CACHE_SECONDS:
            try:
                entry=json.loads(index.read_text(encoding='utf-8'));digest=entry['sha256']
                if not re.fullmatch(r'[a-f0-9]{64}',digest) or not select_candidates({'data':[entry['filing']]},symbol):raise ValueError('Cached filing identity is invalid')
                source=approved_url(entry['url']);original=approved_url(entry['filing']['fileName']);approved_url(entry['metadata_url'],True)
                if source.path!=original.path:raise ValueError('Cached PDF URL differs from the discovered filing')
                path=CACHE_DIR/(digest+'.pdf')
                if path.stat().st_size>MAX_BYTES:raise ValueError('Cached PDF exceeds size budget')
                raw=path.read_bytes()
                if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('Cached public PDF hash mismatch')
                validate_pdf(raw)
                return observation(symbol,raw,entry,deadline)
            except Exception as exc:attempts.append({'stage':'cache','available':False,'error_type':type(exc).__name__})
        candidates,metadata_url=metadata_candidates(symbol,deadline,attempts)
        latest_year=max([int(r['toYr']) for r in candidates],default=date.today().year)
        for filing in candidates:
            # NSE serves this same public archive namespace on its archives host.
            p=approved_url(filing['fileName']);url='https://archives.nseindia.com'+p.path
            try:
                raw=fetch_bytes(url,MAX_BYTES,deadline);validate_pdf(raw)
                sha=hashlib.sha256(raw).hexdigest();path=CACHE_DIR/(sha+'.pdf')
                atomic_write(path,raw)
                entry={'filing':filing,'metadata_url':metadata_url,'url':url,'sha256':sha,'latest_year':latest_year,
                    'retrieved_at':datetime.now(timezone.utc).isoformat(),'attempts':attempts+[{'stage':'filing','url':url,'available':True,'year':int(filing['toYr'])}]}
                result=observation(symbol,raw,entry,deadline)
                atomic_write(index,json.dumps(entry).encode());return result
            except Exception as exc:
                attempts.append({'stage':'filing','url':url,'year':int(filing['toYr']),'available':False,'error_type':type(exc).__name__,
                    'reason':str(exc)[:160] if isinstance(exc,ValueError) else 'Public-source request failed','http_status':getattr(getattr(exc,'response',None),'status_code',None)})
                if time.monotonic()>deadline:break
        result={'available':False,'symbol':symbol,'records':[],
            'reason':'Public filing discovery or verified statement extraction did not complete. Upload a matching financial report or continue with price history only.',
            'source_attempts':attempts,'limitations':['No financial values were invented. Public availability does not guarantee readable, complete or accessible statement data.']}
        _FAILURES[symbol]=(time.monotonic(),deepcopy(result));return result

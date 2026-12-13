"""Shared filing discovery/parser boundaries; synthetic PDFs, no live network."""
import hashlib,json,time
from datetime import date
from pathlib import Path
import pymupdf
import pytest
from app.investment import public_filings as filings


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path,monkeypatch):
    monkeypatch.setattr(filings,'CACHE_DIR',tmp_path/'public-cache')
    filings._OBS.clear();filings._FAILURES.clear()


def filing(year=2026,symbol='HCLTECH',name='HCL Technologies Limited'):
    return {'companyName':name,'fromYr':str(year-1),'toYr':str(year),'broadcast_dttm':f'20-JUL-{year} 10:00:00',
        'fileName':f'https://nsearchives.nseindia.com/annual_reports/AR_123_{symbol}_{year-1}_{year}_A_20072026.pdf'}


def pdf_bytes(title='Consolidated Statement of Profit and Loss',unit='INR in crore',year=2026,
              revenue='130,144',profit='16,652',revenue_label='Revenue from operations',issuer='HCL Technologies Limited',duplicate=False,spread=False,notes=False,reverse=False):
    pdf=pymupdf.open();page=pdf.new_page(width=1200 if spread else 600,height=800)
    offset=600 if spread else 0
    def text(x,y,value):page.insert_text((x+offset,y),value,fontsize=9)
    text(30,25,issuer)
    if notes:text(30,40,'Notes to consolidated financial statements')
    text(30,55,title);text(30,75,unit);text(30,95,'For the year ended 31 March')
    years=[year-1,year] if reverse else [year,year-1]
    for x,y in zip([400,500],years):text(x,115,str(y))
    for y,label,current,prior in [(150,revenue_label,revenue,'117,055'),(175,'Profit for the year',profit,'17,399')]:
        text(30,y,label);text(330,y,'25')
        for x,v in zip([400,500],[prior,current] if reverse else [current,prior]):text(x,y,v)
    if duplicate:
        text(30,200,'Revenue from operations');text(400,200,'1');text(500,200,'2')
    raw=pdf.tobytes();pdf.close();return raw


def parse(raw,year=2026):
    with pymupdf.open(stream=raw,filetype='pdf') as doc:
        p=doc[0];clip=pymupdf.Rect(600,0,1200,800) if p.rect.width>800 else p.rect
        return filings.parse_region(p,clip,year)


def test_shared_parser_uses_labelled_year_cells_and_excludes_note_ids():
    r=parse(pdf_bytes())
    assert r['metrics']['revenue']==[(2026,'130144','130,144'),(2025,'117055','117,055')]
    assert r['metrics']['net_income'][0][1]=='16652'


def test_statement_of_consolidated_heading_keeps_year_scope_and_spread_validation():
    raw=pdf_bytes(title='Statement of Consolidated Profit and Loss',spread=True)
    result=parse(raw)
    assert result['metrics']['revenue']==[(2026,'130144','130,144'),(2025,'117055','117,055')]
    assert result['metrics']['net_income'][0][1]=='16652'
    assert parse(pdf_bytes(title='Statement of Standalone Profit and Loss',spread=True)) is None
    assert parse(pdf_bytes(title='Statement of Consolidated Profit and Loss',notes=True)) is None


def test_net_finance_costs_keep_their_own_definition():
    with pymupdf.open(stream=pdf_bytes(),filetype='pdf') as doc:
        page=doc[0]
        for x,text in [(30,'Finance Costs (net)'),(400,'6,484'),(500,'5,492')]:page.insert_text((x,225),text,fontsize=9)
        result=filings.parse_region(page,page.rect,2026)
    assert result['metrics']['finance_costs_net'][0][1]=='6484' and 'finance_costs' not in result['metrics']


def test_reversed_year_columns_keep_actual_period_value_binding():
    r=parse(pdf_bytes(reverse=True))
    assert {y:v for y,v,_ in r['metrics']['revenue']}=={2026:'130144',2025:'117055'}


def test_indian_grouping_negative_values_and_spread_region():
    r=parse(pdf_bytes(revenue='1,43,368.92',profit='(2.09)',spread=True))
    assert r['metrics']['revenue'][0][1]=='143368.92' and r['metrics']['net_income'][0][1]=='-2.09'


@pytest.mark.parametrize('kwargs',[{'unit':'USD in million'},{'title':'Standalone Statement of Profit and Loss'},
    {'title':'Consolidated Statement of Profit and Loss','notes':True},{'title':'Consolidated Balance Sheet'},
    {'title':'Consolidated Statement of Profit and Loss for three months ended'},{'unit':'in unknown units'}])
def test_unsupported_currency_scope_notes_quarter_or_units_supply_no_facts(kwargs):
    assert parse(pdf_bytes(**kwargs)) is None


def test_duplicate_row_requires_review_instead_of_arbitrarily_selecting_one():
    with pytest.raises(ValueError,match='Ambiguous duplicate'):parse(pdf_bytes(duplicate=True))


def test_netted_revenue_keeps_its_own_definition():
    r=parse(pdf_bytes(title='Statement of Profit and Loss - Consolidated',revenue_label='Revenue from operations (Net of levies)'))
    assert 'revenue_net_of_levies' in r['metrics'] and 'revenue' not in r['metrics']
    assert r['metrics']['revenue_net_of_levies'][0][1]=='130144'
    assert 'Net of levies' in r['source_rows']['revenue_net_of_levies']


@pytest.mark.parametrize('url',['http://archives.nseindia.com/annual_reports/a.pdf',
    'https://127.0.0.1/annual_reports/a.pdf','https://archives.nseindia.com.evil.test/annual_reports/a.pdf',
    'https://user@archives.nseindia.com/annual_reports/a.pdf','https://archives.nseindia.com:8443/annual_reports/a.pdf',
    'https://archives.nseindia.com/private/a.pdf','https://archives.nseindia.com/annual_reports/a.pdf?redirect=local'])
def test_only_fixed_public_exchange_sources_are_allowed(url):
    with pytest.raises(ValueError):filings.approved_url(url)


def test_metadata_binds_company_symbol_year_and_revision_and_removes_duplicates():
    row=filing();old=filing(2025)
    assert filings.select_candidates({'data':[old,row,row]},'HCLTECH',date(2026,10,22))==[row,old]
    for bad in [filing(name='Titan Company Limited'),filing(symbol='TITAN'),filing(2027),filing(2022)]:
        assert not filings.select_candidates({'data':[bad]},'HCLTECH',date(2026,10,22))


def test_invalid_html_incomplete_pdf_and_oversized_body_are_never_accepted(monkeypatch):
    raw=pdf_bytes();filings.validate_pdf(raw)
    for bad in [b'<html>blocked</html>',raw[:len(raw)//2]]:
        with pytest.raises(ValueError):filings.validate_pdf(bad)
    monkeypatch.setattr(filings,'MAX_BYTES',10)
    with pytest.raises(ValueError):filings.validate_pdf(raw)


def test_wrong_issuer_content_fails_even_if_file_is_named_for_requested_symbol():
    raw=pdf_bytes(issuer='Fake Company XYZ Limited')
    with pytest.raises(ValueError,match='issuer identity'):filings.issuer_identity(raw,'HCLTECH')


def fake_downloads(monkeypatch,first_bad=False):
    current=filing();prior=filing(2025);raw=pdf_bytes(year=2025 if first_bad else 2026);calls=[]
    def fetch(url,limit,deadline,metadata=False):
        calls.append(url)
        if metadata:return json.dumps({'data':[current,prior]}).encode()
        if first_bad and '_2025_2026_' in url:return b'%PDF-1.7 truncated'
        return raw
    monkeypatch.setattr(filings,'fetch_bytes',fetch)
    return calls,raw


def test_whole_generic_pipeline_discovers_then_extracts_then_reuses_verified_cache(monkeypatch):
    calls,raw=fake_downloads(monkeypatch)
    first=filings.company_filing('HCLTECH');assert first['available'] and len(first['records'])==4
    assert first['records'][0]['evidence'][0]['sha256']==hashlib.sha256(raw).hexdigest()
    monkeypatch.setattr(filings,'fetch_bytes',lambda *a,**kw:pytest.fail('Valid cache must not re-fetch'))
    assert filings.company_filing('HCLTECH')==first and len(calls)==2


def test_corrupt_latest_filing_falls_back_to_older_year_without_relabelling(monkeypatch):
    calls,raw=fake_downloads(monkeypatch,True)
    r=filings.company_filing('HCLTECH');assert r['available'] and r['filing_year']==2025
    assert 'older FY2025' in r['limitations'][0]
    assert {a['period'] for a in r['records']}=={'FY2025','FY2024'}
    assert any(a.get('year')==2026 and not a['available'] for a in r['discovery']['attempts'])


def test_modified_cached_pdf_is_rejected_and_never_serves_old_numeric_observations(monkeypatch):
    fake_downloads(monkeypatch);first=filings.company_filing('HCLTECH');sha=first['discovery']['sha256']
    (filings.CACHE_DIR/(sha+'.pdf')).write_bytes(b'%PDF-1.7 damaged')
    monkeypatch.setattr(filings,'fetch_bytes',lambda *a,**kw: (_ for _ in ()).throw(ValueError('Controlled offline')))
    assert not filings.company_filing('HCLTECH')['available']


def test_access_denied_does_not_trigger_hostname_bypass(monkeypatch):
    import httpx
    calls=[]
    def blocked(url,*a,**kw):
        calls.append(url);raise httpx.HTTPStatusError('Forbidden',request=httpx.Request('GET',url),response=httpx.Response(403))
    monkeypatch.setattr(filings,'fetch_bytes',blocked)
    r=filings.company_filing('HCLTECH');assert not r['available'] and len(calls)==1


def test_network_failure_returns_explicit_upload_fallback_and_short_failure_cache(monkeypatch):
    count=[]
    def offline(*a,**kw):count.append(1);raise ValueError('Controlled source outage')
    monkeypatch.setattr(filings,'fetch_bytes',offline)
    first=filings.company_filing('HCLTECH');assert not first['available'] and 'Upload' in first['reason']
    assert filings.company_filing('HCLTECH')==first and len(count)==2


def test_parser_time_budget_is_enforced(tmp_path):
    p=tmp_path/'source.pdf';p.write_bytes(pdf_bytes())
    with pytest.raises(ValueError,match='time budget'):filings.parse_pdf(p,2026,time.monotonic()-1)


def test_cached_url_cannot_point_to_a_different_filing(monkeypatch):
    fake_downloads(monkeypatch);first=filings.company_filing('HCLTECH')
    index=filings.CACHE_DIR/(hashlib.sha256(b'HCLTECH').hexdigest()+'.json')
    entry=json.loads(index.read_text());entry['url']=entry['url'].replace('_HCLTECH_','_TITAN_');index.write_text(json.dumps(entry))
    monkeypatch.setattr(filings,'fetch_bytes',lambda *a,**kw: (_ for _ in ()).throw(ValueError('Controlled offline')))
    assert not filings.company_filing('HCLTECH')['available']


def test_public_multi_company_fetch_preserves_company_order_and_explicit_uploads(monkeypatch):
    from app.investment import market_analysis,report_sources
    calls=[]
    def company(symbol):
        calls.append(symbol);return {'symbol':symbol,'available':True,'records':[{'metricId':'Revenue','symbol':symbol}],'limitations':[]}
    monkeypatch.setattr(report_sources,'company_report',company)
    supplied={'TITAN':{'symbol':'TITAN','available':True,'records':[{'metricId':'User-uploaded revenue','symbol':'TITAN'}],'limitations':[]}}
    r=market_analysis.fundamentals_observation({'fundamentals_source':'public_reports','symbols':['HCLTECH','TITAN','JSWSTEEL']},supplied)
    assert [c['symbol'] for c in r['companies']]==['HCLTECH','TITAN','JSWSTEEL']
    assert r['companies'][1] is supplied['TITAN'] and set(calls)=={'HCLTECH','JSWSTEEL'}


def test_multiple_pl_statements_are_not_merged_into_one_company_claim(monkeypatch):
    calls,raw=fake_downloads(monkeypatch)
    with pymupdf.open(stream=raw,filetype='pdf') as p:
        doc=pymupdf.open();doc.insert_pdf(p);doc.insert_pdf(p);twice=doc.tobytes();doc.close()
    original=filings.fetch_bytes
    monkeypatch.setattr(filings,'fetch_bytes',lambda url,limit,deadline,metadata=False:original(url,limit,deadline,metadata) if metadata else twice)
    result=filings.company_filing('HCLTECH')
    assert not result['available'] and not result['records']
    assert any('unique annual' in a.get('reason','') for a in result['source_attempts'])


@pytest.mark.parametrize('bad',['1,,234','1,2,3','(1234','1234)'])
def test_malformed_financial_cells_never_become_reported_values(bad):
    assert parse(pdf_bytes(revenue=bad)) is None

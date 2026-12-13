"""Pre-evaluation financial evidence check; no model calls or graph mutations."""
from .report_sources import uploaded_reports, document_identity
from app.finance.market_analysis import fundamentals_observation
from .tools import authorize_documents, owned_run
from .universe import UNIVERSE


def check_evidence(db,owner,request,read_all=False):
    # Reuse the same scope and authorization rules as execution.
    docs=authorize_documents(db,owner,request.document_ids,read_all)
    if request.parent_run_id:
        parent=owned_run(db,owner,request.parent_run_id)
        authorize_documents(db,owner,parent.request_json['document_ids'],read_all)
    if request.source_mode!='indian_market':return {'ready':True,'missing':[],'companies':[]}
    if request.financial_evidence_choice=='price_only':
        return {'ready':True,'missing':[],'companies':[],'mode':'price_only'}
    prefs=request.market_preferences.model_dump()
    for symbol,uid in prefs['report_documents'].items():
        doc=next(d for d in docs if d.document_uid==uid)
        if not document_identity(db,doc,symbol):
            raise ValueError('The uploaded content could not verify the issuer '+symbol+'. Choose a matching financial report; your investment request is preserved.')
    observed=fundamentals_observation(prefs,uploaded_reports(db,prefs,docs))
    missing=[]
    for company in observed['companies']:
        # IPO offer terms alone cannot count as financial-statement coverage.
        usable=any('profit' in r.get('metricId','').lower() or 'revenue' in r.get('metricId','').lower() or 'income' in r.get('metricId','').lower() for r in company.get('records',[]))
        if not company.get('available') or not usable:
            missing.append({'symbol':company['symbol'],'name':UNIVERSE[company['symbol']]['name'],
                'reason':company.get('reason') or 'Verified financial-statement metrics are missing; offer terms alone are insufficient.',
                'http_status':company.get('http_status'),'error_type':company.get('error_type')})
    return {'ready':not missing,'missing':missing,'companies':[
        {'symbol':c['symbol'],'available':c.get('available',False),'record_count':len(c.get('records',[])),
         'sources':list(dict.fromkeys(e.get('url','') for r in c.get('records',[]) for e in r.get('evidence',[]) if e.get('url')))} for c in observed['companies']],
        'message':'Financial evidence is missing. Would you like to upload a matching report, or continue with price-history-only research without a company financial recommendation?' if missing else 'Page-backed financial evidence is available. Dated coverage and any gaps will remain visible in the result.'}

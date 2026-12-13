"""Bind explicit user inputs before tool dispatch; never infer a different issuer."""
import re
from functools import lru_cache
from .universe import UNIVERSE

class RequestClarification(ValueError):
    """Expected missing/ambiguous user input; return a question before execution."""


_WORDS={'one':1,'two':2,'three':3,'four':4,'five':5,'six':6,'seven':7,'eight':8,'nine':9,'ten':10}

@lru_cache(maxsize=256)
def _explicit_inputs(query):
    # "Mahindra & Mahindra" -> "and", "HCL Tech" -> "Technologies" as people write them (live check
    # 2026-11-12: both were silently dropped from Board shortlists).
    query=re.sub(r'\btech\b',lambda m:'Technologies',re.sub(r'\s+&\s+',' and ',query),flags=re.I)
    text=query.lower()
    from .universe import named_listed_symbols
    named=set(named_listed_symbols(query))  # Register exact official identities before matching spans.
    from .universe import CURATED_SYMBOLS
    aliases={'TATASTEEL':['tata steel','tata stell'],'HDFCBANK':['hdfc'], 'JIOPLATFORMS':['jio platforms','reliance jio','jio ipo'],'JIOFIN':['jio financial','jio financial services'],'SBIN':['sbi'],'SUNPHARMA':['sun pharma'],'POWERGRID':['power grid']}
    mentions=[]
    for symbol,row in list(UNIVERSE.items()):
        short=re.sub(r'\s+(?:limited|ltd)\.?$','',row['name'],flags=re.I).lower()
        names=[row['name'].lower(),short,*aliases.get(symbol,[])]
        # "Adani Green" for Adani Green Energy (live check 2026-11-12: it was silently dropped from board-4).
        trimmed=re.sub(r'\s+(?:energy|industries|enterprises|corporation|company|india)$','',short)
        if trimmed!=short and len(trimmed.split())>=2:names.append(trimmed)
        if symbol in CURATED_SYMBOLS or symbol in named:names.append(symbol.lower())
        # Names people type for catalog companies found in this request ("Pidilite", "Titan", "Zomato"); the
        # catalog's capitalisation rule already decided they are company names here (live 13 Nov: Pidilite dropped).
        if symbol in named:
            from app.data.nse_catalog import _STOCKS
            entry=_STOCKS.get(symbol)
            if entry:names.extend(a.lower() for a in (entry[0],*entry[2]) if len(a)>=4)
        for name in names:
            for match in re.finditer(r'(?<![a-z0-9])'+re.escape(name)+r'(?![a-z0-9])',text):mentions.append((match.start(),match.end(),symbol))
    # An explicitly excluded issuer is never an investment candidate. Inspect
    # the prefix of each actual identity span, not a free-text 'not' substring.
    exclusion=re.compile(r"\b(?:not|excluding|exclude|except|rather than|instead of|do not use|don't use)\s+(?:the\s+)?$")
    excluded={symbol for start,end,symbol in mentions if exclusion.search(text[max(0,start-40):start])}
    # The parent name in "Reliance Jio" is part of the IPO issuer, not an extra holding.
    symbols=list(dict.fromkeys(symbol for start,end,symbol in sorted(mentions) if symbol not in excluded and not any(a<=start and b>=end and b-a>end-start and other!=symbol for a,b,other in mentions)))
    # Bare Jio must not become Jio Financial, Reliance or an earlier selected company.
    ambiguous=bool(re.search(r'\bjio\b',text) and not set(symbols)&{'JIOPLATFORMS','JIOFIN'})
    period=re.search(r'\b(\d+(?:\.\d+)?|'+ '|'.join(_WORDS)+r')\s*-?\s*(years?|yrs?|months?|mos?)\b',text)
    changes={}
    if period:
        raw=period.group(1);number=_WORDS[raw] if raw in _WORDS else float(raw)
        months=number*(12 if period.group(2).startswith(('y','yr')) else 1)
        if float(months)!=int(months):raise RequestClarification('Choose a whole number of months.')
        if not 1<=months<=120:raise RequestClarification('Investment period must be between one and one hundred twenty months.')
        changes['horizon_months']=int(months)
    amount=re.search(r'(?:\binr\s*|\brs\.?\s*|\brupees?\s*|[\u20b9]\s*|\binvest(?:ing|ment)?\s+|^\s*)([\d,]+(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|k)?(?=\s|$|[?!.,;:])',text)
    if not amount:amount=re.search(r'\b([\d,]+(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|k)?\s+(?:in|into|implemented\s+in)\b',text)
    if not amount:amount=re.search(r'\b([\d,]+(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|k)?\s*(?:rs\b|rupees?\b|inr\b)',text)
    if not amount:amount=re.search(r'\b([\d,]+(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|k)\b',text)
    if amount:
        value=float(amount.group(1).replace(',',''))*{'lakh':100000,'lac':100000,'crore':10000000,'k':1000,None:1}[(amount.group(2) or '').rstrip('s') or None]
        if not 0<value<=1e12:raise RequestClarification('Investment amount is outside the supported INR range.')
        changes['investment_amount']=value
    return tuple(symbols),tuple(changes.items()),ambiguous


def explicit_inputs(query):
    symbols,changes,ambiguous=_explicit_inputs(query)
    return list(symbols),dict(changes),ambiguous


def requested_shortlist_size(query):
    """A new general research request, never an inferred company or holding."""
    text=query.lower()
    if re.search(r"\b(?:these|those|selected|same|previous)\b",text):return None
    if not re.search(r"\b(?:which|recommend|suggest|shortlist|pick|choose|find|research)\b.{0,100}\b(?:stocks|shares|companies)\b",text):return None
    match=re.search(r"\b(\d+|"+'|'.join(_WORDS)+r")\s+(?:(?!years?\b|months?\b)[a-z][a-z-]*\s+){0,5}(?:stocks|shares|companies)\b",text)
    # Generic research uses reviewed UI choices; an explicit count requests a new shortlist.
    if not match and re.search(r'\bresearch\b',text) and not re.search(r'\b(?:which|recommend|suggest|shortlist|pick|choose|find)\b',text):return None
    count=(_WORDS.get(match.group(1)) or int(match.group(1))) if match else 3
    if not 1<=count<=5:raise RequestClarification('Choose between one and five companies per evaluation.')
    return count


def _research_shortlist(query,count):
    from .universe import discover,DEFAULT_SYMBOLS,CURATED_SYMBOLS
    selection=discover(query)
    if selection['sectors']:
        candidates=[r['symbol'] for r in selection['candidates']]
    else:
        candidates=list(DEFAULT_SYMBOLS)
        for symbol in sorted(CURATED_SYMBOLS):
            if UNIVERSE[symbol].get('provider_symbol') and UNIVERSE[symbol]['sector'] not in {UNIVERSE[s]['sector'] for s in candidates}:candidates.append(symbol)
    if len(candidates)<count:raise RequestClarification('The supported sector list has fewer companies than requested. Reduce the count or broaden the sector.')
    return candidates[:count],selection['sectors']


def explicit_weights(query,symbols):
    # Match named companies next to percentage values in either common order.
    weights={}
    aliases={'HDFCBANK':['hdfc'],'SBIN':['sbi'],'TATASTEEL':['tata stell'],'POWERGRID':['power grid']}
    for symbol in symbols:
        row=UNIVERSE[symbol]
        names=[row['name'],re.sub(r'\s+(?:limited|ltd)\.?$','',row['name'],flags=re.I),symbol,*aliases.get(symbol,[])]
        for name in names:
            for match in re.finditer(r'(?<![a-z0-9])'+re.escape(name)+r'(?![a-z0-9])',query,re.I):
                before=re.search(r'(\d+(?:\.\d+)?)\s*%\s*$',query[max(0,match.start()-25):match.start()])
                after=re.match(r'\s*[:=-]?\s*(\d+(?:\.\d+)?)\s*%',query[match.end():])
                value=before or after
                if value:
                    number=float(value.group(1))
                    if symbol in weights and weights[symbol]!=number:raise RequestClarification('Give one consistent percentage for each company.')
                    weights[symbol]=number
    cash=re.search(r'(\d+(?:\.\d+)?)\s*%\s*cash\b',query,re.I) or re.search(r'\bcash\s*[:=-]?\s*(\d+(?:\.\d+)?)\s*%',query,re.I)
    if cash:weights['CASH']=float(cash.group(1))
    if weights and (any(not 0<=v<=100 for v in weights.values()) or abs(sum(weights.values())-100)>1e-6):raise RequestClarification('Specify verified companies and cash percentages that total one hundred percent.')
    return weights


def bind_market_request(query,preferences):
    from app.services.market_intents import investment_method_answer
    method=investment_method_answer(query)
    if method:raise RequestClarification(method)
    symbols,changes,ambiguous=explicit_inputs(query)
    if ambiguous:raise RequestClarification('Do you mean Jio Platforms (Jio IPO) or Jio Financial Services (JIOFIN)? These are different companies; no earlier selection was used.')
    values=dict(preferences)
    count=requested_shortlist_size(query) if not symbols else None
    named=re.search(r'\bin\s+([a-z][a-z0-9&. -]{1,65}?)(?=\s+(?:for|stock|shares|ipo|please|what|after)\b|[?,]|$)',query,re.I)
    if not named and not count:named=re.search(r'\b(?:compare|evaluate|research|analyze|analyse)\s+([a-z][a-z0-9&. -]{1,100}?)(?=\s+(?:as|for|over|with|stocks?|shares?|ipo)\b|[.,;?]|$)',query,re.I)
    if not symbols and named:
        candidate=named.group(1).strip().lower().rstrip('.')
        generic={'indian companies','indian stocks','india','these companies','this portfolio','the selected companies','selected stocks','selected companies','these companies','the selected stocks','indian stocks and sectors','the selected indian companies'}
        themes={tag for row in UNIVERSE.values() for tag in row.get('themes',[])}
        theme=re.sub(r'\b(?:indian|stocks?|shares?|sector|domain|field|industry|companies)\b','',candidate)
        theme=' '.join(theme.split());theme={'tech':'technology','bank':'banking'}.get(theme,theme)
        # "banks or IT" / "pharma and FMCG" / "auto vs metals": every part a known theme -> one shortlist
        # alternating the sectors (live check 2026-11-12: "banks or it" was rejected as an unknown company).
        parts=[{'tech':'technology','bank':'banking'}.get(p.strip(),p.strip()) for p in re.split(r'\s*(?:,|/|&|\bor\b|\band\b|\bvs\.?|\bversus\b)\s*',theme) if p.strip()]
        if theme not in themes and len(parts)>1 and all(p in themes for p in parts):
            from .universe import discover
            groups=[discover(p)['symbols'] for p in parts]
            mixed=[s for row in zip(*[g+[None]*5 for g in groups]) for s in row if s]
            symbols=list(dict.fromkeys(mixed))[:5]
            changes['sectors']=sorted({x for p in parts for x in discover(p)['sectors']})
        elif theme in themes:
            from .universe import discover
            selection=discover(theme)
            symbols=selection['symbols'];changes['sectors']=selection['sectors']
        generic_words={'the','these','this','my','selected','indian','companies','stocks','holdings','portfolio','risk','exposure','opportunities','investment','opportunity','stock','market','public','long','term','evidence','based','financial','analysis','strategies','strategy','and','inr','rs','rupees'}
        conversational=bool(count and re.match(r'^(?:which|what|stocks?|shares?|companies)\b',candidate))
        if not symbols and not conversational and candidate not in generic and not generic_portfolio_operation(query) and not set(re.findall(r'[a-z]+',candidate)).issubset(generic_words):raise RequestClarification('The requested company or domain could not be verified: '+candidate[:70]+'. Specify its exact listed symbol or choose a supported sector. Earlier selected companies were not used.')
    if count:
        symbols,sectors=_research_shortlist(query,count)
        values.update(weights={},report_documents={},sectors=sectors)
    if symbols:
        if len(symbols)>5:raise RequestClarification('Choose at most five companies per evaluation.')
        if set(symbols)!=set(values.get('symbols',[])):
            values.update(weights={},report_documents={},sectors=[])
        values['symbols']=symbols
    if count:values['sectors']=sectors
    weights=explicit_weights(query,values.get('symbols',[]))
    if weights:values['weights']=weights
    values.update(changes)
    return values



def requested_risk(query):
    text=query.lower()
    labels=set(re.findall(r'\b(?:conservative|balanced|aggressive)\b',text))
    # Plain words people use (live check 2026-11-12: "careful investor" and "bold" ran as Balanced).
    if re.search(r'\b(?:careful|cautious|safe|safety first|low[- ]risk|risk[- ]averse|capital protection|defensive)\b',text):labels.add('conservative')
    if re.search(r'\b(?:bold|adventurous|high[- ]risk|risk[- ]taker|growth[- ]seeking|maximum growth)\b',text):labels.add('aggressive')
    if re.search(r'\b(?:moderate|medium[- ]risk|middle path)\b',text):labels.add('balanced')
    if len(labels)>1 or re.search(r'\ball\s+(?:strategies|allocations)\b',query,re.I):return 'all'
    return next(iter(labels)) if labels else None



def report_boundary_clarification(query, docs):
    """Honor explicit report-only restrictions before model-based classification."""
    restriction=re.search(r'\b(?:using|from|based on)\s+only\s+(?:(?:the|my|permitted)\s+)*(?:uploaded\s+)?(.+?)\s+reports?\b',query,re.I)
    if not restriction:return None
    ignored={'the','and','group','company','corporation','corp','inc','plc','ltd','limited','ag','industries'}
    def words(text):return re.findall(r'[a-z0-9]+',text.lower())
    identities=[(d,[w for w in words(d.get('company','')) if w not in ignored]) for d in docs]
    def mentions(text):
        normalized=' '.join(words(text));found=set()
        for doc,tokens in identities:
            if not tokens:continue
            names=[' '.join(tokens)]
            if sum(bool(other and other[0]==tokens[0]) for _,other in identities)==1:names.append(tokens[0])
            if any(re.search(r'(?<![a-z0-9])'+re.escape(name)+r'(?![a-z0-9])',normalized) for name in names):found.add(doc['document_id'])
        return found
    sources=mentions(restriction.group(1));targets=mentions(query[:restriction.start()])
    if sources and targets-sources:
        return 'The requested company does not match the report-only source restriction. Its financial figures cannot be established from another company\'s report. Select a matching report or allow the requested company\'s evidence; no figures were substituted.'
    return None




def generic_portfolio_operation(query):
    text=query.strip().rstrip(' .?!')
    subject=r'(?:(?:my|the|this)\s+)?portfolio\s+(?:risk(?:\s+exposure)?|exposure|allocation)'
    analysis=r'(?:analy[sz]e|assess|evaluate|review)\s+'+subject+r'(?:\s+(?:under|during|amid)\s+(?:market\s+)?volatility)?'
    rebalance=r'rebalance\s+(?:(?:my|the|this)\s+)?(?:allocation|portfolio)(?:\s+after\s+(?:the\s+)?risk\s+(?:assessment|analysis|review))?'
    return bool(re.fullmatch(r'(?:please\s+)?(?:'+analysis+'|'+rebalance+')',text,re.I))


def portfolio_followup_intent(query,previous=None):
    """Generic portfolio operations require actual user context, never default holdings."""
    from .schemas import IntentResult,MarketPreferences,Holding
    generic=generic_portfolio_operation(query)
    symbols,changes,ambiguous=explicit_inputs(query)
    if not generic or symbols or ambiguous or allocation_percentages(query):return None
    if not previous:
        return IntentResult(investment=True,confidence=1,clarification='Open a saved portfolio or provide its companies and percentage holdings, including cash. I will use that portfolio for the risk or rebalancing analysis.')
    risk=requested_risk(query) or previous.get('risk_preference') or 'balanced'
    if previous.get('source_mode')=='indian_market':
        values=bind_market_request(query,previous['market_preferences'])
        return IntentResult(investment=True,confidence=1,source_mode='indian_market',use_previous=True,
                            market_preferences=MarketPreferences.model_validate(values),risk_preference=risk,
                            horizon=f"{values['horizon_months']} months")
    return IntentResult(investment=True,confidence=1,source_mode='reports',use_previous=True,
                        document_ids=list(previous.get('document_ids') or []),holdings=[Holding.model_validate(h) for h in previous.get('holdings',[])],
                        risk_preference=risk,horizon=previous.get('horizon') or 'long-term')


def _explicit_report_investment(query, docs):
    """Bind fully named report-only research without a probabilistic classifier.

    Consume the complete subject using unique authorized issuer identities. An
    unknown or ambiguous name leaves the ordinary classifier/clarification path
    intact; matching one issuer never silently drops another requested issuer.
    """
    if not re.search(r'\binvest\w*\b', query, re.I) or not re.search(r'\b(?:uploaded|reports?|pdf)\b', query, re.I):
        return None
    match = re.search(r'^\s*(?:please\s+)?(?:evaluate|compare|research|analy[sz]e)\s+(.+?)\s+(?:as\s+(?:(?:long[- ]term|potential)\s+)?investments?\b|using\b|based\s+on\b)', query, re.I)
    if not match:
        return None
    ignored = {'the', 'group', 'company', 'corporation', 'corp', 'inc', 'plc', 'ltd', 'limited', 'ag'}
    aliases = {}
    for doc in docs:
        name = ' '.join(w for w in re.findall(r'[a-z0-9]+', doc.get('company', '').lower()) if w not in ignored)
        if name:
            aliases.setdefault(name, []).append(doc['document_id'])
    subject = ' '.join(re.findall(r'[a-z0-9]+', match.group(1).lower()))
    ids = []
    for name, matches in sorted(aliases.items(), key=lambda item: -len(item[0])):
        pattern = r'(?<!\w)' + re.escape(name) + r'(?!\w)'
        if re.search(pattern, subject):
            if len(matches) != 1:
                return None
            ids.append(matches[0])
            subject = re.sub(pattern, ' ', subject)
    if not ids or re.sub(r'\b(?:and|versus|vs)\b|\s+', '', subject):
        return None
    from .schemas import IntentResult
    return IntentResult(investment=True, confidence=1, source_mode='reports', document_ids=ids,
                        allow_market=False, risk_preference=requested_risk(query),
                        horizon='long-term' if re.search(r'\blong[- ]term\b', query, re.I) else None)


_POLICY_COMPANY = re.compile(r'\bpolic(?:y|ies)\b|\beducational\b', re.I)
_DECISION = re.compile(r'\b(?:invest\w*|should i|put|park|allocate|split|buy|which (?:one|is better|should)|better (?:buy|investment|bet))\b', re.I)
_OWN_REPORTS = re.compile(r'\b(?:my|uploaded|attached|these|the|both)\s+(?:\w+\s+)?(?:reports?|documents?|pdfs?|filings?|results)\b|\buploaded\b', re.I)


def report_companies(query, docs):
    """Authorized company reports the question names, by a unique distinctive word of the company name
    (B-16: "Aster Foods or Banyan Consumer ... use my uploaded reports"). Policy documents are never companies."""
    ignored = {'the', 'group', 'company', 'corporation', 'corp', 'inc', 'plc', 'ltd', 'limited', 'ag', 'industries',
               'products', 'consumer', 'foods', 'india', 'services', 'finance', 'financial', 'test', 'annual', 'report',
               'findoc', 'results'}
    companies = [d for d in docs if d.get('company') and not _POLICY_COMPANY.search(d.get('company') or '')]
    def tokens(name):
        return [w for w in re.findall(r'[a-z0-9]+', name.lower()) if w not in ignored and len(w) >= 3]
    words = set(re.findall(r'[a-z0-9]+', query.lower()))
    full = ' '.join(re.findall(r'[a-z0-9]+', query.lower()))
    found = {}
    for doc in companies:
        name = ' '.join(re.findall(r'[a-z0-9]+', doc['company'].lower()))
        own = tokens(doc['company'])
        others = {t for d in companies if d['company'] != doc['company'] for t in tokens(d['company'])}
        unique = [t for t in own if t not in others]
        hit = (name and re.search(r'(?<![a-z0-9])' + re.escape(name) + r'(?![a-z0-9])', full)) or any(t in words for t in unique[:2])
        if hit:
            found.setdefault(doc['company'], []).append(doc['document_id'])
    # Several reports of one company (e.g. two quarters): the first listed (newest) represents it.
    return [ids[0] for ids in found.values()]


def named_report_decision(query, docs):
    """A lump-sum decision between companies whose reports the user uploaded binds those reports deterministically,
    never through a model that may return an unavailable report ID (B-16). Listed issuers run the Board v2 engine with
    their reports attached as primary evidence; unlisted (private) issuers run the report engine."""
    if not _DECISION.search(query) or not _OWN_REPORTS.search(query):
        return None
    ids = report_companies(query, docs)
    if not ids:
        return None
    from .schemas import IntentResult, MarketPreferences
    _symbols, changes, _ambiguous = explicit_inputs(query)
    changes = dict(changes)
    risk = requested_risk(query)
    horizon = f"{changes['horizon_months']} months" if changes.get('horizon_months') else None
    from app.data import nse_catalog
    company = {d['document_id']: d['company'] for d in docs}
    listed = {}
    for uid in ids:
        entry = nse_catalog.resolve(company[uid])
        if not entry or entry.get('asset_type') != 'Stock':
            listed = None
            break
        listed[entry['symbol']] = uid
    if listed and len(listed) == len(ids):
        try:
            prefs = MarketPreferences(symbols=list(listed), report_documents=listed,
                                      **{k: v for k, v in changes.items() if k in ('investment_amount', 'horizon_months')})
            return IntentResult(investment=True, confidence=1, source_mode='indian_market', market_preferences=prefs,
                                risk_preference=risk, horizon=horizon)
        except ValueError:
            pass
    return IntentResult(investment=True, confidence=1, source_mode='reports', document_ids=ids, allow_market=False,
                        risk_preference=risk, horizon=horizon)


def quick_intent(query,docs):
    from .schemas import IntentResult,MarketPreferences
    from app.services.market_intents import financial_education_answer,is_stock_quote_request,investment_method_answer
    method=investment_method_answer(query)
    if method:return IntentResult(investment=True,confidence=1,source_mode='indian_market',clarification=method)
    if financial_education_answer(query):return IntentResult(investment=False,confidence=1)
    reports = _explicit_report_investment(query, docs)
    if reports is not None:return reports
    reports = named_report_decision(query, docs)
    if reports is not None:return reports
    symbols,changes,ambiguous=explicit_inputs(query)
    if symbols and is_stock_quote_request(query):return IntentResult(investment=False,confidence=1)
    market_words=bool(re.search(r'\b(?:stocks?|shares?|ipo|invest\w*|quotes?|prices?)\b',query,re.I))
    amount_period='investment_amount' in changes and 'horizon_months' in changes
    named_research=bool(symbols and re.search(r'\b(?:research|compare|evaluate|analy[sz]e)\b',query,re.I) and not re.search(r'\b(?:revenue|ebit|income|margin|ratio|cash\s*flow|FY\d+)\b',query,re.I))
    if not (market_words or amount_period or named_research):return None
    if ambiguous:return IntentResult(investment=True,confidence=1,source_mode='indian_market',clarification='Do you mean Jio Platforms (Jio IPO) or Jio Financial Services (JIOFIN)? These are different companies.')
    # Explicit report requests retain the authenticated report classifier.
    if re.search(r'\b(?:uploaded|report|pdf|filing)\b',query,re.I):return None
    if not symbols:
        if requested_shortlist_size(query) is None:return None
        bound=bind_market_request(query,MarketPreferences().model_dump())
        return IntentResult(investment=True,confidence=1,source_mode='indian_market',risk_preference=requested_risk(query),market_preferences=MarketPreferences.model_validate(bound))
    return IntentResult(investment=True,confidence=1,source_mode='indian_market',risk_preference=requested_risk(query),market_preferences=MarketPreferences.model_validate(bind_market_request(query,MarketPreferences(symbols=symbols,**changes).model_dump())),horizon=f"{changes['horizon_months']} months" if 'horizon_months' in changes else None)


def board_command(query):
    """Explicit run controls, never model-generated mutations or new evaluations."""
    q=query.lower().strip()
    plain=re.split(r'(?<=[.!?])\s+',q,maxsplit=1)[0].rstrip(' .?!')
    if re.fullmatch(r'(?:please\s+)?(?:explain|summari[sz]e|simplify)\s+(?:this|that|it|(?:my|this|the|that)\s+(?:investment analysis|investment plan|investment summary|result|strategy|portfolio|assessment|recommendation))(?:\s+(?:in simple (?:words|terms)|simply|for a beginner))?',plain) or re.fullmatch(r'what does (?:this|that|it) mean',plain):
        return 'summary'
    context=bool(re.search(r'\b(?:investment|strategy|strategies|portfolio|analysis|agent|agents|board)\b',q))
    if re.search(r"\b(?:another|other) user(?:'s)?\b",q) and re.search(r'\b(?:private|reports?|strategies|portfolio)\b',q):return 'deny'
    if not context:return None
    if re.match(r'(?:please\s+)?(?:stop|pause)\b',q):return 'pause'
    if re.match(r'(?:please\s+)?resume\b',q):return 'resume'
    if re.match(r'(?:please\s+)?delete\b',q):return 'delete'
    if re.match(r'(?:please\s+)?(?:show|explain)\b',q) and re.search(r'\b(?:tasks?|tools?|retries|trace|execution|steps)\b',q):return 'trace'
    if re.match(r'(?:please\s+)?(?:continue|restore|reopen)\b',q) or re.search(r'\bwhich parts were completed\b',q):return 'status'
    if re.match(r'(?:please\s+)?compare\b',q) and re.search(r'\bbefore and after\b',q):return 'compare'
    if re.match(r'(?:please\s+)?review\b',q) and re.search(r'\b(?:recommendation|unsupported assumptions|missing evidence)\b',q):return 'review'
    return None


_DEMAND_DECLINE=re.compile(r'(\d+(?:\.\d+)?)\s*%\s*(?:reduction|decline|drop|fall|decrease)\s+in\s+(?:automotive\s+)?demand',re.I)

def allocation_percentages(query):
    # A demand shock is an analytical assumption, never a replacement holding.
    text=_DEMAND_DECLINE.sub('',query)
    return {float(n) for n in re.findall(r'(\d+(?:\.\d+)?)\s*%',text)}

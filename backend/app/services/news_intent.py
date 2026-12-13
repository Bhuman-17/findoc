"""Bounded financial-news routing. Classification never grants source permission."""
import re
from app.data.news_topics import TOPICS, NEWS_ISSUERS


def normalize_news_query(query: str) -> str:
    text=' '.join(query.strip().split())
    return re.sub(r'\b(statusnews|iponews|statusupdate|latestnews)\b',
        lambda m:{'statusnews':'status news','iponews':'IPO news','statusupdate':'status update','latestnews':'latest news'}[m[0].lower()],text,flags=re.I)


def news_intent(query: str, messages=()) -> dict | None:
    text=normalize_news_query(query)
    if re.search(r'\b(?:uploaded|attached|using only|selected report|this report|these reports)\b',text,re.I):return None
    if re.search(r'\b(?:invest\w*|buy|sell|rebalance|allocat\w*|recommend\w*|portfolio)\b',text,re.I):return None
    if (re.match(r'^\s*(?:explain|summari[sz]e|how|why|what)\b',text,re.I)
            and re.search(r'\b(?:those|these|their|that)\b',text,re.I)
            and not re.search(r'\b(?:global|world|India|Indian|US|USA|banking|energy|technology|healthcare)\b',text,re.I)):
        return None  # Owned follow-up, never a new global search inferred from "financial".
    explicit_news=bool(re.search(r'\b(?:news|headlines?|announcements?|press releases?|developments?|web\s*search|websearch)\b',text,re.I))
    from app.services.financial_intelligence import research_symbols
    explicit_symbols=research_symbols(text)
    for key, row in NEWS_ISSUERS.items():
        if any(re.search(r'(?<!\w)'+re.escape(a)+r'(?!\w)',text,re.I) for a in row['aliases']):
            if explicit_news:return {'kind':'issuer','key':key,'query':text}
            if re.fullmatch(r'\s*(?:motilal oswal|mofsl|motilalofs)[?.! ]*',text,re.I):
                return {'kind':'clarify','key':key,'answer':'Do you mean Motilal Oswal Financial Services, its latest company news, or an analyst research report? Ask "Motilal Oswal news" for original public articles, or select a specific report to analyze. I have not run an investment evaluation.'}
            return None
    if re.search(r'\bjio\s+(?:ipo|platforms)\b',text,re.I) and (explicit_news or re.search(r'\b(?:status|updates?|latest)\b',text,re.I)):
        return {'kind':'company','symbols':explicit_symbols or ['JIOPLATFORMS'],'query':text+' news' if not explicit_news else text}
    # Existing issuer routing retains precedence over broad topics.
    if explicit_symbols:return None
    if (explicit_news and messages and re.search(r'\b(?:both|their|these companies|those companies|its|same company)\b',text,re.I)
            and not re.search(r'\b(?:global|world|India|Indian|US|USA|United States|banking|energy industry|technology|healthcare|economy|Federal Reserve)\b',text,re.I)):
        from app.services.financial_intelligence import contextual_research_symbols
        contextual=contextual_research_symbols(text,list(messages))
        if contextual:return {'kind':'company','symbols':contextual,'query':text}
    if explicit_news:
        if re.search(r'\b(?:renewable|energy|oil|gas|power)\b',text,re.I):
            return {'kind':'topic','key':'energy','region':'india' if re.search(r'\b(?:India|Indian)\b',text,re.I) else None,'query':text}
        if re.search(r'\b(?:technology|tech|semiconductor|software)\b',text,re.I):
            return {'kind':'topic','key':'technology','region':'us' if re.search(r'\b(?:US|USA|United States)\b',text,re.I) else None,'query':text}
        for key, pattern in [('india',r'\b(?:india|indian|nifty|sensex|rbi)\b'),('us',r'\b(?:US|USA|United States|Wall Street|Federal Reserve)\b'),
             ('banking',r'\b(?:banking|banks|financial services)\b'),('energy',r'\b(?:energy|oil|gas|renewable|power)\b'),
             ('technology',r'\b(?:technology|tech|semiconductor|software)\b'),('healthcare',r'\b(?:healthcare|pharma\w*|biotech)\b'),
             ('economy',r'\b(?:econom\w*|inflation|central[- ]banks?|monetary policy|interest rates?|GDP)\b'),('global',r'\b(?:global|world|international|market|markets|financial|finance|business)\b')]:
            if re.search(pattern,text,re.I):return {'kind':'topic','key':key,'query':text}
    last=next((m for m in reversed(list(messages)[-12:]) if m.get('role')=='assistant'),{})
    audit=(last.get('payload') or {}).get('audit') or {}
    prior=audit.get('news_subject') or {}
    if audit.get('scope_mode')=='AUTO' and prior.get('kind') in ('topic','issuer'):
        if re.search(r'\b(?:headlines?|news|search again|refresh|latest)\b',text,re.I):
            if prior.get('key') in (TOPICS if prior['kind']=='topic' else NEWS_ISSUERS):return {**prior,'query':text}
    return None

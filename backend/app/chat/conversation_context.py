"""Bounded explanation follow-ups from an already owner-authorized conversation."""
from dataclasses import dataclass
import re

_SHORT = re.compile(r'^(?:(?:can|could|would) you\s+)?(?:please\s+)?(?:el+aborate|tell me more|explain(?: (?:it|that))?(?: (?:more|simply|more simply|in simple terms|in simple words))?|why|give(?: me)? (?:an? )?example(?:\s+(?:with|using)\s+(?:₹|rs\.?|inr)?\s*\d[\d,]*(?:\.\d+)?(?:\s+(?:rupees|a month|per month|monthly))?)?)\s*[.!?]*$', re.I)
_EXPLICIT = re.compile(r'^(?:(?:can|could|would) you\s+)?(?:please\s+)?(?:el+aborate|explain)\s+(?:on\s+)?(?:the\s+)?meaning of\s+(.{1,240}?)[.!?]*$', re.I)
_SOURCE = re.compile(r'\b(?:report|document|uploaded|selected|filing|page|latest|today|current|price|results)\b', re.I)
_RELATED = re.compile(r'^(?:and\s+)?(?:its?\b|(?:that|this) (?:company|fund|scheme|portfolio)\b|same for\b|compare (?:it |them )?with\b|over\b|(?:what|how) about\b|rank (?:them|those)\b)',re.I)


@dataclass(frozen=True)
class Followup:
    subject: str
    query: str
    general: bool
    inherited: bool
    documents: tuple = ()


def resolve(message, history):
    """No cross-conversation lookup, model call, permissions change or topic guessing."""
    from app.services.chat_agent import is_small_talk
    from app.services.market_intents import financial_education_answer
    text = (message or '').strip()
    explicit = _EXPLICIT.fullmatch(text)
    if explicit:
        subject = explicit.group(1).strip(' .?!')
        return Followup(subject, 'Explain the meaning of '+subject+' in more detail.', not bool(_SOURCE.search(subject)), False)
    related = bool(_RELATED.search(text))
    if not _SHORT.fullmatch(text) and not related:return None
    rows = list(history or [])[-6:]
    for index in range(len(rows)-1, -1, -1):
        row = rows[index]
        if row.get('role') != 'assistant':continue
        payload = row.get('payload') or {};audit = payload.get('audit') or {}
        previous = next((r.get('content','') for r in reversed(rows[:index]) if r.get('role')=='user'), '')
        if is_small_talk(previous):continue
        if row.get('route')=='GUARDRAIL':return None
        saved = audit.get('conversation_context') or {}
        subject = saved.get('subject') or previous
        if not subject:return None
        general = bool(saved.get('general') or audit.get('research_kind')=='financial-concept'
                       or (audit.get('agent') or {}).get('answer_kind')=='general-knowledge'
                       or financial_education_answer(subject))
        documents=tuple(str(d) for d in audit.get('document_scope',[]) if isinstance(d,str))
        if related:
            from app.chat import memory
            state=memory.state_of(rows[:index+1]);prior=state.get('subjects') or []
            own=memory.subjects_in(text);label=(prior[0].get('label') or prior[0].get('symbol')) if prior else None
            if label and memory.parse_period(text) and prior[0].get('kind')!='fund':query='Show '+label+' daily closing prices '+text
            elif label and memory.parse_period(text):query=label+' returns '+text
            elif label and own and re.search(r'\bcompare\b',text,re.I):
                metric=' '.join(re.findall(r'\b(?:margins?|revenue|growth|debt|risk|cash flow)\b',subject,re.I)) or 'financial disclosures'
                query='Compare '+label+' with '+own[0]['label']+' on '+metric
            elif label and own and re.search(r'^same for\b',text,re.I):
                query=re.sub(re.escape(label),own[0]['label'],state.get('last_question') or subject,flags=re.I)
            elif label:query=re.sub(r'\bits\b',label+"'s",re.sub(r'\bit\b|\b(?:that|this) (?:company|fund|scheme|portfolio)\b',label,text,flags=re.I),flags=re.I)
            else:query=text+'\n(Context: '+subject[:800]+')'
            return Followup(query[:800],query,False,True,documents)
        # The prior answer is context, not a new instruction or a source of live figures.
        query = text+'\n(Context: '+subject[:800]+')\n<prior_answer_context>\n'+str(row.get('content') or '')[:2400]+'\n</prior_answer_context>'
        return Followup(subject[:800], query, general, True,documents)
    from app.chat import memory
    state=memory.state_of(rows)
    remembered=state.get('last_question')
    if remembered and not is_small_talk(remembered):
        # The owner-scoped persisted state survives a long run of greetings/reloads.
        audit={'document_scope':state.get('last_document_scope') or [],
               'agent':{'answer_kind':state.get('last_answer_type')}}
        return resolve(message,[{'role':'user','content':remembered},
            {'role':'assistant','content':'','route':state.get('route'),'payload':{'chat_state':state,'audit':audit}}])
    return None


def needs_subject(message, history):
    return bool(_SHORT.fullmatch((message or '').strip())) and not history

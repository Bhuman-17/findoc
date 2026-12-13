"""Critic reflection routing; invalidates dependent findings on correction."""
import copy
import hashlib
import json
import re
from . import agents

def review_assessment(s: dict) -> dict:
    result = agents.reflect(s)
    # Ordinary disclosed limitations may accompany approval; a required fix may not.
    if result.get('approved') and result.get('correction_agent') in s['tasks'] and re.search(
            r'\brequired correction\b|\bmust (?:remove|revise|correct)\b', result.get('assessment', ''), re.I):
        result = {**result, 'approved': False,
                  'issues': [*result.get('issues', []), 'Critic requested a required correction; approval is withheld until reassessment.']}
    if not result['approved']:
        name = result.get('correction_agent')
        if name=='fundamental' and s.get('request',{}).get('source_mode')=='indian_market':
            observation=s.get('findings',{}).get('fundamental',{}).get('observations',{}).get('company_fundamentals',{})
            companies=observation.get('companies',[])
            unsupported=companies and not observation.get('records') and all(
                not company.get('available') and company.get('reason','').startswith('Automatic statement extraction is not yet configured') for company in companies)
            if unsupported:
                return {'critique':result,'status':'needs_review','issues':result['issues']+[
                    'Automatic financial-statement extraction is not configured for these companies. Repeating the same tool cannot supply the missing statements; add verified report evidence before requesting a new evaluation.']}
        if name in s['tasks'] and s.get('corrections', 0) < 2:
            signatures=dict(s.get('correction_evidence',{}))
            observations=s.get('findings',{}).get(name,{}).get('observations',{})
            signature=hashlib.sha256(json.dumps(observations,sort_keys=True,default=str).encode()).hexdigest()
            if signatures.get(name)==signature:
                return {'critique':result,'status':'needs_review','issues':result['issues']+['Evidence did not change after the requested correction; manual evidence review is required.']}
            signatures[name]=signature
            tasks = copy.deepcopy(s['tasks'])
            tasks[name]['status'] = 'pending'
            findings = copy.deepcopy(s['findings'])
            findings.pop(name, None)
            changed = {name}
            for _ in range(4):
                for dep, t in tasks.items():
                    if set(t['dependencies']) & changed:
                        t['status'] = 'pending'
                        findings.pop(dep, None)
                        changed.add(dep)
            return {'critique': result, 'correction_evidence':signatures, 'tasks': tasks, 'findings': findings, 'corrections': s.get('corrections', 0) + 1, 'status': 'correcting', 'issues': result['issues']}
        return {'critique': result, 'status': 'needs_review', 'issues': result['issues'] or ['Critic approval unavailable']}
    return {'critique': result, 'status': 'approved'}

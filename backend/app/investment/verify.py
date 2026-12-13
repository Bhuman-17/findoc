"""Deterministic financial checks and bounded task corrections."""
import copy
from .tools import event, required_tools

def verify_task(s: dict, tools, request: dict, owner: str, run_id: str) -> dict:
    name = s['current']
    finding = copy.deepcopy(s['findings'][name])
    issues = []
    market_mode=request.get('source_mode')=='indian_market'
    if name=='fundamental' and request.get('valuation_scenario'):
        canonical=tools._invoke('valuation_scenario',{'scenario':request['valuation_scenario'],'document_ids':request['document_ids']},s)
        if canonical!=finding['observations'].get('valuation_scenario'):
            issues.append('fundamental: valuation assumptions or calculation differ from the authorized scenario')
    if market_mode and name in ('fundamental','market'):
        tool='company_fundamentals' if name=='fundamental' else 'market_history'
        if tools._invoke(tool,{'document_ids':[]},s)!=finding['observations'][tool]:issues.append(name+': market observation conflicts with current provider snapshot')
        # Missing external data remains explicit and qualified, not fabricated financial facts.
    if market_mode and name=='market' and 'market_news' in required_tools(request,name):
        news=finding['observations'].get('market_news')
        if news is None:
            issues.append('market: explicitly requested news tool was not executed')
        elif tools._invoke('market_news',{'document_ids':[]},s)!=news:
            issues.append('market: news differs from the owned source snapshot')
    if name == 'fundamental' and not market_mode:
        for tool in ('report_metrics', 'financial_ratios'):
            canonical = tools._invoke(tool, {'document_ids': request['document_ids']}, s)
            if canonical != finding['observations'][tool]:
                issues.append(f'{name}: {tool} observation conflicts with current governed evidence')
        if not finding['observations']['report_metrics'].get('records'):
            issues.append('fundamental: no governed financial observations available')
        observed = {r.get('documentId') for r in finding['observations']['report_metrics'].get('records', [])}
        if set(request['document_ids']) - observed:
            issues.append('fundamental: one or more selected companies have no verified financial observations')
        for obs in finding['observations'].values():
            for record in obs.get('records', []):
                if any((e.get('documentId') not in request['document_ids'] or not e.get('page') for e in record.get('evidence', []))) or not record.get('evidence'):
                    issues.append('fundamental: incomplete source identity or page')
    if name in ('risk', 'portfolio'):
        refs = finding['observations']['validated_findings']
        dependencies={k:v for k,v in s.get('findings',{}).items() if v.get('validated') and k!=name}
        canonical_refs=tools._invoke('validated_findings',{'dependencies':dependencies},s)
        if refs!=canonical_refs:
            issues.append(name + ': upstream evidence or metric definition differs from the validated specialist ledger')
        if not refs.get('available') or not refs.get('consumed_task_ids'):
            issues.append(name + ': missing validated dependencies')
    if name == 'portfolio':
        scenario = finding['observations']['market_allocations' if market_mode else 'optimize_allocations']
        if scenario.get('available') and any((not r['feasible'] for r in scenario['scenarios'])):
            issues.append('portfolio: one or more constraint sets are infeasible')
    tasks = copy.deepcopy(s['tasks'])
    findings = {**s['findings'], name: finding}
    if issues:
        event(owner, run_id, 'verify', 'verifying', validation='failed', task=name, issues=issues)
        if s.get('corrections', 0) < 2:
            tasks[name]['status'] = 'pending'
            for dep, t in tasks.items():
                if name in t['dependencies']:
                    t['status'] = 'pending'
                    findings.pop(dep, None)
            return {'tasks': tasks, 'findings': findings, 'issues': issues, 'corrections': s.get('corrections', 0) + 1, 'status': 'correcting'}
        return {'tasks': tasks, 'issues': issues, 'status': 'needs_review'}
    finding['validated'] = True
    tasks[name]['status'] = 'validated'
    return {'tasks': tasks, 'findings': findings, 'issues': [], 'status': 'running'}

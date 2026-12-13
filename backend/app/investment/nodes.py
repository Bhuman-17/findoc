"""Node implementations. The graph module owns topology; tools own financial access."""
import copy
from . import agents
from .tools import authorize_documents, event
from .router import dispatch as route_task
from .verify import verify_task
from .critic import review_assessment

def create_nodes(owner: str, run_id: str, request: dict, read_all: bool, tools, session_factory) -> dict:

    def intake(s):
        with session_factory() as db:
            authorize_documents(db, owner, request['document_ids'], read_all)
        if request.get('qa_reasoning_fixture'):
            event(owner, run_id, 'intake', 'guardrails', qa_fixture='Deterministic reasoning fixture; actual financial tools, graph and persistence; no live model analysis')
        return {'request': request, 'run_id': run_id, 'findings': {}, 'corrections': 0, 'issues': [], 'status': 'running'}

    def manager(s):
        return {'tasks': agents.plan(request)}
    dispatch = route_task

    def specialist(name):

        def execute(s):
            tasks = copy.deepcopy(s['tasks'])
            tasks[name]['attempts'] += 1
            tasks[name]['status'] = 'checking'
            finding = agents.specialist(owner, run_id, name, s, tools)
            if name == 'fundamental' and request.get('qa_scenario') in ('conflict_once', 'persistent_conflict'):
                if request['qa_scenario'] == 'persistent_conflict' or tasks[name]['attempts'] == 1:
                    finding = copy.deepcopy(finding)
                    rows = finding['observations']['report_metrics'].get('records', [])
                    if rows:
                        rows[0]['value'] = float(rows[0]['value']) + 1
                        finding['qa_conflict_injected'] = True
                        event(owner, run_id, name, 'focused', qa_fixture='Controlled in-memory financial conflict; source database unchanged')
            if name=='risk' and request.get('qa_scenario')=='definition_conflict_once' and tasks[name]['attempts']==1:
                finding=copy.deepcopy(finding)
                rows=finding['observations']['validated_findings']['findings']['fundamental']['observations']['report_metrics'].get('records',[])
                target=next((r for r in rows if r.get('metricId')=='EBIT'),None)
                if target:
                    target['definition']='Adjusted EBIT excluding exceptional items: controlled mismatch'
                    finding['qa_conflict_injected']=True
                    event(owner,run_id,name,'focused',qa_fixture='Controlled EBIT definition mismatch in Risk copy; Fundamental and source ledger unchanged')
            return {'tasks': tasks, 'findings': {**s['findings'], name: finding}}
        return execute

    def verify(s):
        return verify_task(s, tools, request, owner, run_id)

    def synthesize(s):
        missing = []
        for name, f in s['findings'].items():
            for tool, o in f['observations'].items():
                missing.extend(o.get('limitations', []))
                if not o.get('available', False):
                    missing.append(name + '/' + tool + ': ' + o.get('reason', o.get('error', 'Evidence unavailable')))
        recommendation = agents.synthesize(s)
        return {'draft': {'objective': request['objective'], **recommendation, 'summaries': {n: f['summary'] for n, f in s['findings'].items()}, 'limitations': list(dict.fromkeys(missing)), 'allocation': s['findings']['portfolio']['observations'][('market_allocations' if request.get('source_mode')=='indian_market' else 'optimize_allocations')], 'trade_execution': False, 'assumption_analysis':s['findings']['risk']['observations'].get('report_risks',{}).get('assumption_analysis')}}
    critic = review_assessment

    def finalize(s):
        with session_factory() as db:
            authorize_documents(db, owner, request['document_ids'], read_all)
        if not all((f.get('validated') for f in s['findings'].values())) or not s['critique'].get('approved'):
            raise ValueError('Cannot finalize unvalidated findings')
        from app.core.settings import settings
        if settings.board_research_report_enabled and request.get('_financial_evidence_version',1)>=3:
            from .report import assessment
            coverage=assessment(request,s)
            return {'status':'limited' if coverage.material_gaps else 'completed'}
        return {'status': 'limited' if s['draft']['limitations'] else 'completed'}
    return {'intake': intake, 'manager_plan': manager, 'dispatch': dispatch, **{name: specialist(name) for name in ('fundamental', 'market', 'risk', 'portfolio')}, 'verify': verify, 'manager_synthesis': synthesize, 'critic': critic, 'finalize': finalize, 'human_review': lambda state: {'status': 'needs_review'}}

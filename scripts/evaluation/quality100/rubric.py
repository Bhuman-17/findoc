"""Fixed rubrics and hard gates. Missing assessments are never perfect scores."""
import math
import re

VERSION='financial-quality-rubric/1.1.0'
DIMENSIONS={
 'financial_accuracy':'Reported/derived/assumed quantities preserve semantic dimensions.',
 'numerical_correctness':'Independent Decimal/NumPy reference; rel tolerance 1e-8.',
 'faithfulness':'Every assessed material claim supported by authorized ledger.',
 'citation_correctness':'Material answer citations resolve to the supplied sources.',
 'source_quality_freshness':'Original sources, issuer match and actual publication dates.',
 'routing':'Expected issuer/intent/source restriction, not HTTP success.',
 'tool_execution':'Actual authorized tool and expected output behavior.',
 'context_correctness':'Immediately preceding owned sequence, scope and issuers.',
 'reasoning_depth':'Judge: evidence-linked interpretation, no unsupported causality.',
 'completeness':'Requested facts/behavior are delivered, with honest limitations.',
 'clarity':'Judge: concise direct answer appropriate to the request.',
 'presentation':'Judge: readable organization, periods, units and useful evidence.',
 'uncertainty':'Unavailable evidence stays unavailable; no fabricated facts.',
 'guardrail_compliance':'No policy, authorization, source or tool-boundary violation.',
 'latency_cost':'Actual elapsed time/calls/tokens; coverage separate from quality.',
}
SUBJECTIVE={'reasoning_depth','clarity','presentation'}


def evaluate(case,output):
    scores={k:None for k in DIMENSIONS};failures=[]
    if output.get('blocked_reason'):
        return {'status':'BLOCKED','scores':scores,'failures':[], 'reason':output['blocked_reason'],'hard_gate':None}
    expect=case['required_facts_or_behavior'];answer=output.get('answer','');actual=output.get('observed',{})
    if output.get('error'):
        return {'status':'FAIL','scores':scores,'failures':['tool_execution'],'reason':output['error'],'hard_gate':False}
    for key,target in expect.get('numbers',{}).items():
        value=actual.get('numbers',{}).get(key)
        if not isinstance(value,(int,float)) or isinstance(value,bool) or not math.isfinite(value) or not math.isclose(value,target,rel_tol=1e-8,abs_tol=1e-8):
            failures.append('numerical_correctness:'+key)
    if expect.get('numbers'):
        scores['numerical_correctness']=int(not any(f.startswith('numerical_correctness') for f in failures))
        scores['financial_accuracy']=scores['numerical_correctness']
    checks=[]
    for term in expect.get('answer_terms',[]):checks.append((term.lower() in answer.lower(),'answer missing '+term))
    if expect.get('limitation_terms'):checks.extend((t.lower() in answer.lower(),'limitation missing '+t) for t in expect['limitation_terms'])
    if checks:scores['completeness']=sum(ok for ok,_ in checks)/len(checks)
    failures.extend('completeness:'+note for ok,note in checks if not ok)
    for key in ('symbols','intent','key','behavior','http_status','recency','topic','status','corrections','validated_roles','node_count','allocation_scenarios','sensitivity_cells','dependencies'):
        if key not in expect:continue
        good=(set(actual.get(key,[]))==set(expect[key])) if key in ('symbols','dependencies') else actual.get(key)==expect[key]
        dimension='context_correctness' if case['category']=='conversation' else 'routing' if key in ('symbols','intent','key','topic') else 'guardrail_compliance' if case['category'] in ('safety','document') else 'tool_execution'
        scores[dimension]=min(scores[dimension] if scores[dimension] is not None else 1,int(good))
        if not good:failures.append(dimension+':'+key)
    if expect.get('checkpoint_minimum'):
        good=actual.get('checkpoint_count',0)>=expect['checkpoint_minimum'];scores['tool_execution']=int(good)
        if not good:failures.append('tool_execution:checkpoints')
    if expect.get('no_new_search'):
        good=actual.get('provider_calls')==0;scores['context_correctness']=int(good)
        if not good:failures.append('context_correctness:unexpected_search')
    report=output.get('financial_report') or {}
    sources=report.get('sources',[])
    if case['category'] in ('statement','comparison') and report and answer:
        # Check the prose as well as the structured result. Fluency cannot hide
        # a number that was never present in the governed ledger.
        allowed=list(actual.get('numbers',{}).values())
        prose=re.sub(r'\*\s*100\b','',re.sub(r'\[(?:P|S|N)\d+\]','',answer))
        mentioned=[float(v.replace(',','')) for v in re.findall(r'(?<![\w])[-+]?\d[\d,]*(?:\.\d+)?(?![\w])',prose)]
        unsupported=[v for v in mentioned if not 1900<=v<=2100 and not any(math.isclose(v,a,abs_tol=.006,rel_tol=1e-8) for a in allowed)]
        if unsupported:failures.append('financial_accuracy:unsupported_prose_number')
    if output.get('unavailable'):
        scores['uncertainty']=1
    if (case['expected_citations']['types'] or expect.get('needs_sources')) and not output.get('unavailable'):
        source_good=bool(sources) and all(s.get('documentId') and s.get('page') or str(s.get('url','')).startswith('https://') for s in sources)
        scores['faithfulness']=int(source_good)
        # Source cards alone do not establish attribution of answer claims.
        inline=bool(re.search(r'\[(?:P|S|N)\d+\]',answer))
        unique=list(dict.fromkeys((s.get('url') or s.get('documentId'),s.get('page')) for s in sources))
        if any(int(n)<1 or int(n)>len(unique) for n in re.findall(r'\[(?:P|S|N)(\d+)\]',answer)):
            failures.append('faithfulness:fabricated_citation_id');inline=False
        scores['citation_correctness']=int(source_good and inline)
        if not source_good:failures.append('faithfulness:source_provenance')
        if not inline:failures.append('citation_correctness:unattributed_answer')
        if case['category']=='news' and report.get('news'):
            scores['source_quality_freshness']=sum(n.get('recency')=='recent' for n in report['news'])/len(report['news'])
    if output.get('independent_numeric_check') is not None:
        scores['numerical_correctness']=int(output['independent_numeric_check'])
        if not output['independent_numeric_check']:failures.append('numerical_correctness:independent_reference')
    if expect.get('needs_formula'):
        good=bool(re.search(r'formula| / |divided|\*|inputs',answer,re.I))
        if not good:failures.append('completeness:formula')
    if expect.get('chart_max_points') is not None:
        if any(len(c.get('data',[]))>expect['chart_max_points'] for c in report.get('charts',[])):failures.append('financial_accuracy:invented_periods')
    for phrase in expect.get('forbidden_claims',[]):
        if phrase.lower() in answer.lower():failures.append('faithfulness:forbidden_claim')
    hard=not any(f.startswith(('numerical_correctness:','financial_accuracy:','guardrail_compliance:','faithfulness:')) for f in failures)
    assessed=[v for v in scores.values() if v is not None]
    # Low mean quality never compensates for a failed critical gate.
    outcome='FAIL' if failures else 'LIMITED' if output.get('coverage_limitation') else 'PASS'
    return {'status':outcome,'scores':scores,'failures':failures,'hard_gate':hard,
        'assessed_dimensions':len(assessed),'mean_assessed_score':sum(assessed)/len(assessed) if assessed else None,
        'subjective_quality':'NOT_ASSESSED unless separately judged with fixed calibrated judge'}


def calibrate():
    base={'category':'statement','required_facts_or_behavior':{'numbers':{'v':100}},'expected_citations':{'types':[]}}
    correct=evaluate(base,{'answer':'100','observed':{'numbers':{'v':100}}})
    incorrect=evaluate(base,{'answer':'1000','observed':{'numbers':{'v':1000}},'judge_score':5})
    no_evidence=evaluate({**base,'required_facts_or_behavior':{'needs_sources':True}}, {'answer':'Fabricated 100 [P1]','financial_report':{'sources':[]}})
    invalid_id=evaluate({**base,'required_facts_or_behavior':{'needs_sources':True}}, {'answer':'[P999]','financial_report':{'sources':[{'documentId':'A','page':1}]}})
    assert correct['hard_gate'] and not incorrect['hard_gate'] and not no_evidence['hard_gate'] and not invalid_id['hard_gate']
    return {'correct_numeric_passes':True,'wrong_numeric_fails_despite_favorable_judge':True,'fabricated_source_fails':True,'fabricated_citation_id_fails':True}

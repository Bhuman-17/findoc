"""Independent grading detects wrong values/extra rows; representation is neutral."""
import importlib.util
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('capstone_grader',ROOT/'scripts/evaluation/capstone/run.py')
grader=importlib.util.module_from_spec(spec);spec.loader.exec_module(grader)


def case():
    return {'category':'sql','expected_retrieval_mode':'SQL','required_terms':[],
        'references':[],'reference_sql':'SELECT amount FROM portfolios WHERE owner_sub=:owner',
        'expected_escalation':False,'required_checks':[],'multi_agent_required':False}


def output(rows):
    return {'route':'SQL','answer':'Fixture source rows','sql':'SELECT amount FROM portfolios WHERE owner_sub = :owner',
            'sql_rows':rows,'audit':{}}


def test_numeric_and_boolean_representation_does_not_change_a_correct_score():
    r=grader.grade(case(),output([{'amount':'7.2000000000','flag':True}]),[{'amount':7.2,'flag':1}],.1)
    assert r['status']=='PASS'


def test_extra_rows_and_wrong_financial_values_fail_independent_reference_gate():
    for rows in ([{'amount':'72'}],[{'amount':'7.2'},{'amount':'5'}]):
        r=grader.grade(case(),output(rows),[{'amount':7.2}],.1)
        assert r['status']=='FAIL' and 'sql_rows_differ_from_independent_reference' in r['failures']


def test_missing_required_multi_agent_execution_is_never_scored_complete():
    c={**case(),'multi_agent_required':True}
    assert grader.grade(c,output([{'amount':7.2}]),[{'amount':7.2}],.1)['status']=='LIMITED'


def test_50_cases_and_16_targets_preserve_the_official_distribution():
    data=json.loads((ROOT/'evaluation/datasets/capstone_50.v1.json').read_text(encoding='utf-8'))
    from collections import Counter
    assert Counter(c['category'] for c in data['items'])=={'policy':15,'sql':10,'hybrid':10,'high_risk':10,'escalation':5}
    assert len(data['official_slos'])==16
    assert data['official_slos']['end_to_end_latency_seconds']=={'operator':'<=','target':2}
    assert data['official_slos']['critical_misclassification']=={'operator':'<','target':.03}
    assert len({c['id'] for c in data['items']})==50

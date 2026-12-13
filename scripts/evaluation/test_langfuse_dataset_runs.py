"""Offline replay contract tests; no real Langfuse client is constructed."""
import copy
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import langfuse_dataset_runs as replay


class Fake:
    def __init__(self):
        self.datasets, self.items, self.links, self.scores, self.traces = {}, {}, {}, {}, {}
        self.api = SimpleNamespace(dataset_run_items=SimpleNamespace(create=self.link))
        self.flushed = False

    def create_dataset(self, **kw):
        self.datasets[kw['name']] = kw

    def create_dataset_item(self, **kw):
        self.items[kw['dataset_name'], kw['id']] = kw

    def link(self, **kwargs):
        request = SimpleNamespace(**kwargs)
        self.links[request.run_name, request.dataset_item_id, request.trace_id] = request

    def create_score(self, **kw):
        self.scores[kw['score_id']] = kw

    def start_observation(self, **kw):
        self.traces[kw['trace_context']['trace_id']] = kw
        return SimpleNamespace(end=lambda: None)  # SDK v4 spans have no update_trace

    def flush(self):
        self.flushed = True


def fixtures():
    gold = replay.load()['items']
    judge = replay.read(replay.ROOT / 'evaluation/datasets/judge_set.v2.json')['items']
    golden = [dict(id=c['id'], passed=True, route=c['expected']['route'], latency_s=1,
                   answer='saved answer') for c in gold]
    rows = [dict(id=c['id'], faithfulness=.8, relevance=1., references=['a', 'b'],
                 cited=['a'], composer=['a', 'z'], answer='saved answer') for c in judge]
    return golden, [r for r, c in zip(rows, judge) if c['split']=='dev'], [r for r, c in zip(rows, judge) if c['split']=='heldout']


def test_full_replay_and_idempotence(capsys):
    data = fixtures()
    data[0][0]['trace_id'] = 'a' * 32
    plans = replay.prepare(*data)
    fake = Fake()
    for _ in range(2):
        assert list(replay.publish(fake, plans, 'v1.0-release-20261115').values()) == [50, 50, 10]
    assert len(fake.items) == len(fake.links) == 110
    assert len(fake.scores) == 450
    assert len(fake.traces) == 109
    assert fake.flushed
    assert all(t['input'] and t['output'] == 'saved answer' for t in fake.traces.values())
    assert fake.items['findoc-golden-50-v2', 'findoc-golden-50-v2:G01']['input']['question']
    # Item ids are global in Langfuse: each dataset's ids are qualified, so overlapping case ids never collide.
    assert len({item_id for _, item_id in fake.items}) == len(fake.items)
    assert any(x.trace_id == 'a'*32 for x in fake.links.values())
    assert 'linked=10' in capsys.readouterr().out


def test_score_definitions():
    row = fixtures()[1][0]
    assert replay.slo_scores(row) == dict(faithfulness=.8, relevance=1., precision=.5, recall=.5, judge_confidence=.9)
    row['composer'] = []
    assert replay.slo_scores(row)['precision'] == 1
    row['cited'] = []
    assert 'precision' not in replay.slo_scores(row)
    row['references'] = []
    assert 'recall' not in replay.slo_scores(row)


@pytest.mark.parametrize('bad', ['duplicate', 'missing', 'unknown'])
def test_reject_case_mismatch(bad):
    data = fixtures()
    if bad == 'duplicate': data[0].append(copy.deepcopy(data[0][0]))
    if bad == 'missing': data[0].pop()
    if bad == 'unknown': data[0][0]['id'] = 'unknown'
    with pytest.raises(ValueError): replay.prepare(*data)


@pytest.mark.parametrize('value', [float('nan'), float('inf'), -1, '1', True])
def test_reject_invalid_latency(value):
    data = fixtures()
    data[0][0]['latency_s'] = value
    with pytest.raises(ValueError): replay.prepare(*data)


def test_route_and_failure():
    data = fixtures()
    data[0][0].update(route=None, passed=False)
    plan = replay.prepare(*data)
    assert plan[0][1][0][-1]['route_correct'] == 0
    assert plan[0][1][0][-1]['pass'] == 0


def test_reject_bad_slo_score():
    data = fixtures()
    data[1][0]['faithfulness'] = 1.1
    with pytest.raises(ValueError): replay.prepare(*data)

def test_saved_step4_files_offline(capsys):
    saved = replay.ROOT.parent / 'FinDoc-eval-runs'
    paths = [saved/'golden50-20261115-094202/records.json',
             saved/'2b-2c-run2/judge_cases.dev.json',
             saved/'2b-2c-run2/judge_cases.heldout.json']
    if not all(p.exists() for p in paths):
        pytest.skip('Private saved evaluation results unavailable')
    plans = replay.prepare(*(replay.read(p) for p in paths))
    counts = replay.publish(Fake(), plans, 'v1.0-release-20261115')
    assert list(counts.values()) == [50, 50, 10]

"""Offline provenance, privacy and throttle-classification regressions."""
import asyncio
import base64
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import load_observation as observation
import load_test_mix as load


def jwt(subject):
    payload = base64.urlsafe_b64encode(json.dumps({'sub': subject}).encode()).decode().rstrip('=')
    return 'fixture.' + payload + '.fixture'


def event(phase='steady', identity='LOADTEST_TOKENS_FILE[0]', status=429, verified=True):
    return dict(phase=phase, identity=identity, status=status, path='/api/portfolio/checkup', rate_limiter_verified=verified)


def test_normal_throttles_remain_failures_even_if_rate_limiter_is_working():
    result = observation.classify([event(), event()])
    assert result['raw_429'] == result['normal_traffic_429'] == result['unexpected_429'] == 2
    assert result['expected_burst_throttles'] == result['other_http_errors'] == 0


def test_only_verified_single_identity_burst_is_expected_throttling():
    events = [event('burst'), event('burst', status=200)]
    result = observation.classify(events)
    assert result['expected_burst_throttles'] == result['raw_429'] == 1
    assert result['unexpected_429'] == 0
    assert events[0]['status'] == 429  # raw evidence is never rewritten


@pytest.mark.parametrize('events', [
    [event('burst', verified=False)],
    [event('burst', identity='UNKNOWN_NOT_RECORDED')],
    [event('burst'), event('burst', identity='LOADTEST_TOKENS_FILE[1]', status=200)],
])
def test_missing_or_multi_user_evidence_cannot_excuse_a_429(events):
    assert observation.classify(events)['expected_burst_throttles'] == 0
    assert observation.classify(events)['unexpected_429'] == 1


def test_server_errors_stay_errors_even_during_an_expected_burst():
    result = observation.classify([event('burst'), event('burst', status=503)])
    assert result['expected_burst_throttles'] == 1 and result['other_http_errors'] == 1


def test_six_sessions_cannot_silently_share_three_subjects():
    raw = '\n'.join(jwt('fixture-' + str(i)) for i in range(3))
    with pytest.raises(ValueError, match='6 distinct configured subjects; found 3'):
        observation.distinct_tokens(raw, 6)
    raw = '\n'.join(jwt('same-fixture-subject') for _ in range(6))
    with pytest.raises(ValueError, match='found 1'):
        observation.distinct_tokens(raw, 6)


def test_duplicate_tokens_are_skipped_and_original_file_slots_preserved():
    tokens = [jwt('a'), jwt('a'), jwt('b')]
    assert observation.distinct_tokens(','.join(tokens), 2) == [(0, tokens[0]), (2, tokens[2])]


def test_invalid_token_errors_do_not_echo_token_values():
    with pytest.raises(ValueError) as error:
        observation.distinct_tokens('PRIVATE_INVALID_TOKEN', 1)
    assert 'PRIVATE_INVALID_TOKEN' not in str(error.value)


def test_request_record_has_identity_phase_and_endpoint_without_private_content(tmp_path):
    path = tmp_path / 'events.jsonl'
    recorder = observation.Recorder(path, [(4, 'PRIVATE_TOKEN')])
    request = httpx.Request('POST', 'http://fixture/api/pages/jobs/private-job?secret=private-query',
                           headers={'Authorization': 'Bearer PRIVATE_TOKEN'})
    response = httpx.Response(429, request=request, headers={'Retry-After': '8'},
                              json={'error': {'code': 'rate_limited'}, 'private': 'PRIVATE_BODY'})
    asyncio.run(observation.scoped('steady', 2, recorder.response, response))
    row = json.loads(path.read_text())
    assert row['identity'] == 'LOADTEST_TOKENS_FILE[4]' and row['session'] == 2
    assert row['phase'] == 'steady' and row['path'] == '/api/pages/jobs/{id}'
    assert row['rate_limiter_verified'] is True
    assert all(value not in path.read_text() for value in ('PRIVATE_TOKEN', 'PRIVATE_BODY', 'private-query', 'private-job'))


def test_existing_request_receipts_are_not_overwritten(tmp_path):
    path = tmp_path / 'events.jsonl'; path.write_text('retained')
    with pytest.raises(ValueError, match='already exists'):
        observation.Recorder(path)
    assert path.read_text() == 'retained'


def test_memory_retains_every_reading_and_phase_in_sidecar(monkeypatch, tmp_path):
    import process_memory
    values = iter([{'private_mb':100, 'rss_mb':90, 'peak_rss_mb':95},
                   {'private_mb':110, 'rss_mb':99, 'peak_rss_mb':105}])
    monkeypatch.setattr(process_memory, 'process_memory', lambda pid: next(values))
    stop = asyncio.Event(); result = {'_phase': 'steady'}; sleeps = 0
    async def pause(*args):
        nonlocal sleeps
        sleeps += 1
        result['_phase'] = 'burst'
        if sleeps == 2:
            stop.set()
    monkeypatch.setattr(load.asyncio, 'sleep', pause)
    path = tmp_path / 'memory.jsonl'
    asyncio.run(load.memory(123, stop, result, sample_file=path))
    saved = [json.loads(line) for line in path.read_text().splitlines()]
    assert saved == result['observations']
    assert [p['private_mb'] for p in saved] == [100, 110]
    assert [p['phase'] for p in saved] == ['steady', 'burst']
    assert result['idle_mb'] == 100 and result['peak_mb'] == 110 and result['samples'] == 2
    assert [p['rss_mb'] for p in saved] == [90,99]
    assert result['idle_rss_mb'] == 90 and result['peak_rss_mb'] == 105


def test_insufficient_identities_stop_before_any_http_or_paid_action(monkeypatch, tmp_path):
    token_file = tmp_path / 'tokens'; token_file.write_text('\n'.join(jwt(str(i)) for i in range(3)))
    def forbidden(*args, **kwargs):
        raise AssertionError('No HTTP client may start before identity validation')
    monkeypatch.setattr(load.httpx, 'AsyncClient', forbidden)
    args = SimpleNamespace(users=6, tokens_file=str(token_file), out=str(tmp_path/'run.json'))
    with pytest.raises(ValueError, match='found 3'):
        asyncio.run(load.main(args))


def test_streamed_failed_answer_is_not_counted_as_a_success():
    class Stream:
        status_code = 200
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def aiter_lines(self):
            yield 'data: ' + json.dumps({'type': 'result', 'payload': {'ok': False, 'answer': 'PRIVATE_FIXTURE'}})
    client = SimpleNamespace(stream=lambda *a, **kw: Stream())
    stats = load.fresh()
    asyncio.run(load.chat(client, 'http://fixture', stats))
    assert stats['chat']['ok'] == 0 and stats['chat']['err'] == {'failed_answer': 1}


def test_stream_latency_and_transport_failure_are_retained(tmp_path):
    recorder = observation.Recorder(tmp_path/'events.jsonl', [(0, 'fixture-token')])
    async def transport(request):
        if request.url.path == '/timeout':
            raise httpx.ConnectTimeout('private-error-detail-not-for-log', request=request)
        return httpx.Response(200, json={'safe': True})
    async def run():
        async with observation.RecordingClient(recorder=recorder, transport=httpx.MockTransport(transport),
                headers={'Authorization':'Bearer fixture-token'},
                event_hooks={'request':[recorder.request],'response':[recorder.response]}) as client:
            await client.get('http://fixture/ok')
            with pytest.raises(httpx.ConnectTimeout):
                await client.get('http://fixture/timeout')
    asyncio.run(run())
    saved = [json.loads(line) for line in recorder.path.read_text().splitlines()]
    assert len(saved) == 2 and all(e['latency_ms'] >= 0 and e['request_id'] for e in saved)
    assert saved[0]['status'] == 200 and saved[1]['exception'] == 'ConnectTimeout'
    assert 'private-error-detail-not-for-log' not in recorder.path.read_text()


def test_limiter_observer_preserves_decisions_and_exact_sliding_counts(tmp_path):
    from app.core.rate_limit import SlidingWindow
    from load_rate_receipts import Receipts, REQUEST
    plain = SlidingWindow(); observed = SlidingWindow()
    receipts = Receipts(tmp_path/'limiter.jsonl', {'t:private-hash':'LOADTEST_TOKENS_FILE[0]'})
    receipts.observe_window(observed)
    marker = REQUEST.set({'request_id':'fixture-id','method':'POST','path':'/api/compare/companies'})
    try:
        for instant in [0, 1, 2, 3, 4, 5, 6, 61]:
            assert observed.admit('board:t:private-hash', 6, now=instant) == plain.admit('board:t:private-hash', 6, now=instant)
    finally:
        REQUEST.reset(marker)
    saved = [json.loads(line) for line in receipts.path.read_text().splitlines()]
    rejected = next(e for e in saved if not e['allowed'])
    assert rejected['admitted_before'] == 6 and rejected['own_attempts_in_window_including_this'] == 7
    assert saved[-1]['allowed'] and saved[-1]['admitted_before'] == 5
    assert 'private-hash' not in receipts.path.read_text()


def test_valid_stream_result_records_full_completion_without_false_error(tmp_path):
    recorder = observation.Recorder(tmp_path/'stream.jsonl', [(0,'fixture-token')])
    class Body(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'data: {"type": "result", "payload": {"answer": "PRIVATE_VALID_FIXTURE"}}\n\n'
        async def aclose(self): pass
    async def run():
        async with observation.RecordingClient(recorder=recorder,
                transport=httpx.MockTransport(lambda request:httpx.Response(200,stream=Body())),
                headers={'Authorization':'Bearer fixture-token'},
                event_hooks={'request':[recorder.request],'response':[recorder.response]}) as client:
            stats=load.fresh();stats['_recorder']=recorder
            await load.chat(client,'http://fixture',stats)
            assert stats['chat']['ok']==1 and not stats['chat']['err']
    asyncio.run(run())
    row=json.loads(recorder.path.read_text())
    assert row['answer_ok'] and row['finished'] and 'exception' not in row
    assert row['latency_ms']>=row['headers_latency_ms']
    assert 'PRIVATE_VALID_FIXTURE' not in recorder.path.read_text()


def test_midstream_timeout_is_retained_once(tmp_path):
    recorder=observation.Recorder(tmp_path/'timeout.jsonl')
    class Body(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'partial'
            raise httpx.ReadTimeout('PRIVATE_TIMEOUT_DETAIL')
        async def aclose(self): pass
    async def run():
        async with observation.RecordingClient(recorder=recorder,
                transport=httpx.MockTransport(lambda request:httpx.Response(200,stream=Body())),
                event_hooks={'request':[recorder.request],'response':[recorder.response]}) as client:
            with pytest.raises(httpx.ReadTimeout):await client.get('http://fixture')
    asyncio.run(run())
    rows=[json.loads(line) for line in recorder.path.read_text().splitlines()]
    assert len(rows)==1 and rows[0]['exception']=='ReadTimeout'
    assert 'PRIVATE_TIMEOUT_DETAIL' not in recorder.path.read_text()

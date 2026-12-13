"""Bounded same-deployment ordinary-chat vs Manager probe; never prints credentials."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def worker(mode: str, seconds: float) -> dict:
    from app.services.llm_service import llm_service
    from app.investment import agents
    result = {'mode': mode, 'deadline_seconds': seconds, 'retries': 0}
    started = time.perf_counter()
    try:
        if mode == 'ordinary':
            llm_service.client = llm_service._ensure().with_options(timeout=seconds, max_retries=0)
            answer = llm_service.complete('Reply briefly.', 'Say OK.')
            result.update(status='PASS', nonempty=bool(answer))
        else:
            token = agents.MODEL_DEADLINE.set(time.time() + seconds)
            try:
                plan = agents.plan({'objective': 'Compare the selected reports as long-term investments.', 'document_ids': ['diagnostic-A', 'diagnostic-B'], 'holdings': []})
                result.update(status='PASS', tasks=list(plan))
            finally:
                agents.MODEL_DEADLINE.reset(token)
    except Exception as exc:
        result.update(status='FAIL', error_type=type(exc).__name__, http_status=getattr(exc, 'status_code', None))
    result['duration_seconds'] = round(time.perf_counter() - started, 3)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--worker', choices=['ordinary', 'manager'])
    parser.add_argument('--seconds', type=float, default=20)
    parser.add_argument('--output', default='.findoc/diagnostics/azure-comparison.json')
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(worker(args.worker, args.seconds)))
    else:
        results = []
        for mode in ('ordinary', 'manager'):
            try:
                proc = subprocess.run([sys.executable, __file__, '--worker', mode, '--seconds', str(args.seconds)], capture_output=True, text=True, timeout=args.seconds + 35, env={**os.environ, 'PYTHONPATH': 'backend', 'PYTHONUTF8': '1'})
                rows = [line for line in proc.stdout.splitlines() if line.startswith('{')]
                results.append(json.loads(rows[-1]) if rows else {'mode': mode, 'status': 'FAIL', 'error_type': 'ProbeProcessError', 'exit_code': proc.returncode})
            except subprocess.TimeoutExpired:
                results.append({'mode': mode, 'status': 'FAIL', 'error_type': 'DiagnosticProcessDeadline', 'deadline_seconds': args.seconds + 35})
        path = Path(args.output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'same_configured_deployment': True, 'results': results}, indent=2), encoding='utf-8')
        print(json.dumps(results))

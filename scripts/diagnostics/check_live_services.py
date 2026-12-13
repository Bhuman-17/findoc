"""Optional local runtime HTTP smoke. This is NOT a provider/browser E2E test."""
from __future__ import annotations
import json
import sys
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ENDPOINTS = [
    ('FastAPI /api/health', 'http://127.0.0.1:8000/api/health'),
    ('MCP /health', 'http://127.0.0.1:8010/health'),
    ('Voice configuration /api/voice/status', 'http://127.0.0.1:8000/api/voice/status'),
]


def main() -> int:
    fail = 0
    for name, url in ENDPOINTS:
        try:
            with urlopen(Request(url, headers={'Accept': 'application/json'}), timeout=8) as resp:
                value = json.load(resp)
                if not isinstance(value, dict):
                    raise ValueError('JSON body is not an object')
                if 'FastAPI' in name and value.get('ready') is not True:
                    fail += 1
                    print(f'[WARN] {name}: reachable, but core ready is not true')
                elif 'MCP' in name and value.get('status') != 'ok':
                    fail += 1
                    print(f'[WARN] {name}: status is not ok')
                else:
                    print(f'[OK] {name}: HTTP {resp.status}')
        except HTTPError as exc:
            if 'Voice' in name and exc.code in (401, 403):
                print(f'[INFO] {name}: authentication required (HTTP {exc.code}); function not verified')
                continue
            fail += 1
            print(f'[FAIL] {name}: HTTP {exc.code}')
        except Exception as exc:
            fail += 1
            print(f'[FAIL] {name}: {type(exc).__name__} ({str(exc)[:100]})')
    print('\nNOTE: These checks do not exercise microphone, TTS, Langfuse APIs, external market data, ingestion, or browser E2E.')
    return 1 if fail else 0


if __name__ == '__main__':
    sys.exit(main())

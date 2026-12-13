"""v6.4 dependency and optional-service diagnostics; no secret values printed."""
from __future__ import annotations
import importlib
import importlib.metadata
import json
import os
import sys


def run():
    result = {}
    for name in ('fastapi', 'pydantic', 'sqlalchemy', 'psycopg', 'langfuse', 'uvicorn', 'httpx'):
        try:
            importlib.import_module(name)
            result[name] = {'importable': True}
        except Exception as exc:
            result[name] = {'importable': False, 'error_type': type(exc).__name__, 'message': str(exc)[:140]}
    # Importable is not equivalent to compatible: enforce the SDK v4 release.
    try:
        sdk_version = importlib.metadata.version('langfuse')
        result['langfuse']['version'] = sdk_version
        result['langfuse']['expected_version'] = '4.17.0'
        result['langfuse']['version_ok'] = sdk_version == '4.17.0'
        if result['langfuse']['importable']:
            from langfuse import get_client  # noqa: F401 - import compatibility check
    except Exception as exc:
        result['langfuse']['version_ok'] = False
        result['langfuse']['sdk_error'] = f'{type(exc).__name__}: {str(exc)[:120]}'
    # Load local configuration for presence checks, but never show secret values.
    try:
        from dotenv import load_dotenv
        from pathlib import Path
        load_dotenv(Path(__file__).resolve().parents[2] / '.env', override=False)
        load_dotenv(Path(__file__).resolve().parents[2] / 'backend' / '.env', override=False)
    except ImportError:
        pass
    for provider, required in {
        'Langfuse': ('LANGFUSE_PUBLIC_KEY', 'LANGFUSE_SECRET_KEY'),
        'ElevenLabs': ('ELEVENLABS_API_KEY',),
        'Alpha Vantage': ('ALPHA_VANTAGE_API_KEY',),
    }.items():
        result[provider] = {'configured': all(bool(os.getenv(x)) for x in required),
                            'functional': 'NOT_TESTED', 'note': 'Configuration does not verify external connectivity'}
    print(json.dumps(result, indent=2))
    return 0 if all(result[x]['importable'] for x in ('fastapi', 'sqlalchemy', 'psycopg', 'langfuse')) and result['langfuse'].get('version_ok') else 1

if __name__ == '__main__':
    sys.exit(run())

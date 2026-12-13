"""Preview prompt contracts; explicit publishing writes candidate labels only."""
from __future__ import annotations
import argparse
import hashlib
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend'))
from app.services.langfuse_service import get_client
from app.services.prompts import PROMPT_LIBRARY
from app.services.prompt_contracts import VERSION,catalog


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--publish-candidates',action='store_true',help='Publish candidate versions without changing production labels')
    args=parser.parse_args()
    if not args.publish_candidates:
        print(json.dumps(catalog(),indent=2));return 0
    client=get_client()
    if client is None:
        print('BLOCKED: Langfuse unavailable; local prompts remain active.');return 1
    failures=0
    for name,text in PROMPT_LIBRARY.items():
        try:
            client.create_prompt(name=name,type='text',prompt=text,labels=['candidate'],
                tags=['findoc','service-contract-'+VERSION],
                config={'owner':'financial-research-services','contract_version':VERSION,'template_sha256':hashlib.sha256(text.encode()).hexdigest()},
                commit_message='Candidate only: local trust policy and Pydantic validation remain authoritative')
            print('CANDIDATE',name,VERSION)
        except Exception as exc:
            failures+=1;print('LIMITED',name,type(exc).__name__)
    client.flush()
    return 1 if failures else 0


if __name__=='__main__':raise SystemExit(main())

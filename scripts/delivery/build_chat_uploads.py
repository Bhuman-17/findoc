"""Build three independent source-only ChatGPT upload ZIPs."""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import importlib.util
import json
import re
import zipfile
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT.parent / 'FinDoc_Exports'
SOURCE_ROOTS = ('backend/app', 'backend/tests', 'backend/migrations', 'frontend/src',
                'frontend/public', 'scripts', 'mcp-server', 'evaluation', 'docs')
ROOT_FILES = ('README.md', '.gitlab-ci.yml',
              '.gitattributes', '.gitignore', '.env.example', 'findoc.ps1', 'SETUP_AND_RUN.bat',
              'data/reports/TechVision_Annual_Report_2024.pdf', 'backend/pyproject.toml', 'backend/uv.lock', 'backend/main.py', 'backend/.python-version',
              'frontend/package.json', 'frontend/package-lock.json', 'frontend/index.html',
              'frontend/vite.config.js', 'frontend/.env.example', 'database/techvision_financial_data.sql')
BLOCKED = {'.git', '.venv', 'venv', 'node_modules', '__pycache__', '.pytest_cache',
           '.findoc', '.playwright-mcp', 'uploads', 'logs', 'storage', 'dist', 'build'}
SUFFIXES = {'.zip', '.7z', '.rar', '.log', '.pyc', '.pyo', '.db', '.sqlite', '.sqlite3',
            '.pem', '.key', '.p12', '.pfx', '.bak', '.dump'}
LIMIT = 500_000_000
PARTS = ('FinDoc_01_Backend.zip', 'FinDoc_02_Frontend.zip', 'FinDoc_03_Docs_Tools_Tests.zip')


def approved(path):
    relative = path.relative_to(ROOT)
    return (path.is_file() and not path.is_symlink()
            # Frozen local references contain excerpts from supplied private
            # policy PDFs. Keep the generation/evaluation code, not these texts.
            and not (relative.parent.as_posix()=='evaluation/datasets' and path.name.startswith('capstone_50.'))
            and path.resolve().is_relative_to(ROOT)
            and (relative.parts[0]!='data' or (relative.as_posix()=='data/reports/TechVision_Annual_Report_2024.pdf' and hashlib.sha256(path.read_bytes()).hexdigest()=='2185ff5827609eec1ac5f957f5e1e78f64647d796231ea9aad0f4ecf3d6fadc8'))
            and not set(relative.parts).intersection(BLOCKED)
            and not any(part.startswith('.env') and part != '.env.example' for part in relative.parts)
            and path.suffix.lower() not in SUFFIXES
            and not path.name.startswith('UPLOAD_')
            and not path.name.startswith('source-manifest'))


def select_files():
    spec = importlib.util.spec_from_file_location('documentation_sync', ROOT/'scripts/maintenance/sync_production_docs.py')
    documentation_sync = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(documentation_sync)
    selected = {ROOT / name for name in ROOT_FILES if (ROOT / name).is_file()}
    if documentation_sync.CANON.is_dir():   # legacy Production Docs/docs layout; the submission keeps docs/ only
        documentation_sync.assert_synchronized()
        selected.update(p for p in documentation_sync.expected_mirrors() if approved(p))
    for folder in SOURCE_ROOTS:
        selected.update(p for p in (ROOT / folder).rglob('*') if approved(p))
    for name in ('ARCHITECTURE.md','LANGGRAPH_GUIDE.md','DEMO.md','QA_STATUS.md',
                 'BLUEPRINT.md','ADR.md','PROJECT_TRACKER.xlsx','CAPSTONE_DELIVERY.md','DEVELOPER_REFERENCE.md',
                 'PLATFORM_STATUS.md','PLATFORM_PROGRESS.md','RELIABILITY_AUDIT.md',
                 'QUALITY100_BASELINE.md','QUALITY100_RESULTS.md','QUALITY100_FILES.md',
                 'SKILLS_UPGRADE.md','INTEGRATION_SETUP.md','CURRENT_REQUIREMENTS_AUDIT.md','COMPLETION_EVIDENCE.md',
                 'architecture/investment_graph.mmd','architecture/overview.mmd','architecture/system_overview.html','qa/ACCEPTANCE_60.json'):
        candidate=ROOT/'docs'/name
        if candidate.is_file():selected.add(candidate)
    selected.update(p for p in (ROOT/'docs/qa/fixtures').rglob('*') if approved(p))
    return sorted(p for p in selected if approved(p) and not p.is_relative_to(OUTPUT))



def secret_scan(files):
    secrets = []
    for name in ('.env', 'backend/.env', 'frontend/.env'):
        env = ROOT / name
        if not env.exists():continue
        for key, value in dotenv_values(env).items():
            if value and len(value) >= 8 and any(t in key.upper() for t in
                    ('SECRET', 'PASSWORD', 'API_KEY', 'ACCESS_TOKEN', 'REFRESH_TOKEN', 'ACCESS_KEY_ID', 'REDIS_URL')):
                secrets.append(value.encode())
                if key.upper()=='REDIS_URL':
                    match=re.search(r'rediss?://[^\s\'"]+',value)
                    if match:
                        from urllib.parse import urlsplit,unquote
                        url=match.group();secrets.append(url.encode())
                        password=urlsplit(url).password
                        if password and len(password)>=8:secrets.extend((password.encode(),unquote(password).encode()))
    for path in files:
        raw = path.read_bytes()
        bodies = [raw]
        if path.suffix.lower() in ('.pptx','.xlsx','.docx'):
            with zipfile.ZipFile(path) as z:
                bodies.extend(z.read(n) for n in z.namelist() if n.endswith('.xml'))
        if any(secret in body for body in bodies for secret in secrets):
            raise ValueError('Credential scan rejected file: ' + path.relative_to(ROOT).as_posix())
        if any(re.search(rb'eyJ[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{40,}\.[A-Za-z0-9_-]{20,}', body)
               for body in bodies):
            raise ValueError('Possible authentication token in: ' + path.relative_to(ROOT).as_posix())


def build(output=None, force_parts=False):
    """Export active source only; historical evidence is not pulled back into the app."""
    target=Path(output or OUTPUT).resolve()
    if target.is_relative_to(ROOT):
        raise ValueError('Choose an export folder outside the active project')
    files=select_files();secret_scan(files)
    target.mkdir(parents=True,exist_ok=True)
    guide="""FinDoc v6.5 source snapshot.
Start with README.md and docs/README.md (the documentation index).
Preserve original paths when extracting.
Use .env.example and the locked dependencies for setup.
Credentials, uploads, live databases, vendor datasets, browser sessions,
installed dependencies and historical QA archives are excluded.
Packaging validation does not certify application behavior or production readiness.
"""
    def archive(name,selected):
        entries=[{'path':p.relative_to(ROOT).as_posix(),'bytes':p.stat().st_size,
                  'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in selected]
        destination=target/name
        with zipfile.ZipFile(destination,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for p in selected:z.write(p,p.relative_to(ROOT).as_posix())
            z.writestr('UPLOAD_README.txt',guide)
            z.writestr('ZIP_MANIFEST.json',json.dumps({'files':entries},indent=2))
        with zipfile.ZipFile(destination) as z:
            if z.testzip() is not None:raise ValueError('ZIP integrity failure')
            if any(hashlib.sha256(z.read(e['path'])).hexdigest()!=e['sha256'] for e in entries):
                raise ValueError('ZIP source hash mismatch')
        return {'archive':name,'source_files':len(entries),'bytes':destination.stat().st_size,
                'sha256':hashlib.sha256(destination.read_bytes()).hexdigest(),'integrity':'PASS'}
    name='FinDoc_Source_'+datetime.now(timezone.utc).strftime('%Y%m%d')+'.zip'
    combined=archive(name,files)
    if combined['bytes']<LIMIT and not force_parts:
        results=[combined]
    else:
        groups=[[],[],[]]
        for p in files:
            top=p.relative_to(ROOT).parts[0]
            groups[0 if top in ('backend','mcp-server','database','data') else 1 if top=='frontend' else 2].append(p)
        results=[archive(name,group) for name,group in zip(PARTS,groups)]
        if any(r['bytes']>=LIMIT for r in results):
            raise ValueError('A source part exceeds the conservative upload limit')
    receipt={'created_at':datetime.now(timezone.utc).isoformat(),'parts':results,
             'total_source_files':len(files),'credential_and_token_scan':'PASS',
             'historical_archive_included':False,'output':str(target)}
    (target/'UPLOAD_VALIDATION.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8')
    print(json.dumps(receipt))
    return receipt


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=OUTPUT)
    parser.add_argument('--parts',action='store_true',help='Export three independent ZIPs even when one would fit')
    args=parser.parse_args()
    build(args.output,args.parts)
